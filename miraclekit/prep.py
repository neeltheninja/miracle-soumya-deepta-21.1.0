"""Shot prep, reveal-aware anchor selection, fixed and motion-following native windows."""

from __future__ import annotations

import math
from pathlib import Path

import cv2 as cv
import numpy as np

from .clock import shot_map
from .common import (
    atomic,
    box,
    ensure_output,
    even,
    ids,
    load_rgb,
    png,
    ratio,
    require,
    resize,
    run,
    save,
    sha,
    u8,
)
from .fields import field
from .media import codecs, export, frames, inspect_media, ready
from .motion import apply_fit, fit
from .transfer import Color, crop


def anchors(n, sharp, area=None, count=4):
    require(n >= 1 and 1 <= count <= 10 and len(sharp) == n, "Need frames and 1..10 anchors")
    a = np.ones(n) if area is None else np.asarray(area, "f")
    require(len(a) == n and a.max() > 0, "No visible target. Verify the mask before paying for an edit.")
    # The threshold selects useful guide imagery, not the start/end of the render.
    vis = np.flatnonzero(a >= max(0.12 * a.max(), 1e-8))
    first, last = int(vis[0]), int(vis[-1])
    count = min(count, len(vis))
    score = np.sqrt(np.maximum(sharp, 1)) * np.sqrt(a / max(a.max(), 1e-8))

    def best(seq):
        return int(max(seq, key=lambda i: (score[i], -abs(i - (first + last) / 2))))

    if count == 1:
        return [("peak", best(vis))]
    chosen = {first: "entry", last: "exit"}
    if count >= 3:
        chosen[best(vis[1:-1])] = "peak"
    if count >= 4:
        # Reserve the next visible sample after the longest disappearance, if any.
        gaps = np.diff(vis)
        i = int(np.argmax(gaps))
        k = int(vis[i + 1])
        peak = next(j for j, v in chosen.items() if v == "peak")
        if gaps[i] > 2 and k not in chosen:
            chosen[k] = "reentry"
        else:
            early = [int(i) for i in vis if first < i < peak]
            if early:
                chosen[min(early, key=lambda j: abs(j - (first + peak) / 2))] = "early"
    while len(chosen) < count:
        k = max(
            (int(i) for i in vis if i not in chosen),
            key=lambda i: (
                min(abs(i - j) for j in chosen) * (0.5 + 0.5 * score[i] / max(score.max(), 1e-6))
            ),
        )
        chosen[k] = f"pose_{len(chosen) + 1}"
    return [(tag, t) for t, tag in sorted(chosen.items())]


def visible_bounds(mask):
    ys, xs = np.nonzero(mask > 0.08)
    return None if not xs.size else (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)


def roi_path(bounds, w, h, *, follow=False, margin=112, max_short=720, aspect=None):
    """Clip smoothed centres to the safe region. Never resize away a too-large target."""
    data = [b for b in bounds if b is not None]
    require(data, "No support for native crop")
    require(margin >= 8 and max_short >= 32, "Window parameters are too small")
    all_bounds = (
        min(b[0] for b in data),
        min(b[1] for b in data),
        max(b[2] for b in data),
        max(b[3] for b in data),
    )
    if not follow:
        bounds = [all_bounds] * len(bounds)
        data = [all_bounds]

    def padded(b):
        return (
            max(0, b[0] - margin),
            max(0, b[1] - margin),
            min(w, b[2] + margin),
            min(h, b[3] + margin),
        )

    pads = [padded(b) for b in data]
    rw = max(2 * ((b[2] - b[0] + 2) // 2) for b in pads)
    rh = max(2 * ((b[3] - b[1] + 2) // 2) for b in pads)
    rw = min(w, max(256, rw))
    rh = min(h, max(256, rh))
    if aspect:
        ar = ratio(aspect)
        u, v = ar.numerator, ar.denominator
        factor = math.ceil(max(rw / u, rh / v) / 2) * 2
        rw, rh = u * factor, v * factor
    require(
        rw <= w and rh <= h and min(rw, rh) <= max_short and max(rw, rh) <= max_short * 2,
        "No safe native window. Increase its cap, change aspect, use --follow or use a full shot.",
    )
    good = [i for i, b in enumerate(bounds) if b is not None]
    cx = np.interp(np.arange(len(bounds)), good, [(bounds[i][0] + bounds[i][2] - rw) / 2 for i in good])
    cy = np.interp(np.arange(len(bounds)), good, [(bounds[i][1] + bounds[i][3] - rh) / 2 for i in good])
    if follow:

        def damp(v):
            return cv.GaussianBlur(v[None, :], (15, 1), 2.7, borderType=cv.BORDER_REPLICATE).ravel()

        cx, cy = damp(cx), damp(cy)
    out = []

    def safe(v, left, right, span, end):
        low = max(0, 2 * math.ceil((right - span) / 2))
        high = min(end - span, 2 * (left // 2))
        require(high >= low, "Target leaves the protected crop margin")
        return int(max(low, min(2 * round(v / 2), high)))

    for b, x, y in zip(bounds, cx, cy):
        l, t, r, d = padded(b) if b is not None else (w, h, 0, 0)
        out.append([safe(x, l, r, rw, w), safe(y, t, d, rh, h), rw, rh])
    return out


def cut(src, m, start, stop, out, *, lossless=False):
    ready(m)
    require(0 <= start < stop <= m["count"], "Invalid shot")
    ensure_output(out, src)
    cs = Color.of(m)
    with atomic(out) as tmp:
        run(
            "-i",
            Path(src).resolve(),
            "-map",
            f"0:{m['video']['index']}",
            "-an",
            "-vf",
            f"trim=start_frame={start}:end_frame={stop},setpts=PTS-STARTPTS,{cs.signal},setsar=1",
            "-fps_mode",
            "passthrough",
            *codecs(cs, lossless, 11),
            "-movflags",
            "+faststart",
            tmp,
        )
        info = ready(inspect_media(tmp), "Shot")
        require(info["count"] == stop - start, "Shot count mismatch")
        if lossless:
            # Lossless must mean the source samples, not just the encoder setting.
            for x, y in zip(frames(src, m, start=start, stop=stop), frames(tmp, info), strict=True):
                require(all(np.array_equal(a, b) for a, b in zip(x, y)), "Shot sample mismatch")
    return info


def frame_png(q, spec, out):
    require(
        not spec.hdr, "PNG preview needs a tone-mapped SDR proxy. Keep the HDR working master separate."
    )
    png(out, u8(spec.rgb(q)))


def last_frame(a):
    m = ready(inspect_media(a.video))
    f = a.frame
    if f < 0:
        f += m["count"]
    require(0 <= f < m["count"], "Frame index out of range")
    frame_png(next(frames(a.video, m, start=f, stop=f + 1)), Color.of(m), a.output)
    return dict(frame=f, time=f / m["fps"], output=a.output)


def scout_bounds(a, w, h):
    base = load_rgb(a.from_scout_orig)
    raw = resize(load_rgb(a.from_scout_edit), base.shape[1], base.shape[0])
    M, info = fit(base, raw)
    require(info["ok"], "Scout geometry changed; use a tracked target or a larger crop")
    d = np.max(cv.absdiff(base, apply_fit(raw, M)), axis=2)
    smooth = cv.GaussianBlur(d, (3, 3), 0.65)
    flag = (smooth > max(16, np.percentile(smooth, 50) * 4)).astype("uint8")
    n, labels, stats, _ = cv.connectedComponentsWithStats(flag, connectivity=8)
    good = np.flatnonzero(stats[1:, 4] >= 8) + 1
    support = visible_bounds(np.isin(labels, good))
    require(support is not None, "No clear scout change; inspect or seed the target")
    return tuple(int(round(x * k)) for x, k in zip(support, [w / base.shape[1], h / base.shape[0]] * 2))


def prepare(a):
    m = ready(shot_map(a.source, a.meta))
    src = a.source
    W, H = m["width"], m["height"]
    require(
        not m["is_hdr"],
        "Use an approved SDR proxy for image/video model handoff. Native local effects can keep PQ/HLG.",
    )
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    selected = {int(k) for k in a.shots.split(",")} if a.shots else {s["shot"] for s in m["shots"]}
    require(selected and selected <= {s["shot"] for s in m["shots"]}, "Shot ID not found")
    require(
        not (a.from_mask or a.context or a.from_scout_orig or a.anchor_frames) or len(selected) == 1,
        "Masks, scout pairs and explicit anchor frames are shot-local",
    )
    require(
        not (a.from_mask and a.window) and not (a.full_frame and a.window), "Choose one crop strategy"
    )
    require(
        not a.follow or a.from_mask and not a.full_frame,
        "--follow requires a shot mask and a native crop",
    )
    require(bool(a.from_scout_orig) == bool(a.from_scout_edit), "Need both scout images")
    require(not a.context or a.from_mask, "Supply a primary mask with --context")
    require(not a.active_only or a.from_mask, "Active-only needs a visibility track")
    results = {}
    spec = Color.of(m)
    for s in m["shots"]:
        k = s["shot"]
        n = s["frames"]
        lo = 0
        hi = n - 1
        if k not in selected:
            continue
        master = out / f"s{k}.mp4"
        mm = cut(src, m, s["start_frame"], s["end_frame"] + 1, master, lossless=True)
        if a.scout_only:
            thumb = out / f"s{k}_scout.png"
            frame_png(next(frames(master, mm, start=n // 2, stop=n // 2 + 1)), spec, thumb)
            results[k] = dict(shot_video=str(master), scout_png=str(thumb), frames=n)
            continue
        area = None
        bounds = []
        r = [0, 0, W, H]
        path = [r] * n
        if a.from_mask:
            area = []
            for primary, extra in zip(field(a.from_mask, mm), field(a.context, mm), strict=True):
                area.append(float(primary.sum()))
                bounds.append(visible_bounds(primary if extra is None else np.maximum(primary, extra)))
            require(max(area) >= 2, "The target is absent from the supplied track")
            if a.active_only:
                vis = [i for i, b in enumerate(bounds) if b]
                require(vis, "No visible interval")
                lo = max(0, vis[0] - 4)
                hi = min(n - 1, vis[-1] + 4)
        elif a.from_scout_orig:
            bounds = [scout_bounds(a, W, H)] * n
        if not a.full_frame:
            if a.window:
                path = [list(box(a.window, W, H))] * n
            elif bounds:
                path = roi_path(
                    bounds,
                    W,
                    H,
                    follow=a.follow,
                    margin=a.margin,
                    max_short=a.max_short,
                    aspect=a.force_ar,
                )
        path = path[lo : hi + 1]
        r = path[0]
        rw, rh = r[2:]
        an = len(path)
        full = r == [0, 0, W, H]
        scale = min(1, 1080 / min(rw, rh), 1920 / max(rw, rh)) if full and not a.native else 1
        pw, ph = even(rw * scale), even(rh * scale)
        if a.pack_fps:
            require(1 <= float(ratio(a.pack_fps)) <= 120, "Invalid packed fps")
        rate = ratio(a.pack_fps or mm["rate"])
        pf = float(rate)
        require(0 <= a.pad_min_s <= 45, "Invalid pad duration")
        packed = max(an, math.ceil(float(rate) * a.pad_min_s - 1e-8))
        ltx = packed <= 241 and 20 <= pf <= 30 and min(pw, ph) <= 1080 and max(pw, ph) <= 1920
        if a.require_ltx:
            require(ltx, "LTX limits exceeded: window or explicitly choose a different route")
        proxy = out / f"s{k}_roi.mp4"
        pm = dict(
            mm,
            width=pw,
            height=ph,
            count=packed,
            rate=str(rate),
            fps=pf,
            duration=packed / pf,
            has_audio=False,
        )
        sharp = []
        with export(proxy, pm, spec, crf=10) as (write, receipt):
            for i, q in enumerate(frames(master, mm, start=lo, stop=hi + 1)):
                local = crop(q, path[i])
                img = local[0]
                if bounds and bounds[lo + i]:
                    x0, y0, x1, y1 = bounds[lo + i]
                    x, y = path[i][:2]
                    img = img[y0 - y : y1 - y, x0 - x : x1 - x]
                thumb = cv.resize(img, (128, 96), interpolation=cv.INTER_AREA).astype("f")
                sharp.append(float(cv.Laplacian(thumb, cv.CV_32F).var()))
                buf = (
                    local
                    if scale == 1
                    else tuple(
                        cv.resize(t, (pw // z, ph // z), interpolation=cv.INTER_AREA)
                        for t, z in zip(local, (1, 2, 2))
                    )
                )
                write(buf)
            for _ in range(packed - an):
                write(buf)
        area = area[lo : hi + 1] if area else None
        if a.anchor_frames:
            idx = ids(a.anchor_frames, n)
            require(
                0 < len(idx) <= 10 and all(lo <= i <= hi for i in idx),
                "Explicit anchors must be within the active shot",
            )
            if area is not None:
                require(
                    all(area[i - lo] >= 0.12 * max(area) for i in idx),
                    "Pick visible anchors; do not condition on a hidden target",
                )
            selected_frames = [(f"key_{i}", i - lo) for i in idx]
        else:
            selected_frames = anchors(an, sharp, area, a.n_anchors)
        todo = {i: tag for tag, i in selected_frames}
        heroes = {}
        times = []
        for i, q in enumerate(frames(proxy, inspect_media(proxy), stop=max(todo) + 1)):
            if i in todo:
                tag = todo[i]
                hp = out / f"s{k}_roi_{tag}.png"
                frame_png(q, spec, hp)
                t = round(i / pf, 7)
                times.append(t)
                heroes[tag] = dict(
                    png=str(hp), shot_frame=i + lo, roi_frame=i, keyframe_time=t, sha256=sha(hp)
                )
        gap = (
            0
            if area is None
            else max(
                (
                    abs(b - a)
                    for a, b in zip(
                        [i for i, v in enumerate(area) if v > 0],
                        [i for i, v in enumerate(area) if v > 0][1:],
                    )
                ),
                default=0,
            )
        )
        rm = dict(
            shot=k,
            shot_video=str(master),
            shot_sha256=sha(master),
            source_sha256=m["sha256"],
            roi_video=str(proxy),
            packed_sha256=receipt["file_sha256"],
            roi=r,
            full_frame=full,
            packed_dims=[pw, ph],
            orig_dims=[W, H],
            shot_frames=n,
            active_span=[lo, hi],
            active_frames=an,
            out_frames=packed,
            packed_fps=pf,
            packed_rate=str(rate),
            seconds=packed / pf,
            tail_hold=packed - an,
            heroes=heroes,
            keyframe_times=times,
            ltx_eligible=ltx,
            pixel_density_ratio=pw / rw,
            visibility_gap=gap,
            margin=a.margin if bounds and not full else None,
            billing_warning=(
                f"{mm['fps'] / pf:.3g}x duration from rate packing; check motion and price"
                if abs(pf - mm["fps"]) > 0.01
                else None
            ),
        )
        if a.follow:
            rm["roi_path"] = path
        if area is not None:
            rm["visibility_areas"] = area
        file = out / f"s{k}_roi_meta.json"
        save(file, rm)
        results[k] = {key: val for key, val in rm.items() if key not in ("visibility_areas", "roi_path")}
        results[k]["roi_meta"] = str(file)
    return results


def window_bounds(n, limit, overlap):
    require(n > 0 and limit > 0 and 0 <= overlap <= limit // 3, "Invalid window parameters")
    count = max(1, math.ceil((n - overlap) / (limit - overlap)))
    total = n + (count - 1) * overlap
    length, extra = divmod(total, count)
    start = 0
    result = []
    for k in range(count):
        end = start + length + int(k < extra)
        result.append(
            dict(
                window=k + 1,
                start=start,
                stop=end,
                frames=end - start,
                overlap_prev=overlap if k else 0,
                anchor_from_prev=(start - result[-1]["start"] if k and overlap else None),
            )
        )
        start = end - overlap
    require(
        result[-1]["stop"] == n and all(x["frames"] <= limit for x in result), "Invalid window coverage"
    )
    return result


def cut_windows(a):
    m = ready(inspect_media(a.source, hash_file=True))
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    wins = window_bounds(m["count"], a.window_frames, a.overlap)
    for win in wins:
        p = out / f"w{win['window']:03d}.mp4"
        cut(a.source, m, win["start"], win["stop"], p, lossless=True)
        win.update(video=p.name, sha256=sha(p))
    report = dict(
        windows=wins,
        total_frames=m["count"],
        rate=m["rate"],
        fps=m["fps"],
        overlap=a.overlap,
        source_sha256=m["sha256"],
    )
    return save(out / "windows.json", report)
