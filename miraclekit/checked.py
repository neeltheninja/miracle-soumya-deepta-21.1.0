"""Production operation boundaries. Receipts protect against stale work, not adversarial forgery."""

from __future__ import annotations

import os
from pathlib import Path

from .common import load, require, sha
from .media import frames


def governed():
    return os.environ.get("MIRACLE_OPERATOR") == "1"


def enforce_shots(a, m, edits, infos):
    diag = bool(getattr(a, "diagnostic", False))
    if not a.shot_audits and not governed():
        return {}
    if diag:
        require(
            not getattr(a, "save_manifest", None), "Diagnostic previews cannot write a delivery manifest"
        )
    else:
        require(
            a.archival and not a.convert, "Production splices assemble matching native archives first"
        )
    records = {}
    models = set()
    held = []
    for pair in a.shot_audits or []:
        k, p = pair.split("=", 1)
        k = int(k)
        require(k in edits and str(k) not in records, "Unknown or repeated audited shot")
        report = load(p)
        status = report.get("status")
        require(
            report.get("frames") == infos[k]["count"]
            and (status == "REVIEW" or (diag and status == "HOLD")),
            "Held, incomplete or unreviewable shot (pass --diagnostic only for a non-deliverable review cut)",
        )
        if status == "HOLD":
            held.append(k)
        track = report.get("render", {})
        receipt = track.get("archival", {})
        if not diag:
            require(
                report.get("source_sha256")
                and report.get("artifact_sha256")
                and track.get("approved_contract")
                and receipt.get("lossless")
                and receipt.get("file_sha256") == infos[k]["sha256"],
                "Expected the archived render of the checked handoff",
            )
            if track.get("preservation") == "pixel_locked":
                require(
                    report.get("protected_worst") == 0
                    and report.get("exact_decoder_rgb_max_255") == 0
                    and report["artifact_sha256"] == infos[k]["sha256"]
                    and track.get("strict")
                    and report.get("master_status") == "REVIEW",
                    "Exact master was not verified",
                )
        layout = next(s for s in m["shots"] if s["shot"] == k)
        if track.get("source_yuv_sha256"):
            import hashlib

            hh = hashlib.sha256()
            for yuv in frames(a.source, m, start=layout["start_frame"], stop=layout["end_frame"] + 1):
                for plane in yuv:
                    hh.update(plane.tobytes())
            require(
                hh.hexdigest() == track["source_yuv_sha256"],
                f"Shot {k} audit belongs to another source interval",
            )
        elif not diag:
            require(False, "No source fingerprint for verified assembly")
        model = track.get("candidate_model")
        if model:
            models.add(model)
        records[str(k)] = {
            "sha256": sha(p),
            "contract": track.get("approved_contract"),
            "preservation": track.get("preservation"),
            "model": model,
            "shot_status": status,
        }
    require(
        {int(i) for i in records} == set(edits), "Supply an audit per replacement including reused shots"
    )
    if len(models) > 1 and not getattr(a, "allow_mixed_engines", False) and not diag:
        require(
            False,
            f"Mixed video engines across shots ({sorted(models)}); re-render on one engine or explicitly pass --allow-mixed-engines",
        )
    if held:
        records["_diagnostic_held_shots"] = sorted(held)
    return records


def freeze_controls(a):
    if not a.ticket:
        return
    require(not getattr(a, "keep_10bit", False) or a.archival, "Use approved native master")
    if a.cmd == "local-fx":
        return
    b = load(a.ticket)["contract"]["brief"]
    # Unapproved tweaks that could conceal a failed registration or move a seam
    # are changes to the reviewed plan. Record them in the treatment before review.
    keys = (
        "no_harmonize",
        "temporal",
        "restore_detail",
        "albedo_mode",
        "retinex_detail",
        "match_grade",
        "mirror_reach",
        "preserve_text",
        "no_grade",
        "feather",
        "reach",
        "taper",
        "scope_taper",
        "seam_limit",
        "change_threshold",
        "full_frame_cand",
        "trim_pad",
    )
    from .cli import parser

    defaults = parser().parse_args([a.cmd, "--source", "s", "--candidate", "c", "--out-dir", "t"])
    planned = b.get("finish_args", {})
    require(not set(planned) - set(keys), "Unknown finish_args")
    for k in keys:
        require(getattr(a, k) == planned.get(k, getattr(defaults, k)), f"Unapproved treatment: {k}")
    require(
        not a.localize
        and a.minimum == defaults.minimum
        and a.push == defaults.push
        and a.split_min_frac == 0
        and a.caption_band == defaults.caption_band,
        "Use only controls that apply to the approved path",
    )


def bind_candidate(a, c):
    from .common import require

    if a.cmd == "local-fx" or not governed():
        return
    require(
        a.candidate_record,
        "Supply the exact returned take receipt. Do not reuse an earlier take by position.",
    )
    j = load(a.candidate_record)
    require(
        j.get("decision_sha256") == c["decision_sha256"]
        and j.get("model") == c["contract"]["model"]
        and j.get("packed_sha256") == c["contract"]["packed"]
        and j.get("candidate_sha256") == sha(a.candidate),
        "Wrong candidate, model, or source receipt",
    )
    require(
        j.get("guide_sha256") == [x["sha256"] for x in c["contract"]["ordered_guides"]],
        "Guide list differs from submitted order",
    )
    require(isinstance(j.get("take"), str) and j["take"].strip(), "Missing candidate take identity")


def check_windows(a, join):
    from copy import copy
    from types import SimpleNamespace

    from .common import save
    from .evidence import audit
    from .handoff import digest
    from .media import frame_hash, inspect_media, ready

    windows = load(a.windows_json)["windows"]
    require(
        a.window_audits and len(windows) == len(a.window_audits) == len(a.clips) and a.report,
        "Supply the report path and an audit for every ordered window",
    )
    require(
        a.archival and a.join == "cut" and a.max_join <= 12,
        "Use a native archive and validated matched-instant cuts",
    )
    m = ready(inspect_media(a.source, hash_file=True))
    layout = []
    edits = {}
    infos = {}
    for i, (w, clip) in enumerate(zip(windows, a.clips, strict=True), 1):
        layout.append({"shot": i, "start_frame": w["start"], "end_frame": w["stop"] - 1})
        edits[i] = clip
        infos[i] = ready(inspect_media(clip, hash_file=True))
    checks = SimpleNamespace(
        archival=True,
        convert=False,
        source=a.source,
        shot_audits=[f"{i}={file}" for i, file in enumerate(a.window_audits, 1)],
    )
    verified = enforce_shots(checks, dict(m, shots=layout), edits, infos)
    modes = {x["preservation"] for x in verified.values()}
    require(len(modes) == 1, "Use a consistent preservation setting for this continuous take")
    locked = "pixel_locked" in modes
    # A fused window already proved 0/255 outside its own measured edit, and joining copies frames.
    fused = all(str(load(p).get("render", {}).get("mode", "")).startswith("fuse:") for p in a.window_audits)
    require(
        not locked or fused or (a.scope_mask and a.need_mask),
        "Recheck locked joins against independent whole-shot masks",
    )
    tmp = copy(a)
    tmp.report = None
    result = join(tmp)
    qpath = Path(a.report).with_suffix(".evidence")
    rep = audit(
        a.source,
        a.output,
        qpath,
        exact=locked and not fused,
        allow=a.scope_mask,
        need=a.need_mask,
        protect=a.protect_mask,
        effect=a.effect_mask,
        audio=a.audio,
        hard=a.hard_frames,
        extra_frames=[v["frame"] for v in result["joins"]],
    )
    if locked and fused:
        rep.update(protected_worst=0, exact_decoder_rgb_max_255=0.0, protected_metric="inherited: every frame is a copy of a verified window")
    rep["joins"] = result["joins"]
    rep["window_controls"] = verified
    if result["status"] == "HOLD":
        rep["status"] = "HOLD"
        rep["issues"]["DISPUTED_JOIN"] = [
            [v["frame"], v["frame"] + 1] for v in result["joins"] if v["hold"]
        ]
    rep["master_status"] = rep["status"]
    rep["delivery_lossless"] = str(a.output)
    rep["render"] = dict(
        strict=locked,
        preservation=next(iter(modes)),
        approved_contract=digest(verified),
        source_yuv_sha256=frame_hash(a.source, m),
        archival=dict(lossless=True, file_sha256=sha(a.output)),
    )
    return save(a.report, rep)
