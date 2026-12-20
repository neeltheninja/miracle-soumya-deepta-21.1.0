"""Cut candidates and monotone, endpoint-constrained shot clocks."""

from __future__ import annotations

from fractions import Fraction

import cv2 as cv
import numpy as np

from .common import ids, load, require, save
from .media import inspect_media, thumb_stream


def probe(a):
    m = inspect_media(a.input, hash_file=True)
    n = m["count"]
    src = a.input
    if a.cuts is not None:
        cuts = [] if a.cuts in ("none", "") else ids(a.cuts, n)
        origin = "specified"
    else:
        last = None
        changes = []
        for frame in thumb_stream(src, m):
            if last is not None:
                changes.append(float(cv.absdiff(frame, last).mean()))
            last = frame
        cuts = []
        for i, change in enumerate(changes):
            near = changes[max(0, i - 7) : i] + changes[i + 1 : i + 8]
            if change > max(15, (np.median(near) if near else 0) * 4 + 4):
                cuts.append(i + 1)
        origin = "proposed: inspect flashes, fast pans, dissolves and fast cuts"
    require(not cuts or cuts[0] > 0, "Frame 0 is implicit")
    m["cuts"] = cuts
    m["boundary_source"] = origin
    times = [float(v) * float(Fraction(m["time_base"])) for v in m["pts_ticks"]]
    times.append(times[0] + m["duration"])
    m["shots"] = [
        dict(
            shot=i + 1,
            start_frame=s,
            end_frame=e - 1,
            frames=e - s,
            start_s=round(times[s] - times[0], 6),
            end_s=round(times[e] - times[0], 6),
        )
        for i, (s, e) in enumerate(zip([0] + cuts, cuts + [n]))
    ]
    save(a.out_json, m)
    return {k: v for k, v in m.items() if k not in ("video", "streams", "pts_ticks", "keyframes")}


def shot_map(path, p):
    m = inspect_media(path, hash_file=True)
    if not p:
        m["shots"] = [{"shot": 1, "start_frame": 0, "end_frame": m["count"] - 1, "frames": m["count"]}]
        return m
    info = load(p)
    require(info.get("sha256") == m["sha256"], "The shot map belongs to a different source")
    seen = set()
    cursor = 0
    for s in info["shots"]:
        k = s["shot"]
        count = s["end_frame"] + 1 - s["start_frame"]
        require(
            k not in seen
            and k >= 1
            and count == s["frames"]
            and count > 0
            and s["start_frame"] == cursor,
            "Shot map has a duplicate, gap, overlap or count error",
        )
        seen.add(k)
        cursor += count
    require(cursor == m["count"], "Shot map does not cover the full source")
    m["shots"] = info["shots"]
    return m


def descriptor(y):
    g = cv.resize(y, (64, 40), interpolation=cv.INTER_AREA).astype("f")
    x = cv.Sobel(g, cv.CV_32F, 1, 0)
    z = cv.Sobel(g, cv.CV_32F, 0, 1)
    v = np.hypot(x, z).ravel()
    return v / max(float(np.linalg.norm(v)), 1e-6)


def align_indices(source, edit, radius=4, *, uniform=False, search_equal=False):
    """No frame synthesis. Regularize skips/repeats and fall back to a uniform timeline for ambiguous content."""
    n = len(source)
    k = len(edit)
    require(n and k, "Empty timeline")
    if n == 1:
        return [0]
    require(k >= 2, "A one-frame candidate cannot cover a moving shot")
    lin = np.linspace(0, k - 1, n)
    baseline = np.rint(lin).astype(int).tolist()
    if (n == k and not search_equal) or uniform or min(n, k) < 6:
        return baseline
    step = (k - 1) / (n - 1)
    width = max(1, min(int(radius), 10))
    # O(frames * radius) backtracking table, not O(n^2).
    prior = {0: 0.0}
    trace = [{}]

    def loss(i, j):
        return float(1 - np.clip(np.dot(source[i], edit[j]), -1.0, 1.0))

    for i in range(1, n):
        j0 = baseline[i]
        now = {}
        back = {}
        choices = range(max(0, j0 - width), min(k, j0 + width + 1)) if i < n - 1 else (k - 1,)
        for j in choices:
            cost = loss(i, j) + 0.011 * abs(j - lin[i])
            paths = (
                (v + cost + 0.023 * abs(j - p - step) + (0.015 if p == j else 0), p)
                for p, v in prior.items()
                if 0 <= j - p <= max(2, int(np.ceil(step)) + 1)
            )
            score, p = min(paths, default=(np.inf, None))
            if p is not None:
                now[j] = score
                back[j] = p
        trace.append(back)
        prior = now
    if k - 1 not in prior:
        return baseline
    result = [k - 1]
    for i in range(n - 1, 0, -1):
        result.append(trace[i][result[-1]])
    result = result[::-1]
    improvement = np.mean([loss(i, x) - loss(i, y) for i, (x, y) in enumerate(zip(baseline, result))])
    return result if improvement > 0.005 else baseline


def mapping(path, m, cm, active, packed, *, mode="auto", packed_rate=None, rois=None):
    lo, hi = active
    n = hi - lo + 1
    count = cm["count"]
    packed = packed or n
    require(0 <= lo <= hi < m["count"] and n <= packed, "Invalid active span")
    expected = packed / (packed_rate or m["fps"])
    if mode != "stretch":
        require(
            abs(cm["duration"] - expected) <= max(0.12, min(0.55, 0.17 * expected)),
            "Candidate timing changed materially. Check padding and re-edit, or explicitly select --timing stretch after review.",
        )
    usable = max(1, min(count, round(count * n / packed)))
    if mode == "exact":
        require(
            count == packed and abs(cm["fps"] - (packed_rate or m["fps"])) < 0.003,
            "Expected exact candidate clock",
        )
    if n == usable and mode != "content":
        return list(range(n))
    if mode == "stretch" or mode == "uniform":
        return align_indices([0] * n, [0] * usable, uniform=True)
    if n == 1:
        return [0]
    S = []
    G = []
    for i, y in enumerate(thumb_stream(path, m, 192, 108)):
        if i < lo:
            continue
        if i > hi:
            break
        if rois is not None:
            x, t, w, h = rois[i - lo]
            sx = 192 / m["width"]
            sy = 108 / m["height"]
            y = y[
                int(t * sy) : max(int(t * sy) + 1, round((t + h) * sy)),
                int(x * sx) : max(int(x * sx) + 1, round((x + w) * sx)),
            ]
        S.append(descriptor(y))
    for i, y in enumerate(thumb_stream(cm["_path"], cm, 192, 108)):
        if i < usable:
            G.append(descriptor(y))
    return align_indices(S, G, search_equal=mode == "content")
