"""One-command high-level orchestrators that collapse multi-step prep, dual finishing & assembly.

- intake: probe + optional SDR normalize + canonical cut reconciliation + scouts grid + Gate 1 CSV.
- prep-batch: isolate external refs + batch auto-roi + aligned scope/need/focus + keyframe mask projections.
- dual-finish: render BOTH Normal AND Pixel-Locked outputs from ONE candidate (0 extra video credits),
  with optional automatic 0-credit temporal flicker healing + paired Manto Artifact review proxies + 3-way triage.
- assemble-both: splice BOTH Normal AND Pixel-Locked full cuts (plus automatic DIAGNOSTIC_HOLD preview
  when any locked shot is held) + full paired Manto Artifact comparison catalog inputs.
"""

from __future__ import annotations

import csv
import os
import shutil
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw

from .common import ids, load, require, save, u8
from .media import frame_hash, frames, inspect_media, ready
from .transfer import Color


def _call(*argv):
    from .cli import parser

    a = parser().parse_args([str(x) for x in argv])
    return a.func(a)


def _parse_kv_map(items):
    out = {}
    for entry in items or []:
        require("=" in entry, f"Use SHOT=PATH syntax, got: {entry}")
        k, v = entry.split("=", 1)
        shot = int(k)
        require(shot > 0 and shot not in out, f"Duplicate or invalid shot key: {k}")
        out[shot] = v
    return out


def _contact_grid(images, labels, dest, cols=3, thumb_w=420):
    if not images:
        return None
    cells = []
    th = max(16, round(thumb_w * images[0].shape[0] / max(1, images[0].shape[1])))
    for im, lbl in zip(images, labels, strict=True):
        resized = cv.resize(im, (thumb_w, th), interpolation=cv.INTER_AREA)
        tile = Image.new("RGB", (thumb_w, th + 24), "#11171c")
        tile.paste(Image.fromarray(resized), (0, 24))
        ImageDraw.Draw(tile).text((8, 5), lbl[:64], fill="#eef3f7")
        cells.append(np.asarray(tile))
    c = min(cols, len(cells))
    blank = np.full_like(cells[0], 17)
    while len(cells) % c:
        cells.append(blank)
    rows = [np.hstack(cells[i : i + c]) for i in range(0, len(cells), c)]
    Image.fromarray(np.vstack(rows)).save(dest, quality=93)
    return str(dest)


def intake(a):
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    raw_info = inspect_media(a.input, hash_file=True)
    save(out / "raw_meta.json", raw_info)

    hdr_wait = bool((raw_info["is_hdr"] or raw_info["depth"] > 8) and a.normalize == "auto")
    master = out / "master.mp4"
    if a.normalize == "none" or (not raw_info["needs_normalize"] and a.normalize == "auto") or hdr_wait:
        if Path(a.input).resolve() != master.resolve():
            shutil.copy2(a.input, master)
        norm_mode = "copied_as_is"
    else:
        argv = ["normalize", a.input, "--output", master, "--audio", a.audio]
        if a.normalize == "keep-10bit":
            argv.append("--keep-10bit")
        elif a.normalize == "tone-map":
            argv.append("--tone-map")
        _call(*argv)
        norm_mode = a.normalize

    meta_p = out / "meta.json"
    cuts_img = out / "cuts_check.jpg"
    p_argv = ["probe", master, "--out-json", meta_p, "--contact-sheet", cuts_img]
    if a.cuts is not None:
        p_argv += ["--cuts", a.cuts]
    if a.cut_ms is not None:
        p_argv += ["--cut-ms", a.cut_ms]
    meta = _call(*p_argv)

    scouts_dir = out / "scouts"
    shot_nums = [str(s["shot"]) for s in meta["shots"]]
    scout_imgs = []
    scout_labels = []
    scouts = {}
    if not hdr_wait and not meta["needs_normalize"]:
        r_argv = [
            "auto-roi",
            "--source",
            master,
            "--meta",
            meta_p,
            "--shots",
            ",".join(shot_nums),
            "--scout-only",
            "--full-frame",
            "--out-dir",
            scouts_dir,
        ]
        if raw_info["depth"] > 8:
            r_argv.append("--keep-10bit")
        scouts = _call(*r_argv)
        for s in meta["shots"]:
            k = s["shot"]
            p = Path(scouts[k]["scout_png"])
            if p.is_file():
                scout_imgs.append(np.asarray(Image.open(p).convert("RGB")))
                scout_labels.append(f"Shot {k} · {s['start_s']:.2f}-{s['end_s']:.2f}s ({s['frames']}f)")

    grid_p = _contact_grid(scout_imgs, scout_labels, out / "scouts_grid.jpg") if scout_imgs else None

    csv_p = out / "gate1_shots.csv"
    with csv_p.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Shot", "Frames", "Start_s", "End_s", "Duration_s", "Resolution", "FPS", "Scout"])
        for s in meta["shots"]:
            dur = round(s["end_s"] - s["start_s"], 3)
            w.writerow(
                [
                    s["shot"],
                    s["frames"],
                    round(s["start_s"], 3),
                    round(s["end_s"], 3),
                    dur,
                    f"{meta['width']}x{meta['height']}",
                    round(meta["fps"], 3),
                    scouts.get(s["shot"], {}).get("scout_png", ""),
                ]
            )

    compat = {}
    fps_val = float(meta["fps"])
    mw, mh = meta["width"], meta["height"]
    for s in meta["shots"]:
        dur = float(s["end_s"] - s["start_s"])
        nf = int(s["frames"])
        compat[str(s["shot"])] = dict(
            seedance_2_6="ready"
            if 4.0 <= dur <= 30.0
            else ("pad_or_short_model" if dur < 4.0 else "cut_windows"),
            seedance_2_5="ready"
            if 4.0 <= dur <= 30.0
            else ("pad_or_short_model" if dur < 4.0 else "cut_windows"),
            seedance_2_5_flash="ready_720p_plus_topaz"
            if (4.0 <= dur <= 30.0 and min(mw, mh) > 720)
            else ("ready" if 4.0 <= dur <= 30.0 else "pad_or_cut"),
            happywan="ready"
            if (2.0 <= dur <= 45.0 and 24.0 <= fps_val <= 60.0)
            else ("reencode_24fps" if 2.0 <= dur <= 45.0 else "cut_windows"),
            ltx_2_5_shot_edit="ready"
            if (nf <= 241 and 20.0 <= fps_val <= 30.0 and max(mw, mh) <= 1920 and min(mw, mh) <= 1080)
            else "needs_crop_or_window",
            wan_3_0_prime="ready" if 1.0 <= dur <= 15.0 else "cut_windows",
            muse_video_2="check_live_v2v_schema_or_rebuild" if 4.0 <= dur <= 30.0 else "cut_windows",
        )

    summary = dict(
        status="HDR_DECISION_REQUIRED" if hdr_wait else "READY",
        master=str(master),
        master_sha256=meta["sha256"],
        meta=str(meta_p),
        normalize_mode=norm_mode,
        hdr_choice_required=hdr_wait,
        dimensions=[meta["width"], meta["height"]],
        fps=meta["fps"],
        frames=meta["count"],
        duration=meta["duration"],
        has_audio=meta["has_audio"],
        shots=meta["shots"],
        engine_compatibility=compat,
        cut_discrepancies=meta.get("cut_discrepancies", []),
        cuts_contact_sheet=str(cuts_img) if cuts_img.is_file() else None,
        scouts_grid=grid_p,
        gate1_csv=str(csv_p),
    )
    return save(out / "intake.json", summary)


def prep_batch(a):
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    m = ready(inspect_media(a.source, hash_file=True))
    meta = load(a.meta)
    require(meta["sha256"] == m["sha256"], "Shot map belongs to a different master")
    shot_ids = sorted({int(x) for x in a.shots.split(",") if x.strip()})
    require(shot_ids, "Specify at least one shot ID in --shots")
    mask_map = _parse_kv_map(a.masks)
    prot_map = _parse_kv_map(a.protects)
    fx_map = _parse_kv_map(a.effects)

    shots_out = {}
    lead_dims = None
    for k in shot_ids:
        sd = out / f"s{k}"
        sd.mkdir(parents=True, exist_ok=True)
        r_argv = [
            "auto-roi",
            "--source",
            a.source,
            "--meta",
            a.meta,
            "--shots",
            k,
            "--n-anchors",
            a.n_anchors,
            "--max-short",
            a.max_short,
            "--margin",
            a.margin,
            "--pad-min-s",
            a.pad_min_s,
            "--out-dir",
            sd,
        ]
        if a.mode == "full-frame":
            r_argv.append("--full-frame")
        if k in mask_map:
            r_argv += ["--from-mask", mask_map[k]]
        if k in fx_map:
            r_argv += ["--context", fx_map[k]]
        if a.follow:
            r_argv.append("--follow")
        if m["depth"] > 8:
            r_argv.append("--keep-10bit")
        if a.require_ltx:
            r_argv.append("--require-ltx")
        if a.native:
            r_argv.append("--native")
        if a.force_ar:
            r_argv += ["--force-ar", a.force_ar]
        if a.pack_fps:
            r_argv += ["--pack-fps", a.pack_fps]
        res = _call(*r_argv)[k]
        if lead_dims is None:
            lead_dims = res["packed_dims"]

        derived = None
        projected = {}
        if k in mask_map:
            d_argv = [
                "regions",
                "--source",
                res["shot_video"],
                "--from-target",
                mask_map[k],
                "--margin-px",
                a.margin_px,
                "--focus-px",
                a.focus_px,
                "--erode-px",
                a.erode_px,
                "--output",
                sd / "masks",
                "--report",
                sd / "masks.json",
            ]
            if k in prot_map:
                d_argv += ["--protect-mask", prot_map[k]]
            derived = _call(*d_argv)
            proj_items = [
                ("scope", derived["scope"], True),
                ("need", derived["need"], False),
                ("focus", derived["focus"], False),
            ]
            if k in prot_map:
                proj_items.append(("protect", prot_map[k], False))
            if k in fx_map:
                proj_items.append(("effect", fx_map[k], False))
            for role, path, is_bin in proj_items:
                p_argv = [
                    "regions",
                    "--source",
                    res["shot_video"],
                    "--project-mask",
                    path,
                    "--roi-meta",
                    res["roi_meta"],
                    "--output",
                    sd / f"key_{role}",
                    "--report",
                    sd / f"key_{role}.json",
                ]
                if is_bin:
                    p_argv.append("--binary")
                projected[role] = _call(*p_argv)
        shots_out[str(k)] = dict(
            roi=res,
            masks=derived,
            projected=projected,
            protect_mask=prot_map.get(k),
            effect_mask=fx_map.get(k),
        )

    isolated_refs = {}
    if a.refs and lead_dims:
        ref_dir = out / "refs"
        ref_dir.mkdir(parents=True, exist_ok=True)
        aspect_str = f"{lead_dims[0]}x{lead_dims[1]}"
        from .common import Refuse

        for idx, rp in enumerate(a.refs, 1):
            dst = ref_dir / f"ref_{idx}.png"
            prev = ref_dir / f"ref_{idx}_preview.jpg"
            try:
                iso_res = _call(
                    "isolate",
                    rp,
                    dst,
                    "--mode",
                    "auto",
                    "--match-aspect",
                    aspect_str,
                    "--preview-jpg",
                    prev,
                )
                isolated_refs[str(idx)] = dict(iso_res, output=str(dst))
            except Refuse as exc:
                isolated_refs[str(idx)] = dict(
                    status="NEEDS_NB3_SEGMENTATION", source=str(rp), reason=str(exc)
                )

    manifest = dict(
        status="READY",
        source=a.source,
        source_sha256=m["sha256"],
        meta=a.meta,
        lead_packed_dims=lead_dims,
        shots=shots_out,
        isolated_refs=isolated_refs,
    )
    return save(out / "prep_manifest.json", manifest)


def _dual_triage(src_p, norm_p, lock_p, dest, sample_frames):
    m = inspect_media(src_p)
    cs = Color.of(m)
    wanted = set(sample_frames)
    src_f, norm_f, lock_f = {}, {}, {}
    for i, (sq, nq, lq) in enumerate(
        zip(
            frames(src_p, m, stop=max(wanted) + 1),
            frames(norm_p, m, stop=max(wanted) + 1),
            frames(lock_p, m, stop=max(wanted) + 1),
            strict=True,
        )
    ):
        if i in wanted:
            src_f[i] = u8(cs.rgb(sq))
            norm_f[i] = u8(cs.rgb(nq))
            lock_f[i] = u8(cs.rgb(lq))
    tw = min(360, m["width"])
    th = max(16, round(tw * m["height"] / max(1, m["width"])))
    rows = []
    for i in sorted(wanted):
        trip = np.hstack(
            [
                cv.resize(x, (tw, th), interpolation=cv.INTER_AREA)
                for x in (src_f[i], norm_f[i], lock_f[i])
            ]
        )
        bar = Image.new("RGB", (trip.shape[1], th + 22), "#11171c")
        bar.paste(Image.fromarray(trip), (0, 22))
        d = ImageDraw.Draw(bar)
        d.text((8, 4), f"f{i:04d} · ORIGINAL", fill="#d4dee6")
        d.text((tw + 8, 4), f"f{i:04d} · NORMAL", fill="#9bd2ff")
        d.text((2 * tw + 8, 4), f"f{i:04d} · PIXEL-LOCKED", fill="#c9f679")
        rows.append(np.asarray(bar))
    Image.fromarray(np.vstack(rows)).save(dest, quality=94)
    return str(dest)


def _shared_flags(a):
    argv = [
        "--source",
        a.source,
        "--candidate",
        a.candidate,
        "--audio",
        a.audio,
        "--timing",
        a.timing,
        "--temporal",
        a.temporal,
        "--feather",
        a.feather,
        "--push",
        a.push,
        "--reach",
        a.reach,
        "--taper",
        a.taper,
        "--scope-taper",
        a.scope_taper,
        "--seam-limit",
        a.seam_limit,
        "--minimum",
        a.minimum,
        "--caption-band",
        f"{a.caption_band[0]},{a.caption_band[1]}",
        "--min-change",
        a.min_change,
        "--max-drift",
        a.max_drift,
        "--restore-detail",
        a.restore_detail,
        "--crf",
        a.crf,
        "--archival",
    ]
    if a.roi_meta:
        argv += ["--roi-meta", a.roi_meta]
    if a.hard_frames:
        argv += ["--hard-frames", a.hard_frames]
    if a.change_threshold is not None:
        argv += ["--change-threshold", a.change_threshold]
    if getattr(a, "trim_pad", 0.0):
        argv += ["--trim-pad", a.trim_pad]
    for attr, flag in [
        ("quick", "--quick"),
        ("overwrite", "--overwrite"),
        ("no_grade", "--no-grade"),
        ("match_grade", "--match-grade"),
        ("preserve_text", "--preserve-text"),
        ("mirror_reach", "--mirror-reach"),
        ("full_frame_cand", "--full-frame-cand"),
        ("albedo_mode", "--albedo-mode"),
        ("retinex_detail", "--retinex-detail"),
        ("keep_10bit", "--keep-10bit"),
        ("allow_resize", "--allow-resize"),
        ("no_harmonize", "--no-harmonize"),
    ]:
        if getattr(a, attr, False):
            argv.append(flag)
    return argv


def dual_finish(a):
    """Produce BOTH Normal and Pixel-Locked deliverables from ONE generated candidate."""
    if getattr(a, "classic", False):
        return classic_dual(a)
    from .deliver import dual_finish as finish

    return finish(a)


def classic_dual(a):
    """The v26 two-pass route, kept for exact comparison and for tickets bound to its controls."""
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    m = ready(inspect_media(a.source, hash_file=True))
    scope_mask, need_mask, focus_mask = a.scope_mask, a.need_mask, a.focus_mask
    if getattr(a, "target_mask", None) and not (scope_mask and need_mask and focus_mask):
        d_argv = [
            "regions",
            "--source",
            a.source,
            "--from-target",
            a.target_mask,
            "--margin-px",
            getattr(a, "margin_px", 28),
            "--output",
            out / "auto_masks",
            "--report",
            out / "auto_masks.json",
        ]
        if a.protect_mask:
            d_argv += ["--protect-mask", a.protect_mask]
        derived = _call(*d_argv)
        scope_mask = scope_mask or derived["scope"]
        need_mask = need_mask or derived["need"]
        focus_mask = focus_mask or derived["focus"]
    if scope_mask and need_mask and not focus_mask:
        focus_mask = need_mask
    require(
        scope_mask and need_mask and focus_mask,
        "dual-finish requires --target-mask OR (--scope-mask, --need-mask, and optional --focus-mask)",
    )
    a.scope_mask, a.need_mask, a.focus_mask = scope_mask, need_mask, focus_mask

    prev_op = os.environ.get("MIRACLE_OPERATOR")
    if prev_op == "1":
        require(
            a.ticket and a.candidate_record, "Operator mode requires --ticket and --candidate-record"
        )
        from .checked import bind_candidate
        from .handoff import digest

        obj = load(a.ticket)
        c = obj["contract"]
        require(
            obj.get("status") == "CHECKED_HANDOFF"
            and obj.get("can_dispatch") is True
            and c["schema"] == "miracle-22"
            and digest(c) == obj["decision_sha256"],
            "Invalid dispatch ticket",
        )
        bind_candidate(a, obj)
        require(c["master"] == m["sha256"], "Source changed after approval")

    shared = _shared_flags(a)
    try:
        os.environ.pop("MIRACLE_OPERATOR", None)
        n_argv = [
            "finish",
            "--mode",
            a.mode,
            *shared,
            "--need-mask",
            a.need_mask,
            "--out-dir",
            out / "normal",
        ]
        if a.effect_mask:
            n_argv += ["--effect-mask", a.effect_mask]
        if a.witness_mask:
            n_argv += ["--witness-mask", a.witness_mask]
        norm_res = _call(*n_argv)

        l_argv = [
            "smart-seam",
            *shared,
            "--strict",
            "--scope-mask",
            a.scope_mask,
            "--need-mask",
            a.need_mask,
            "--focus-mask",
            a.focus_mask,
            "--out-dir",
            out / "locked",
        ]
        if a.protect_mask:
            l_argv += ["--protect-mask", a.protect_mask]
        if a.effect_mask:
            l_argv += ["--effect-mask", a.effect_mask]
        lock_res = _call(*l_argv)

        c_model = None
        c_hash = None
        if a.ticket:
            tk = load(a.ticket)
            c_model = tk["contract"].get("model")
            c_hash = tk["decision_sha256"]
        elif a.candidate_record:
            c_model = load(a.candidate_record).get("model")
        src_yuv = frame_hash(a.source, m)
        for rep_p, pres in [(norm_res["audit"], "normal"), (lock_res["audit"], "pixel_locked")]:
            j = load(rep_p)
            j.setdefault("render", {}).update(
                preservation=pres,
                candidate_model=c_model,
                approved_contract=c_hash or "dual-local",
                source_yuv_sha256=src_yuv,
            )
            save(rep_p, j)

        lock_audit = load(lock_res["audit"])
        selected_locked = lock_res
        healed_res = None
        spikes = lock_audit.get("issues", {}).get("INSPECT_TEMPORAL_SPIKE", [])
        if (
            not a.no_auto_heal
            and lock_audit.get("status") == "HOLD"
            and lock_audit.get("protected_worst") == 0
            and spikes
            and all((e - s) <= 24 for s, e in spikes)
        ):
            span_str = ",".join(f"{s}-{e - 1}" if e - 1 > s else str(s) for s, e in spikes)
            h_argv = [
                "heal-frames",
                "--source",
                a.source,
                "--candidate",
                lock_res["delivery_lossless"],
                "--frames",
                span_str,
                "--mode",
                "chroma",
                "--strength",
                "1.0",
                "--scope-mask",
                a.scope_mask,
                "--need-mask",
                a.need_mask,
                "--strict",
                "--archival",
                "--audio",
                a.audio,
                "--out-dir",
                out / "locked_healed",
            ]
            if a.protect_mask:
                h_argv += ["--protect-mask", a.protect_mask]
            if a.effect_mask:
                h_argv += ["--effect-mask", a.effect_mask]
            if a.hard_frames:
                h_argv += ["--hard-frames", a.hard_frames]
            if a.quick:
                h_argv.append("--quick")
            if a.keep_10bit:
                h_argv.append("--keep-10bit")
            healed_res = _call(*h_argv)
            hj = load(healed_res["audit"])
            hj.setdefault("render", {}).update(
                preservation="pixel_locked",
                candidate_model=c_model,
                approved_contract=c_hash or "dual-local",
                source_yuv_sha256=src_yuv,
            )
            save(healed_res["audit"], hj)
            if (
                hj.get("protected_worst") == 0
                and hj.get("exact_decoder_rgb_max_255") == 0
                and (
                    hj.get("status") == "REVIEW"
                    or len(hj.get("issues", {})) < len(lock_audit.get("issues", {}))
                )
            ):
                selected_locked = healed_res
                lock_audit = hj
    finally:
        if prev_op is not None:
            os.environ["MIRACLE_OPERATOR"] = prev_op

    norm_web_audit = Path(norm_res["delivery_web"]).parent / "audit.json"
    lock_web_audit = Path(selected_locked["delivery_web"]).parent / "web-qc" / "audit.json"
    if not lock_web_audit.is_file():
        lock_web_audit = Path(selected_locked["audit"])

    rn_argv = [
        "review",
        "--source",
        a.source,
        "--candidate",
        norm_res["delivery_web"],
        "--out-dir",
        out / "review_normal",
        "--label",
        f"{a.label} · Normal",
        "--id",
        f"{a.id}_normal",
        "--revision",
        a.revision,
        "--variant",
        "normal",
        "--pair",
        a.id,
        "--master-audit",
        norm_res["audit"],
    ]
    if a.hard_frames:
        rn_argv += ["--hard-frames", a.hard_frames]
    if norm_web_audit.is_file():
        rn_argv += ["--audit", norm_web_audit]
    rev_norm = _call(*rn_argv)

    rl_argv = [
        "review",
        "--source",
        a.source,
        "--candidate",
        selected_locked["delivery_web"],
        "--out-dir",
        out / "review_locked",
        "--label",
        f"{a.label} · Pixel-Locked",
        "--id",
        f"{a.id}_locked",
        "--revision",
        a.revision,
        "--variant",
        "pixel_locked" if lock_audit.get("status") != "HOLD" else "diagnostic",
        "--pair",
        a.id,
        "--master-audit",
        selected_locked["audit"],
    ]
    if a.hard_frames:
        rl_argv += ["--hard-frames", a.hard_frames]
    if lock_web_audit.is_file():
        rl_argv += ["--audit", lock_web_audit]
    rev_lock = _call(*rl_argv)

    n = m["count"]
    pts = sorted(
        set(
            [0, n // 2, n - 1]
            + ids(a.hard_frames, n)
            + [s for group in lock_audit.get("issues", {}).values() for s, _ in group]
        )
    )[:6]
    triage_p = _dual_triage(
        a.source,
        norm_res["delivery_lossless"],
        selected_locked["delivery_lossless"],
        out / "dual_triage.jpg",
        pts,
    )

    norm_audit = load(norm_res["audit"])
    report = dict(
        status="REVIEW"
        if (norm_audit["status"] == "REVIEW" and lock_audit["status"] == "REVIEW")
        else "PARTIAL_HOLD",
        id=a.id,
        label=a.label,
        revision=a.revision,
        source=a.source,
        source_sha256=m["sha256"],
        normal=dict(
            status=norm_audit["status"],
            delivery_web=norm_res["delivery_web"],
            delivery_lossless=norm_res["delivery_lossless"],
            audit=norm_res["audit"],
            review=rev_norm,
        ),
        locked=dict(
            status=lock_audit["status"],
            delivery_web=selected_locked["delivery_web"],
            delivery_lossless=selected_locked["delivery_lossless"],
            audit=selected_locked["audit"],
            protected_worst=lock_audit.get("protected_worst"),
            exact_decoder_rgb_max_255=lock_audit.get("exact_decoder_rgb_max_255"),
            auto_healed=healed_res is not None and selected_locked is healed_res,
            healed_spans=lock_audit.get("render", {}).get("healed_spans", []),
            raw_locked_audit=lock_res["audit"],
            review=rev_lock,
        ),
        dual_triage=triage_p,
        master_disclosure="Exact 0/255 protected preservation holds on locked/delivery_lossless.mp4; delivery_web.mp4 is a compressed viewing proxy.",
    )
    return save(out / "dual_report.json", report)


def assemble_both(a):
    """Splice BOTH Normal and Pixel-Locked full sequences + build paired Artifact catalog inputs."""
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    spec = load(a.shots_json)
    require(
        isinstance(spec, dict) and spec, "shots-json must map shot numbers to dual_report.json paths"
    )

    norm_edits, norm_audits = [], []
    lock_edits, lock_audits = [], []
    held_locked = []
    clips_map = {}
    proxy_files = {}

    for k in sorted(spec, key=int):
        entry = spec[k]
        rec = load(entry) if isinstance(entry, str) else entry
        norm_edits.append(f"{k}={rec['normal']['delivery_lossless']}")
        norm_audits.append(f"{k}={rec['normal']['audit']}")
        lock_edits.append(f"{k}={rec['locked']['delivery_lossless']}")
        lock_audits.append(f"{k}={rec['locked']['audit']}")
        if rec["locked"]["status"] != "REVIEW":
            held_locked.append(int(k))
        if rec["normal"].get("review"):
            cp = Path(rec["normal"]["review"]["clip"]).resolve()
            nid = load(cp)["id"]
            clips_map[nid] = os.path.relpath(cp, out)
            proxy_files[nid] = str(Path(rec["normal"]["review"]["proxy"]).resolve())
        if rec["locked"].get("review"):
            cp = Path(rec["locked"]["review"]["clip"]).resolve()
            lid = load(cp)["id"]
            clips_map[lid] = os.path.relpath(cp, out)
            proxy_files[lid] = str(Path(rec["locked"]["review"]["proxy"]).resolve())

    mix_flag = ["--allow-mixed-engines"] if a.allow_mixed_engines else []

    norm_ll = out / f"final_normal_lossless_{a.revision}.mp4"
    norm_web = out / f"final_normal_{a.revision}.mp4"
    norm_rep = _call(
        "splice",
        "--source",
        a.source,
        "--meta",
        a.meta,
        "--edits",
        *norm_edits,
        "--shot-audits",
        *norm_audits,
        "--archival",
        "--audio",
        a.audio,
        "--save-manifest",
        out / f"manifest_normal_{a.revision}.json",
        "--report",
        out / f"splice_normal_{a.revision}.json",
        "--output",
        norm_ll,
        *mix_flag,
    )
    _call(
        "splice",
        "--source",
        a.source,
        "--meta",
        a.meta,
        "--edits",
        *norm_edits,
        "--shot-audits",
        *norm_audits,
        "--force-render",
        "--diagnostic",
        "--audio",
        a.audio,
        "--report",
        out / f"splice_normal_web_{a.revision}.json",
        "--output",
        norm_web,
        *mix_flag,
    )

    is_diag = bool(held_locked)
    lock_ll = out / (
        f"diagnostic_locked_{a.revision}.mp4" if is_diag else f"final_locked_lossless_{a.revision}.mp4"
    )
    lock_web = out / (
        f"diagnostic_locked_web_{a.revision}.mp4" if is_diag else f"final_locked_{a.revision}.mp4"
    )
    l_argv = [
        "splice",
        "--source",
        a.source,
        "--meta",
        a.meta,
        "--edits",
        *lock_edits,
        "--shot-audits",
        *lock_audits,
        "--audio",
        a.audio,
        "--report",
        out / f"splice_locked_{a.revision}.json",
        "--output",
        lock_ll,
        *mix_flag,
    ]
    if is_diag:
        l_argv += ["--force-render", "--diagnostic"]
    else:
        l_argv += ["--archival", "--save-manifest", out / f"manifest_locked_{a.revision}.json"]
    lock_rep = _call(*l_argv)

    if is_diag:
        shutil.copy2(lock_ll, lock_web)
    else:
        _call(
            "splice",
            "--source",
            a.source,
            "--meta",
            a.meta,
            "--edits",
            *lock_edits,
            "--shot-audits",
            *lock_audits,
            "--force-render",
            "--diagnostic",
            "--audio",
            a.audio,
            "--report",
            out / f"splice_locked_web_{a.revision}.json",
            "--output",
            lock_web,
            *mix_flag,
        )

    rev_full_norm = _call(
        "review",
        "--source",
        a.source,
        "--candidate",
        norm_web,
        "--meta",
        a.meta,
        "--out-dir",
        out / "review_full_normal",
        "--label",
        f"{a.label} · Normal",
        "--id",
        "full_normal",
        "--revision",
        a.revision,
        "--variant",
        "normal",
        "--pair",
        "full_cut",
    )
    rev_full_lock = _call(
        "review",
        "--source",
        a.source,
        "--candidate",
        lock_web,
        "--meta",
        a.meta,
        "--out-dir",
        out / "review_full_locked",
        "--label",
        f"{a.label} · {'Diagnostic Locked' if is_diag else 'Pixel-Locked'}",
        "--id",
        "full_locked",
        "--revision",
        a.revision,
        "--variant",
        "diagnostic" if is_diag else "pixel_locked",
        "--pair",
        "full_cut",
    )

    ordered_clips = {
        "full_locked": os.path.relpath(Path(rev_full_lock["clip"]).resolve(), out),
        "full_normal": os.path.relpath(Path(rev_full_norm["clip"]).resolve(), out),
        **clips_map,
    }
    ordered_proxies = {
        "full_locked": str(Path(rev_full_lock["proxy"]).resolve()),
        "full_normal": str(Path(rev_full_norm["proxy"]).resolve()),
        **proxy_files,
    }
    clips_json = out / "clips.json"
    save(clips_json, ordered_clips)
    proxies_json = out / "proxies.json"
    save(proxies_json, ordered_proxies)

    return save(
        out / "assembly_summary.json",
        dict(
            status="DIAGNOSTIC_HOLD" if is_diag else "REVIEW",
            revision=a.revision,
            normal=dict(
                status=norm_rep["status"],
                delivery_web=str(norm_web),
                delivery_lossless=str(norm_ll),
                exact_audio_match=norm_rep.get("exact_audio_match"),
                report=norm_rep,
            ),
            locked=dict(
                status=lock_rep["status"],
                delivery_eligible=not is_diag,
                held_shots=held_locked,
                delivery_web=str(lock_web),
                delivery_lossless=str(lock_ll),
                exact_audio_match=lock_rep.get("exact_audio_match"),
                report=lock_rep,
            ),
            artifact_clips_json=str(clips_json),
            artifact_proxies_json=str(proxies_json),
            next="Present proxies from proxies.json to raw_group, bind their URLs into bindings.json, run M catalog, and publish via artifact.",
        ),
    )
