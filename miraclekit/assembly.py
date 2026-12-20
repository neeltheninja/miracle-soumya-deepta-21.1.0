"""One-clock overlap selection, verified stream-copy and portable retake manifests."""

from __future__ import annotations

import hashlib
import os
import subprocess as sp
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np

from .clock import shot_map
from .common import Refuse, atomic, decimal_seconds, ensure_output, load, rat, require, run, save, sha
from .media import export, frame_hash, frames, inspect_media, mux, ready, same_clock
from .transfer import Color


def _format(c):
    return c.depth, c.full, c.matrix, c.primaries, c.trc, c.chroma


def _conform(q, src, dst):
    if src == dst:
        return q
    return dst.planes(dst.convert(src.rgb(q), src))


def overlap_cost(p, q, peak):
    # Test luma AND chroma. A small high contrast moving object can be lost in the frame mean.
    errors = []
    for x, y in zip(p, q):
        d = cv.absdiff(x, y).astype("f") * (255 / peak)
        tiles = cv.resize(d, (16, 9), interpolation=cv.INTER_AREA)
        errors.append(
            0.5 * float(d.mean()) + 0.3 * float(np.percentile(tiles, 95)) + 0.2 * float(np.max(tiles))
        )
    return max(errors)


def stitch(a):
    from .checked import check_windows, governed

    if a.window_audits or governed():
        return check_windows(a, _stitch)
    return _stitch(a)


def _stitch(a):
    sm = ready(inspect_media(a.source, hash_file=True))
    dst = Color.of(sm)
    spec = load(a.windows_json)
    wins = spec["windows"]
    require(
        spec.get("source_sha256") == sm["sha256"] and len(a.clips) == len(wins),
        "Wrong window manifest or clip count",
    )
    ensure_output(a.output, a.source, *a.clips)
    joins = []
    running = 0
    tail = []
    overlap = int(spec["overlap"])
    n = sm["count"]
    require(
        0 <= overlap
        and overlap * sm["width"] * sm["height"] * 3 * (2 if dst.depth == 10 else 1) < 1_500_000_000,
        "Overlap buffer too large: shorten it",
    )
    with export(a.output, sm, dst, original=a.source, audio=a.audio, lossless=a.archival) as (
        write,
        rep,
    ):
        for k, (window, clip) in enumerate(zip(wins, a.clips)):
            cm = ready(inspect_media(clip))
            cc = Color.of(cm)
            target = window["frames"]
            ov = window["overlap_prev"]
            require(
                cm["count"] == target and abs(cm["fps"] - sm["fps"]) * cm["duration"] < 0.1,
                "Finish each window back to its own exact source clock first",
            )
            require(
                (sm["width"], sm["height"]) == (cm["width"], cm["height"]), "Window resolution mismatch"
            )
            require(
                window["start"] == running
                and window["stop"] - window["start"] == target
                and len(tail) == ov,
                "Invalid overlap indices",
            )
            trim = overlap if k < len(wins) - 1 else 0
            require(ov + trim <= target, "Overlaps intersect")
            seq = (_conform(q, cc, dst) for q in frames(clip, cm))
            if ov:
                incoming = [next(seq) for _ in range(ov)]
                errors = np.float32([overlap_cost(p, q, dst.peak) for p, q in zip(tail, incoming)])
                # Compare the same source moment on both sides. Switch once, never ghosts from two poses.
                local = (errors + np.r_[errors[0], errors[:-1]]) * 0.5
                j = int(np.argmin(local + 0.15 * np.abs(np.arange(ov) - (ov - 1) / 2)))
                loss = float(local[j])
                need_review = loss > a.max_join
                if a.join == "blend":
                    require(
                        float(np.max(errors)) < min(4, a.max_join),
                        "Dissolve disabled: overlap disagreement could double outlines",
                    )
                joins.append(
                    dict(
                        start=running,
                        frame=running + j,
                        cost=round(loss, 3),
                        max=round(float(np.max(errors)), 3),
                        hold=need_review,
                        method=a.join,
                    )
                )
                for i in range(ov):
                    q = tail[i] if i < j else incoming[i]
                    if a.join == "blend":
                        t = (i + 1) / (ov + 1)
                        q = tuple(
                            np.rint(x * (1 - t) + y * t).astype(x.dtype)
                            for x, y in zip(tail[i], incoming[i])
                        )
                    write(q)
                    running += 1
                del incoming
            tail = []
            for _ in range(ov, target - trim):
                write(next(seq))
                running += 1
            for _ in range(trim):
                tail.append(next(seq))
            require(next(seq, None) is None, "Unexpected additional window frame")
        require(running == n and not tail, "Unconsumed window frames")
    return save(
        a.report,
        dict(
            rep,
            joins=joins,
            status="HOLD" if any(j["hold"] for j in joins) else "REVIEW",
            reason="No automatic visual acceptance",
        ),
    )


def _load_manifest(a, m):
    edits = {}
    parent = None
    if a.manifest:
        p = Path(a.manifest)
        data = load(p)
        parent = sha(p)
        if data.get("schema") == "miracle/1":
            require(
                data["source_sha256"] == m["sha256"]
                and data["layout"]
                == [[x["shot"], x["start_frame"], x["end_frame"]] for x in m["shots"]],
                "Manifest source or shot map changed",
            )
            for k, item in data["shots"].items():
                path = (p.parent / item["file"]).resolve()
                require(
                    path.is_file() and sha(path) == item["sha256"], f"Take {k} was changed or removed"
                )
                edits[int(k)] = path
        else:
            # v20 flat manifests used absolute paths. Relative legacy paths refer to the manifest folder.
            for k, v in data.items():
                edits[int(k)] = (p.parent / v).resolve()
    assignments = set()
    valid = {s["shot"] for s in m["shots"]}
    for assignment in a.edits or []:
        key, val = assignment.split("=", 1)
        k = int(key)
        require(
            k in valid and k not in assignments,
            "Unknown or repeated shot; combine same-shot layers before assembly",
        )
        assignments.add(k)
        if val == "source":
            edits.pop(k, None)
        else:
            edits[k] = Path(val).resolve()
    require(set(edits) <= valid and (a.manifest or a.edits), "Provide a valid manifest and/or edits")
    return edits, parent


def _segments(m, edits):
    result = []
    for s in m["shots"]:
        k = s["shot"]
        start, stop = s["start_frame"], s["end_frame"] + 1
        if k not in edits and result and result[-1][0] is None:
            result[-1] = (None, result[-1][1], stop)
        else:
            result.append((k if k in edits else None, start, stop))
    return result


def _expected(src, m, edits, infos, segments):
    """Decode the master once, advancing even through replacements. No held clips in memory."""
    original = frames(src, m)
    dst = Color.of(m)
    for k, start, stop in segments:
        if k is None:
            for _ in range(stop - start):
                yield next(original)
        else:
            g = frames(edits[k], infos[k])
            color = Color.of(infos[k])
            for _ in range(stop - start):
                next(original)
                yield _conform(next(g), color, dst)
            require(next(g, None) is None, "Edited clip overrun")
    require(next(original, None) is None, "Source overrun")


def _try_copy(src, m, edits, infos, segs, path):
    # Only attempt matching random-access boundaries. A key flag is not sufficient proof:
    # re-decode and check every sample AND the presentation clock before committing any copy.
    if m["codec"] not in ("h264", "hevc"):
        return False
    if any(
        i["codec"] != m["codec"]
        or _format(Color.of(i)) != _format(Color.of(m))
        or i["keyframes"][:1] != [0]
        for i in infos.values()
    ):
        return False
    if any(s not in m["keyframes"] for k, s, t in segs if k is None):
        return False
    with TemporaryDirectory() as folder:
        d = Path(folder)
        manifest = d / "parts.txt"
        lines = ["ffconcat version 1.0"]
        for i, (k, st, en) in enumerate(segs):
            p = d / f"part{i}.mp4"
            seek = [] if k is not None else ["-ss", decimal_seconds(st / rat(m["rate"]))]
            run(
                *seek,
                "-i",
                Path(src).resolve() if k is None else edits[k],
                "-map",
                "0:v:0",
                "-frames:v",
                en - st,
                "-an",
                "-c:v",
                "copy",
                p,
            )
            lines += ["file " + p.name, "duration " + decimal_seconds((en - st) / rat(m["rate"]))]
        manifest.write_text("\n".join(lines) + "\n")
        run(
            "-f",
            "concat",
            "-safe",
            "1",
            "-i",
            manifest,
            "-map",
            "0:v:0",
            "-c:v",
            "copy",
            "-movflags",
            "+faststart",
            path,
        )
        dm = inspect_media(path)
        same_clock(m, dm, why="Stream copy")
        if Color.of(dm) != Color.of(m):
            return False
        h = hashlib.sha256()
        for frame in _expected(src, m, edits, infos, segs):
            for plane in frame:
                h.update(plane.tobytes())
        return frame_hash(path, dm) == h.hexdigest()


def splice(a):
    m = ready(shot_map(a.source, a.meta))
    edits, parent = _load_manifest(a, m)
    segments = _segments(m, edits)
    ensure_output(a.output, a.source, a.manifest, a.meta, *edits.values())
    if a.save_manifest:
        dest = ensure_output(a.save_manifest, a.manifest, a.source, a.meta, a.output, *edits.values())
        require(not dest.exists(), "Immutable manifest: choose a new version filename")
    infos = {}
    for k, st, en in segments:
        if k is None:
            continue
        info = ready(inspect_media(edits[k], hash_file=True), f"Shot {k}")
        same_clock(dict(m, count=en - st, duration=(en - st) / m["fps"]), info, why=f"Shot {k}")
        require(
            Color.of(info) == Color.of(m) or a.convert,
            "Shot color tags/bit depth differ. Conform explicitly or review --convert.",
        )
        infos[k] = info
    from .checked import enforce_shots

    audited = enforce_shots(a, m, edits, infos)
    fast = False
    if not a.force_render:
        with TemporaryDirectory() as d:
            silent = Path(d) / "joined.mp4"
            try:
                fast = _try_copy(a.source, m, edits, infos, segments, silent)
            except (sp.CalledProcessError, Refuse, StopIteration):
                fast = False
            if fast:
                receipt = mux(silent, a.source, m, a.output, a.audio, expected=m)
    if not fast:
        with export(
            a.output, m, Color.of(m), original=a.source, audio=a.audio, lossless=a.archival, crf=a.crf
        ) as (write, receipt):
            for q in _expected(a.source, m, edits, infos, segments):
                write(q)
    if a.save_manifest:
        manifest = dict(
            schema="miracle/1",
            source_sha256=m["sha256"],
            layout=[[x["shot"], x["start_frame"], x["end_frame"]] for x in m["shots"]],
            parent_sha256=parent,
            shot_audits=audited,
            output_sha256=receipt["file_sha256"],
            shots={
                str(k): {
                    "file": os.path.relpath(p, dest.parent),
                    "sha256": infos[k]["sha256"],
                    "frames": infos[k]["count"],
                }
                for k, p in sorted(edits.items())
            },
        )
        save(dest, manifest)
    held = audited.pop("_diagnostic_held_shots", []) if isinstance(audited, dict) else []
    diag = bool(getattr(a, "diagnostic", False))
    report = dict(
        receipt,
        status="DIAGNOSTIC_HOLD" if (diag or held) else "REVIEW",
        delivery_eligible=not (diag or held),
        held_shots=held,
        mode="verified_copy" if fast else "lossless_encode" if a.archival else "web_encode",
        edited_shots=sorted(edits),
        shot_audits=audited,
        manifest=a.save_manifest,
        unmapped=m["unmapped_streams"],
    )
    return save(a.report, report)


def mux_stems(a):
    m = ready(inspect_media(a.video))
    dest = ensure_output(a.output, a.video, a.voice, a.background)
    require(
        a.offset_ms >= 0 and 0 <= a.voice_gain <= 12 and 0 <= a.bg_gain <= 12,
        "Check offset and linear gains",
    )
    # Intentional audio edit: do not label as a PCM match. Preserve the picture stream.
    args = ["-i", Path(a.video).resolve(), "-i", Path(a.voice).resolve()]
    stem = f"[1:a:0]aresample=48000,asetpts=PTS-STARTPTS,volume={a.voice_gain},adelay={a.offset_ms}:all=1[v];"
    if a.background:
        args += ["-i", Path(a.background).resolve()]
        stem += f"[2:a:0]aresample=48000,asetpts=PTS-STARTPTS,volume={a.bg_gain}[b];[b][v]amix=inputs=2:duration=longest:normalize=0,"
    else:
        stem += "[v]"
    stem += f"alimiter=limit=0.96:level=0:latency=1,apad,atrim=end={m['duration']:.9f}[audio]"
    with atomic(dest) as out:
        run(
            *args,
            "-filter_complex",
            stem,
            "-map",
            "0:v:0",
            "-c:v",
            "copy",
            "-map",
            "[audio]",
            "-c:a",
            "aac",
            "-b:a",
            "256k",
            "-movflags",
            "+faststart",
            out,
        )
        om = inspect_media(out)
        same_clock(m, om)
        require(
            om["has_audio"] and frame_hash(a.video, m) == frame_hash(out, om),
            "Mux picture or sound failed verification",
        )
    return dict(
        status="REVIEW",
        output=str(dest),
        frames=m["count"],
        audio="intentional_mix",
        picture="checked decoded match",
    )
