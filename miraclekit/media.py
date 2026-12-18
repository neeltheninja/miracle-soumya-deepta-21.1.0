"""Measured presentation clocks, native YUV pipes, streaming hashes and transactional delivery."""

from __future__ import annotations

import hashlib
import re
import subprocess as sp
import tempfile
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path

import numpy as np

from .common import (
    atomic,
    decimal_seconds,
    ensure_output,
    ff,
    probe_json,
    rat,
    require,
    run,
    sha,
)
from .transfer import HLG, PQ, Color


def inspect_media(p, *, hash_file=False):
    info = probe_json(p, "-show_streams", "-show_format")
    streams = info["streams"]
    v = next(
        (
            s
            for s in streams
            if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    require(v is not None, "No video stream")
    data = probe_json(
        p,
        "-select_streams",
        v["index"],
        "-show_frames",
        "-show_entries",
        "frame=best_effort_timestamp,pts,duration,key_frame,interlaced_frame:frame_side_data=",
    )
    frames = data.get("frames", [])
    n = len(frames)
    require(n > 0, "No decodable frames")
    pts = [int(f.get("best_effort_timestamp", f.get("pts"))) for f in frames]
    tb = rat(v["time_base"])
    require(tb > 0, "Invalid video timebase")
    gaps = np.diff(pts)
    require(np.all(gaps > 0), "Repeated or decreasing presentation timestamps: conform explicitly")
    nominal = rat(v.get("r_frame_rate"))
    avg = rat(v.get("avg_frame_rate"))
    step = (
        Fraction(int(np.median(gaps))) * tb
        if n > 1
        else (rat(frames[0].get("duration")) * tb or 1 / (avg or nominal or 24))
    )
    end = rat(frames[-1].get("duration")) * tb or step
    sec = (pts[-1] - pts[0]) * tb + end
    require(sec > 0, "No usable video clock")
    candidates = [r for r in (nominal, avg, 1 / step) if 0 < r < 1001]
    require(candidates, "Unsupported frame rate")

    def error(r):
        return float(np.max(np.abs((np.asarray(pts) - pts[0]) * float(tb) - np.arange(n) / float(r))))

    fps = min(candidates, key=error) if n > 1 else (avg or nominal or 1 / step)
    jitter = error(fps)
    vfr = jitter > max(float(tb) * 1.1, 0.00012) or (
        n > 2 and abs(float(end - 1 / fps)) > max(float(tb) * 1.1, 0.0005)
    )
    if vfr:
        nearest = (Fraction(1) / step).limit_denominator(1001)
        fps = nominal if nominal > 0 and abs(float(nominal / nearest) - 1) < 0.025 else nearest
    rotation = float(v.get("tags", {}).get("rotate", "0"))
    for sd in v.get("side_data_list", []):
        if "rotation" in sd:
            rotation = float(sd["rotation"])
    rot = round(rotation) % 360
    w, h = v["width"], v["height"]
    sar = rat((v.get("sample_aspect_ratio") or "1:1").replace(":", "/")) or Fraction(1)
    W, H = (h, w) if rot in (90, 270) else (w, h)
    if rot in (90, 270):
        sar = 1 / sar
    interlaced = v.get("field_order", "unknown") not in ("progressive", "unknown", None) or any(
        f.get("interlaced_frame") for f in frames
    )
    pix = v.get("pix_fmt", "")
    match = re.search(r"(9|10|12|14|16)(?:le|be)$", pix)
    bits = int(v.get("bits_per_raw_sample") or (match.group(1) if match else 8)) or 8
    hdr = v.get("color_transfer") in (HLG, PQ)
    reasons = [
        t
        for t, flag in (
            ("rotation", rot),
            ("variable_pts", vfr),
            ("odd", W % 2 or H % 2),
            ("offset", pts[0]),
            ("interlaced", interlaced),
            ("non_square_pixels", sar != 1),
            ("non_420", pix not in ("yuv420p", "yuv420p10le", "yuvj420p")),
            ("depth", bits not in (8, 10)),
        )
        if flag
    ]
    aud = [s for s in streams if s["codec_type"] == "audio"]
    m = dict(
        width=W,
        height=H,
        raw_width=w,
        raw_height=h,
        rotation=rot,
        sar=str(sar),
        is_vfr=bool(vfr),
        interlaced=bool(interlaced),
        count=n,
        rate=str(fps),
        fps=float(fps),
        time_base=str(tb),
        duration=float(sec),
        pts0=pts[0],
        start=str(pts[0] * tb),
        keyframes=[i for i, f in enumerate(frames) if f["key_frame"]],
        pts_ticks=pts,
        jitter_ms=round(1000 * jitter, 6),
        needs_normalize=bool(reasons),
        normalize_reasons=reasons,
        depth=bits,
        is_hdr=hdr,
        codec=v["codec_name"],
        pixel_format=pix,
        has_audio=bool(aud),
        audio_codecs=[s["codec_name"] for s in aud],
        streams=streams,
        video=v,
        unmapped_streams=[
            s["index"] for s in streams if s["index"] != v["index"] and s["codec_type"] != "audio"
        ],
        missing_color_tags=[
            k
            for k in ("color_space", "color_range", "color_transfer", "color_primaries")
            if not v.get(k)
        ],
    )
    if hash_file:
        m["sha256"] = sha(p)
    return m


def ready(m, where="Source"):
    require(
        not m["needs_normalize"],
        f"{where} requires normalize first: {', '.join(m['normalize_reasons'])}",
    )
    if m["is_hdr"]:
        require(
            m["depth"] == 10 and m["video"].get("color_primaries") == "bt2020",
            "Use a tagged HDR10/HLG working master",
        )
    return m


def same_clock(m, other, *, shape=True, why="Timeline"):
    ready(other, why)
    require(
        other["count"] == m["count"] and abs(other["fps"] - m["fps"]) * max(1, m["duration"]) < 0.1,
        f"{why}: frame count or rate mismatch",
    )
    if shape:
        require(
            (m["width"], m["height"]) == (other["width"], other["height"]), f"{why}: wrong dimensions"
        )


def reltime(s, m):
    return rat(s.get("start_time", "0")) - rat(m["start"])


def pcm(p, j):
    h = hashlib.sha256()
    size = 0
    with sp.Popen(
        ff("-i", Path(p).resolve(), "-map", f"0:a:{j}", "-c:a", "pcm_f64le", "-f", "f64le", "pipe:1"),
        stdout=sp.PIPE,
    ) as ps:
        for block in iter(lambda: ps.stdout.read(1 << 20), b""):
            h.update(block)
            size += len(block)
        require(ps.wait() == 0 and size > 0, "Cannot verify decoded audio")
    return h.hexdigest(), size


def audio_packets(p, m, j):
    stream = [s for s in m["streams"] if s["codec_type"] == "audio"][j]
    rows = probe_json(
        p,
        "-select_streams",
        f"a:{j}",
        "-show_packets",
        "-show_entries",
        "packet=pts,data_hash",
        "-show_data_hash",
        "sha256",
    ).get("packets", [])
    require(
        rows and all("pts" in row and "data_hash" in row for row in rows),
        "Cannot verify packet clock or payload",
    )
    tb = rat(stream["time_base"])
    zero = rat(m["start"])
    return [(int(row["pts"]) * tb - zero, row["data_hash"]) for row in rows]


def verify_audio(src, m, out, d, mode="copy"):
    aa = [s for s in m["streams"] if s["codec_type"] == "audio"]
    bb = [s for s in d["streams"] if s["codec_type"] == "audio"]
    if mode == "none":
        require(not bb, "Audio was not omitted")
        return {"status": "removed" if aa else "silent", "exact": None, "tracks": []}
    require(len(aa) == len(bb), "Audio stream count mismatch")
    result = []
    for i, (a, b) in enumerate(zip(aa, bb)):
        require(
            a.get("channels") == b.get("channels") and a.get("sample_rate") == b.get("sample_rate"),
            "Audio format changed",
        )
        dt = float(reltime(a, m) - reltime(b, d))
        rate = int(a["sample_rate"])
        stride = 8 * a["channels"]
        start_tol = max(
            0.0011, 1.1 / rate, float(rat(a.get("time_base"))), float(rat(b.get("time_base")))
        )
        require(
            abs(dt) <= start_tol + (0 if mode == "copy" else 0.025), "Audio shifted relative to video"
        )
        h1, n1 = pcm(src, i)
        h2, n2 = pcm(out, i)
        if mode == "copy":
            require(h1 == h2 and n1 == n2, "PCM differs after remux; inspect edit lists/priming")
        else:
            require(
                abs(n2 - n1) <= max(2048, rate * 0.05) * stride, "Audio length mismatch after transcode"
            )
        pkt = {}
        if mode == "copy":
            require(a["codec_name"] == b["codec_name"], "Audio copy codec changed")
            first = audio_packets(src, m, i)
            second = audio_packets(out, d, i)
            require(len(first) == len(second), "Audio packet count changed")
            shift = max((abs(q[0] - r[0]) for q, r in zip(first, second)), default=0)
            require(float(shift) <= start_tol, "Packet timing drift inside the audio stream")
            pkt = {
                "packet_count": len(first),
                "payload_match": all(q[1] == r[1] for q, r in zip(first, second)),
                "max_packet_shift_s": float(shift),
            }
        result.append(
            dict(
                **pkt,
                index=i,
                codec=b["codec_name"],
                channels=b["channels"],
                sample_rate=rate,
                shift_ms=round(1000 * dt, 4),
                before=h1,
                after=h2,
                samples_before=n1 // stride,
                samples_after=n2 // stride,
            )
        )
    return dict(
        status=("silent" if not aa else "pcm_match" if mode == "copy" else "transcoded"),
        exact=(mode == "copy" if aa else None),
        tracks=result,
    )


def mux(silent, src, m, out, audio="copy", *, expected=None):
    """Place all original audio tracks relative to frame zero, never the candidate's track."""
    ensure_output(out, src, silent)
    with atomic(out) as tmp:
        if not m["has_audio"] or audio == "none":
            run("-i", silent, "-map", "0:v:0", "-c:v", "copy", "-an", "-movflags", "+faststart", tmp)
        else:
            ac = ["-c:a", "copy"] if audio == "copy" else ["-c:a", "aac", "-b:a", "256k"]
            run(
                "-copyts",
                "-i",
                silent,
                "-itsoffset",
                decimal_seconds(-rat(m["start"])),
                "-i",
                Path(src).resolve(),
                "-map",
                "0:v:0",
                "-map",
                "1:a",
                "-c:v",
                "copy",
                *ac,
                "-map_chapters",
                "-1",
                "-avoid_negative_ts",
                "disabled",
                "-movflags",
                "+faststart",
                tmp,
            )
        result = inspect_media(tmp)
        if expected is not None:
            same_clock(expected, result, why="Decoded export")
        audio_audit = verify_audio(src, m, tmp, result, audio)
    return {
        "audio": audio_audit,
        "exact_audio_match": audio_audit["exact"],
        "duration": result["duration"],
        "frames": result["count"],
        "output": str(out),
        "file_sha256": sha(out),
    }


def read_exact(pipe, size):
    out = pipe.read(size)
    require(len(out) == size, f"Short decode: got {len(out)} of {size} bytes")
    return out


def unpack(data, m, c):
    w, h = m["width"], m["height"]
    n = w * h
    arr = np.frombuffer(data, c.dtype)
    return (
        arr[:n].reshape(h, w),
        arr[n : n + n // 4].reshape(h // 2, w // 2),
        arr[n + n // 4 :].reshape(h // 2, w // 2),
    )


@contextmanager
def raw_pipe(args):
    with sp.Popen(
        ff(*args, "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"),
        stdout=sp.PIPE,
        bufsize=4 << 20,
    ) as ps:
        try:
            yield ps.stdout
        finally:
            if ps.poll() is None:
                ps.kill()
            ps.stdout.close()
            ps.wait()


def frames(path, m, *, start=0, stop=None):
    """Presentation order. stop is exclusive; no frame interpolation or repeated last frame."""
    ready(m)
    c = Color.of(m)
    stop = m["count"] if stop is None else stop
    require(0 <= start < stop <= m["count"], "Bad frame interval")
    args = [
        "-threads",
        "2",
        "-noautorotate",
        "-i",
        str(Path(path).resolve()),
        "-map",
        f"0:{m['video']['index']}",
        "-an",
    ]
    if start or stop != m["count"]:
        args += ["-vf", f"trim=start_frame={start}:end_frame={stop}"]
    size = m["width"] * m["height"] * 3 // 2 * (2 if c.depth == 10 else 1)
    with raw_pipe([*args, "-pix_fmt", m["pixel_format"]]) as pipe:
        for _ in range(start, stop):
            yield unpack(read_exact(pipe, size), m, c)


def thumb_stream(path, m, w=128, h=72):
    args = [
        "-threads",
        "2",
        "-i",
        Path(path).resolve(),
        "-map",
        f"0:{m['video']['index']}",
        "-an",
        "-vf",
        f"scale={w}:{h}:flags=area,format=gray",
        "-pix_fmt",
        "gray",
    ]
    with raw_pipe(args) as pipe:
        for _ in range(m["count"]):
            yield np.frombuffer(read_exact(pipe, w * h), "uint8").reshape(h, w)


def frame_hash(path, m):
    h = hashlib.sha256()
    for q in frames(path, m):
        for p in q:
            h.update(p.tobytes())
    return h.hexdigest()


def codecs(c, lossless=False, crf=14):
    if c.depth == 10:
        opts = "log-level=error:pools=2:frame-threads=2:open-gop=0" + (":lossless=1" if lossless else "")
        return [
            "-c:v",
            "libx265",
            "-preset",
            "fast",
            "-tag:v",
            "hvc1",
            "-x265-params",
            opts,
            *([] if lossless else ["-crf", str(crf)]),
            "-pix_fmt",
            c.pix,
            *c.tags,
        ]
    return [
        "-c:v",
        "libx264",
        "-threads",
        "3",
        "-preset",
        "veryfast",
        *(["-qp", "0"] if lossless else ["-crf", str(crf)]),
        "-pix_fmt",
        c.pix,
        *c.tags,
    ]


class Writer:
    def __init__(self, path, m, c, lossless, crf=14):
        self.m = m
        self.c = c
        self.n = 0
        self.h = hashlib.sha256() if lossless else None
        self.ps = sp.Popen(
            ff(
                "-f",
                "rawvideo",
                "-pix_fmt",
                c.pix,
                "-s",
                f"{m['width']}x{m['height']}",
                "-framerate",
                m["rate"],
                *c.tags,
                "-i",
                "pipe:0",
                "-vf",
                c.signal + ",setsar=1",
                "-an",
                *codecs(c, lossless, crf),
                "-movflags",
                "+faststart",
                path,
            ),
            stdin=sp.PIPE,
            bufsize=1 << 20,
        )

    def write(self, q):
        require(len(q) == 3, "Expected three YUV planes")
        for p, s in zip(q, (1, 2, 2)):
            require(
                p.dtype == np.dtype(self.c.dtype)
                and p.shape == (self.m["height"] // s, self.m["width"] // s),
                "Frame shape/depth mismatch",
            )
            data = np.ascontiguousarray(p).data
            if self.h:
                self.h.update(data)
            self.ps.stdin.write(data)
        self.n += 1

    def close(self):
        try:
            self.ps.stdin.close()
        finally:
            self.ps.wait()
        require(self.ps.returncode == 0, "Video encode failed")


@contextmanager
def export(path, m, c, *, original=None, audio="copy", lossless=False, crf=14):
    """One video stream. The receipt is filled only after reopening the actual output."""
    final = ensure_output(path, original)
    receipt = {}
    require(final.suffix.lower() in (".mp4", ".mov"), "Deliver MP4 or MOV")
    with tempfile.TemporaryDirectory(dir=final.parent) as td:
        silent = Path(td) / "picture.mp4"
        ready_file = Path(td) / ("delivery" + final.suffix)
        writer = Writer(silent, m, c, lossless, crf)
        try:
            yield writer.write, receipt
        finally:
            writer.close()
        require(writer.n == m["count"], f"Wrote {writer.n} != {m['count']} frames")
        aud = {"status": "silent", "exact": None}
        if original and m["has_audio"] and audio != "none":
            aud = mux(silent, original, m, ready_file, audio, expected=m)["audio"]
        else:
            if original and m["has_audio"]:
                aud = {"status": "removed", "exact": None}
            silent.replace(ready_file)
        checked = inspect_media(ready_file)
        same_clock(m, checked, why="Decoded export")
        info = Color.of(checked)
        require(
            (info.depth, info.full, info.matrix, info.trc, info.primaries)
            == (c.depth, c.full, c.matrix, c.trc, c.primaries),
            "Output color signaling mismatch",
        )
        if lossless:
            digest = frame_hash(ready_file, checked)
            require(digest == writer.h.hexdigest(), "Lossless encoded sample check failed")
            receipt["decoded_yuv_sha256"] = digest
        ready_file.replace(final)
        receipt.update(
            output=str(path),
            file_sha256=sha(final),
            frames=writer.n,
            duration=checked["duration"],
            rate=checked["rate"],
            bit_depth=c.depth,
            lossless=lossless,
            audio=aud,
            exact_audio_match=aud["exact"],
        )


def normalize(src, out, *, keep_10bit=False, fps=None, tone_map=False, audio="copy"):
    m = inspect_media(src)
    ensure_output(out, src)
    require(
        m["rotation"] in (0, 90, 180, 270),
        "Non-orthogonal display matrix: bake framing in a color-managed NLE",
    )
    require(not (tone_map and not m["is_hdr"]), "Tone map only tagged PQ/HLG inputs")
    require(
        not (m["is_hdr"] and not (keep_10bit or tone_map)),
        "Specify --keep-10bit or opt into --tone-map for HDR",
    )
    rate = rat(fps or m["rate"])
    require(0 < rate <= 240, "Rate must be in (0,240]")
    depth = 10 if keep_10bit and m["depth"] >= 10 else 8
    c = Color.of(m, depth)
    vf = ["setpts=PTS-STARTPTS"]
    if str(m["pixel_format"]).startswith(("yuv", "nv", "p01")):
        vf.append(c.signal)
    if m["interlaced"]:
        vf.append("bwdif=mode=send_frame:parity=auto:deint=all")
    if m["is_vfr"] or fps:
        vf.append(f"fps={rate}:round=near")
    if rat(m["sar"]) != 1:
        vf.append(f"scale={max(2, round(m['width'] * float(rat(m['sar']))))}:ih:flags=lanczos")
    if tone_map:
        require(
            c.primaries == "bt2020" and c.matrix == "bt2020nc",
            "Tone mapping expects BT.2020 non-constant luminance",
        )
        vf.extend(
            [
                "zscale=transfer=linear:npl=100",
                "format=gbrpf32le",
                "zscale=primaries=bt709",
                "tonemap=tonemap=mobius:desat=1.5",
                "zscale=transfer=bt709:matrix=bt709:range=limited",
            ]
        )
        c = Color(depth)
    vf += ["pad=ceil(iw/2)*2:ceil(ih/2)*2", "setsar=1", f"format={c.pix}", c.signal]
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "normalized.mp4"
        run(
            "-i",
            Path(src).resolve(),
            "-map",
            f"0:{m['video']['index']}",
            "-an",
            "-vf",
            ",".join(vf),
            "-r",
            rate,
            "-fps_mode",
            "cfr",
            *codecs(c, True),
            p,
        )
        nm = ready(inspect_media(p), "Normalized video")
        require(
            abs(nm["duration"] - m["duration"]) <= 1.1 / float(rate),
            "Timeline changed by more than one output frame",
        )
        result = mux(p, src, m, out, audio, expected=nm)
    result.update(
        mode="normalize",
        converted_from=m["normalize_reasons"],
        rate=nm["rate"],
        width=nm["width"],
        height=nm["height"],
        depth=nm["depth"],
        tone_map=tone_map,
        not_mapped=m["unmapped_streams"],
    )
    return result
