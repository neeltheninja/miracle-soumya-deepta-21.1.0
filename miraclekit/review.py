"""Build the inspection proxy. The physical master is always a separate asset."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse

from .common import atomic, ensure_output, even, ids, load, require, run, save, sha
from .media import inspect_media, ready, same_clock

TEMPLATE = Path(__file__).resolve().parents[1] / "ui" / "studio.html"


def make_proxy(source, after, dest, side=960, webm=False):
    sm = ready(inspect_media(source))
    am = ready(inspect_media(after))
    same_clock(sm, am)
    require(
        not (sm["is_hdr"] or am["is_hdr"]),
        "Use two matched SDR viewing copies for browser QC; retain tagged masters",
    )
    require(96 <= side <= 1920, "Each comparison pane needs a long edge of 96..1920")
    f = min(1, side / max(sm["width"], sm["height"]))
    w = even(sm["width"] * f)
    h = even(sm["height"] * f)
    path = ensure_output(dest, source, after)

    def panel(i, m, name):
        return f"[{i}:{m['video']['index']}]setpts=PTS-STARTPTS,scale={w}:{h}:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1[{name}]"

    graph = panel(0, sm, "s") + ";" + panel(1, am, "e") + ";[s][e]hstack=inputs=2:shortest=1,setsar=1[v]"
    enc = (
        [
            "-c:v",
            "libvpx-vp9",
            "-b:v",
            "0",
            "-crf",
            "20",
            "-row-mt",
            "1",
            "-threads",
            "4",
            "-cpu-used",
            "5",
            "-c:a",
            "libopus",
        ]
        if webm
        else [
            "-c:v",
            "libx264",
            "-crf",
            "14",
            "-preset",
            "veryfast",
            "-threads",
            "4",
            "-movflags",
            "+faststart",
            "-c:a",
            "aac",
        ]
    )
    with atomic(path) as tmp:
        run(
            "-i",
            Path(source).resolve(),
            "-i",
            Path(after).resolve(),
            "-filter_complex",
            graph,
            "-map",
            "[v]",
            "-map",
            "1:a:0?",
            "-fps_mode",
            "cfr",
            "-r",
            sm["rate"],
            "-g",
            str(max(1, round(sm["fps"] * 0.5))),
            "-colorspace",
            "bt709",
            "-color_range",
            "tv",
            "-pix_fmt",
            "yuv420p",
            *enc,
            tmp,
        )
        vm = inspect_media(tmp)
        require(
            vm["count"] == sm["count"]
            and (vm["width"], vm["height"]) == (2 * w, h)
            and abs(vm["duration"] - sm["duration"]) <= 1.1 / sm["fps"],
            "Proxy does not share the master clock",
        )
    return dict(
        frames=sm["count"],
        fps=sm["fps"],
        duration=sm["duration"],
        rate=sm["rate"],
        width=w,
        height=h,
        audio=bool(am["has_audio"]),
        sourceWidth=sm["width"],
        sourceHeight=sm["height"],
        proxy_sha256=sha(path),
    )


def build(a):
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,70}", a.id), "Short portable comparison ID required")
    proxy = out / ("comparison.webm" if a.webm else "comparison.mp4")
    row = make_proxy(a.source, a.candidate, proxy, a.side, a.webm)
    row.update(
        id=a.id,
        label=a.label,
        revision=a.revision,
        video=proxy.name,
        delivery_sha256=sha(a.candidate),
        source_sha256=sha(a.source),
    )
    row["points"] = ids(a.hard_frames, row["frames"])
    row["segments"] = []
    variant = getattr(a, "variant", None) or ""
    pair = getattr(a, "pair", None) or ""
    if variant:
        require(
            variant in ("normal", "pixel_locked", "code_only", "diagnostic"), "Invalid review variant"
        )
        row["variant"] = variant
    if pair:
        row["pair"] = _key(pair, "pair key")
    metrics = []
    master_audit_p = getattr(a, "master_audit", None)
    if master_audit_p and Path(master_audit_p).is_file():
        mj = load(master_audit_p)
        if mj.get("protected_worst") == 0 and mj.get("exact_decoder_rgb_max_255") == 0:
            metrics.append("Master: 0/255 exact")
        if mj.get("exact_audio_match") is True:
            metrics.append("Audio: Exact SHA-256")
        cm = mj.get("render", {}).get("candidate_model")
        if cm:
            metrics.append(f"Engine: {cm}")
        hs = mj.get("render", {}).get("healed_spans")
        if hs:
            metrics.append(f"Healed: {len(hs)} span")
    if metrics:
        row["metrics"] = metrics
    if a.meta:
        m = load(a.meta)
        require(m["sha256"] == row["source_sha256"], "Use the approved cut map for this file")
        row["segments"] = [
            dict(shot=s["shot"], start=s["start_frame"], stop=s["end_frame"] + 1) for s in m["shots"]
        ]
    if a.audit:
        report = load(a.audit)
        require(
            report["artifact_sha256"] == row["delivery_sha256"]
            and report["source_sha256"] == row["source_sha256"],
            "QC report is for another take",
        )
        row["qc"] = report["status"]
        row["issues"] = report["issues"]
        row["warnings"] = report.get("render", {}).get("warnings", [])
        row["points"] = sorted(
            set(row["points"] + [i for spans in report["issues"].values() for i, j in spans])
        )
    save(out / "clip.json", row)
    return {
        "status": "REVIEW",
        "proxy": str(proxy),
        "clip": str(out / "clip.json"),
        "frames": row["frames"],
        "publish": "Manto Artifact",
        "next": "Bind the packed proxy to its clip ID, then run catalog.",
    }


def _key(value, kind="row ID"):
    require(
        isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,70}", value),
        f"Use a stable, short {kind}",
    )
    return value


def _text(value, field="label", cap=180):
    require(isinstance(value, str) and 0 < len(value.strip()) <= cap, f"Invalid {field}")
    return value.strip()


def _digest(s):
    require(isinstance(s, str) and re.fullmatch("[0-9a-f]{64}", s), "Expected a SHA-256 media digest")
    return s


def _url(v):
    # Only an explicitly selected media field is forwarded; never emit the job record.
    if isinstance(v, dict):
        v = v.get("url")
    require(
        isinstance(v, str) and len(v) <= 8192 and not any(c.isspace() for c in v),
        "Resolve the current Manto media pointer first",
    )
    h = urlparse(v)
    require(
        h.scheme == "https"
        and h.hostname
        and not h.username
        and not h.password
        and not h.fragment
        and h.path
        and h.path != "/",
        "Use resolved Manto media from this job, not paths, handles or embedded data",
    )
    return v


def _record(path, key, binding):
    raw = load(path)
    require(
        isinstance(raw, dict) and raw.get("id") == _key(key),
        "A clip ID does not match the selected entry",
    )
    # A schema allow-list prevents paths, context, internal filenames, prompts or account data from leaking into a page.
    row = {
        k: raw[k]
        for k in (
            "id",
            "label",
            "revision",
            "width",
            "height",
            "sourceWidth",
            "sourceHeight",
            "fps",
            "frames",
            "duration",
            "audio",
            "points",
            "segments",
            "delivery_sha256",
            "proxy_sha256",
        )
    }
    row["label"] = _text(row["label"])
    row["revision"] = _text(row["revision"], "revision", 60)
    for k in ("frames", "width", "height", "sourceWidth", "sourceHeight"):
        require(type(row[k]) is int and row[k] > 0, "Expected positive frame count and geometry")
    require(
        type(row["audio"]) is bool and 0 < row["fps"] <= 1000 and row["duration"] > 0,
        "Invalid clock or audio flag",
    )
    require(
        abs(row["duration"] * row["fps"] - row["frames"]) <= 1.15,
        "Incorrect duration for measured clock",
    )
    require(
        all(type(f) is int and 0 <= f < row["frames"] for f in row["points"]),
        "Checkpoint outside the timeline",
    )
    row["points"] = sorted(set(row["points"]))
    _digest(row["proxy_sha256"])
    _digest(row["delivery_sha256"])
    if isinstance(binding, dict) and "sha256" in binding:
        require(binding["sha256"] == row["proxy_sha256"], "Chosen media is not this comparison")
    local = path.parent / Path(raw.get("video", "comparison.mp4")).name
    if local.is_file():
        require(sha(local) == row["proxy_sha256"], "Local comparison has changed")
    blocks = []
    next_frame = 0
    seen = set()
    for b in row["segments"]:
        s, e, k = b["start"], b["stop"], b["shot"]
        require(
            all(type(x) is int for x in (s, e, k))
            and k > 0
            and k not in seen
            and s == next_frame
            and s < e <= row["frames"],
            "Unexpected shot overlap or gap",
        )
        blocks.append(dict(start=s, stop=e, shot=k))
        seen.add(k)
        next_frame = e
    require(not blocks or next_frame == row["frames"], "Incomplete shot coverage")
    row["segments"] = blocks
    row["video"] = _url(binding)
    row["qc"] = raw.get("qc", "REVIEW")
    require(row["qc"] in {"HOLD", "REVIEW", "PASS"}, "Unexpected review status")
    alerts = raw.get("issues", {})
    warnings = raw.get("warnings", [])
    require(isinstance(alerts, dict) and isinstance(warnings, list), "Bad QC flags")
    row["issues"] = {_key(k, "issue code"): True for k in alerts}
    row["warnings"] = [_key(x, "warning code") for x in warnings]
    if raw.get("variant"):
        require(raw["variant"] in ("normal", "pixel_locked", "code_only", "diagnostic"), "Bad variant")
        row["variant"] = raw["variant"]
    if raw.get("pair"):
        row["pair"] = _key(raw["pair"], "pair key")
    if raw.get("metrics"):
        require(isinstance(raw["metrics"], list) and len(raw["metrics"]) <= 8, "Bad metrics list")
        row["metrics"] = [_text(str(x), "metric", 64) for x in raw["metrics"]]
    return row


def _write(out, payload):
    data = (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2) + "\n"
    ).encode()
    require(len(data) <= 4 * 1024 * 1024, "Split this review into smaller Manto Artifacts")
    with atomic(out) as temp:
        temp.write_bytes(data)
    return sha(out)


def _emit(a, payload, count, custom):
    out = ensure_output(a.output, a.clips, a.urls)
    require(out.suffix.lower() == ".json", "Use .json for the artifact data")
    if custom:
        page = ensure_output(out.parent / "studio.html", out, a.clips, a.urls, TEMPLATE)
        data = TEMPLATE.read_bytes()
        require(len(data) <= 1024 * 1024, "Artifact page too large")
        with atomic(page) as temp:
            temp.write_bytes(data)
        name = str(page)
    else:
        name = "review_sheet"
    digest = _write(out, payload)
    return dict(
        status="REVIEW",
        rows=count,
        host="Manto",
        page=name,
        data=str(out),
        catalog_sha256=digest,
        auto_submit=False,
    )


def catalog(a):
    """Create a Manto comparison page and plain payload; never publish or upload here."""
    clips = load(a.clips)
    urls = load(a.urls)
    rows = []
    require(
        isinstance(clips, dict) and isinstance(urls, dict) and set(clips) == set(urls) and clips,
        "Provide one packed proxy per clip ID",
    )
    for key, filename in clips.items():
        rows.append(_record(Path(a.clips).parent / filename, key, urls[key]))
    return _emit(a, {"heading": _text(a.heading), "clips": rows}, len(rows), True)


def sheet(a):
    """Build a native review sheet for a set of stills or unstacked review clips."""
    items = load(a.clips)
    urls = load(a.urls)
    rows = []
    require(
        isinstance(items, dict) and isinstance(urls, dict) and set(items) == set(urls) and items,
        "Provide one review item per binding",
    )
    for k, item in items.items():
        key = _key(k)
        rev = _key(item["revision"], "revision")
        kind = item["kind"]
        label = _text(item["label"])
        require(kind in ("image", "video"), "Review a still or a clip, not a document")
        row = dict(
            id=key + ":" + rev,
            label=label,
            tags={"kind": kind, "revision": rev},
            caption=_text(item.get("caption", "Inspect " + rev), "caption", 600),
        )
        row[kind] = _url(urls[k])
        rows.append(row)
    filters = [{"key": "kind", "label": "Medium"}, {"key": "revision", "label": "Revision"}]
    return _emit(a, dict(heading=_text(a.heading), filters=filters, rows=rows), len(rows), False)


def retakes(a):
    """Never infer approval or auto-run a take from a review. Map only checked marks."""
    data = load(a.catalog)
    reply = load(a.answers)
    require(
        isinstance(reply, dict) and isinstance(reply.get("answers"), list),
        "Expected a returned Manto Artifact review",
    )
    require(bool(a.artifact_id) and a.version > 0, "Bind the published artifact and its exact version")
    require(
        reply.get("artifact_id") == a.artifact_id
        and type(reply.get("version")) is int
        and reply["version"] == a.version,
        "Stale or unrelated artifact feedback",
    )
    require(_digest(a.catalog_sha256) == sha(a.catalog), "Review catalog has changed")
    is_sheet = "rows" in data
    rows = data["rows" if is_sheet else "clips"]
    index = {r["id"]: r for r in rows}
    require(len(index) == len(rows), "Nonunique review keys")
    seen = set()
    jobs = {}
    for mark in reply["answers"]:
        require(isinstance(mark, dict), "Bad review entry")
        if mark.get("redo") is not True:
            continue
        if is_sheet:
            ident = mark["id"]
            require(ident in index, "Review does not contain this shot")
            key, rev = ident.rsplit(":", 1)
            shot = key
            note = {}
        else:
            key = mark["clip"]
            require(key in index, "Review does not contain this clip")
            row = index[key]
            f = mark["frame"]
            rev = row["revision"]
            require(
                rev == mark["revision"] and row["delivery_sha256"] == mark["digest"],
                "Wrong take or outdated review",
            )
            require(type(f) is int and 0 <= f < row["frames"], "Frame outside the clip")
            ident = f"{key}:{rev}:{f}"
            require(mark.get("id", ident) == ident, "Mismatched note ID")
            shot = next((s["shot"] for s in row.get("segments", []) if s["start"] <= f < s["stop"]), key)
            note = {"frame": f, "seconds": round(f / row["fps"], 6)}
        require(ident not in seen, "Duplicate review mark")
        seen.add(ident)
        message = mark.get("note", "")
        require(isinstance(message, str) and len(message) <= 2000, "Invalid note")
        job = jobs.setdefault(f"{key}:{shot}", dict(clip=key, shot=shot, revision=rev, notes=[]))
        job["notes"].append({**note, "note": message})
    ensure_output(a.output, a.catalog, a.answers)
    return save(
        a.output,
        dict(
            status="REVIEW",
            artifact_id=a.artifact_id,
            version=a.version,
            auto_submit=False,
            retakes=jobs,
        ),
    )
