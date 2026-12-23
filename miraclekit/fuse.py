"""Fusion core. One analysed take, two deliverables, no dropped frames.

Normal        the model's own frame, conformed to the master's size, clock and colour.
Pixel-Locked  the master's own samples everywhere except the connected region that really changed.

The analysis runs once on small proxies (clock, geometry, tone, drift, changed region, flicker
runs). Native pixels are then resampled at most once and rendered in parallel. A weak measurement
falls back to its neighbours in time or to identity. It never falls back to the unedited picture.
"""

from __future__ import annotations

import multiprocessing as mp
import os
from collections import deque
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import cv2 as cv
import numpy as np

from .clock import descriptor
from .common import box, clamp, ids, load, require, smooth, spans
from .fields import as_float, field, remap
from .media import frames, inspect_media, raw_pipe, read_exact, ready, unpack
from .optics import blur
from .seam import border_mask, caption_hint
from .transfer import SRGB, Color, crop, decode, encode

PROXY = 640
_MATRIX = {"bt709": "bt709", "smpte170m": "bt601", "bt470bg": "bt601", "bt2020nc": "bt2020"}


def workers(asked=0):
    return max(1, min(int(asked) or (os.cpu_count() or 2), 16))


def free_memory():
    try:
        with open("/proc/meminfo") as f:
            return next(int(x.split()[1]) * 1024 for x in f if x.startswith("MemAvailable"))
    except (OSError, StopIteration):
        return 8 << 30


def unit(m):
    """Spatial parameters are written for a 1080 short edge and scale with the master."""
    return float(np.clip(min(m["width"], m["height"]) / 1080.0, 0.45, 2.5))


def near(mask, r):
    m = (np.asarray(mask) > 0).astype("uint8")
    if r < 0.5 or not m.any():
        return m
    return (cv.distanceTransform(1 - m, cv.DIST_L2, 5) <= r).astype("uint8")


def fill(v, w, trust=0.35):
    """Pull-push. Trusted samples keep their value, holes receive a smooth membrane."""
    a, b = np.ascontiguousarray(v * w[..., None], dtype="f"), np.ascontiguousarray(w, dtype="f")
    stack = []
    while min(b.shape) > 2:
        stack.append((a, b))
        size = ((b.shape[1] + 1) // 2, (b.shape[0] + 1) // 2)
        a = cv.resize(a, size, interpolation=cv.INTER_AREA)
        b = cv.resize(b, size, interpolation=cv.INTER_AREA)
    total = float(b.sum())
    mean = a.reshape(-1, a.shape[-1]).sum(0) / max(total, 1e-6)
    t = clamp(b / trust)[..., None]
    x = t * a / np.maximum(b, 1e-6)[..., None] + (1 - t) * mean
    for a, b in reversed(stack):
        up = cv.resize(x.astype("f"), (b.shape[1], b.shape[0]), interpolation=cv.INTER_LINEAR)
        t = clamp(b / trust)[..., None]
        x = t * a / np.maximum(b, 1e-6)[..., None] + (1 - t) * up
    return x.astype("f")


def steady(v, c, sigma, reject=None):
    """Confidence-weighted temporal smoothing. Outliers vote with their neighbours instead."""
    v = np.asarray(v, float)
    n = len(v)
    flat = v.reshape(n, -1)
    c = np.asarray(c, float).copy()
    if not (c > 0).any():
        return v, False
    if reject is not None and n >= 5:
        for i in range(n):
            win = slice(max(0, i - 4), i + 5)
            ok = c[win] > 0
            if ok.sum() >= 3:
                med = np.median(flat[win][ok], axis=0)
                if np.max(np.abs(flat[i] - med)) > reject:
                    c[i] = 0
        if not (c > 0).any():
            return v, False
    t = np.arange(n)
    out = np.empty_like(flat)
    broad = (c[:, None] * flat).sum(0) / c.sum()
    for i in range(n):
        k = np.exp(-0.5 * ((t - i) / max(sigma, 1e-3)) ** 2) * c
        s = k.sum()
        far = np.exp(-0.5 * ((t - i) / (6 * max(sigma, 1.0))) ** 2) * c
        wide = (far[:, None] * flat).sum(0) / far.sum() if far.sum() > 1e-6 else broad
        a = min(1.0, s / 0.25)
        out[i] = (a * (k[:, None] * flat).sum(0) / s if s > 1e-9 else 0) + (1 - a) * wide
    return out.reshape(v.shape), True


def proxies(path, m, size, roi=None):
    c = Color.of(m)
    w, h = size
    src = roi[2:] if roi is not None else (m["width"], m["height"])
    vf = [f"crop={roi[2]}:{roi[3]}:{roi[0]}:{roi[1]}"] if roi is not None else []
    kind = "area" if src[0] >= w else "bicubic"
    vf += [
        f"scale={w}:{h}:flags={kind}+accurate_rnd+full_chroma_int:in_color_matrix={_MATRIX[c.matrix]}"
        f":in_range={'pc' if c.full else 'tv'}:out_range=pc",
        "format=rgb24",
    ]
    out = np.empty((m["count"], h, w, 3), "uint8")
    args = ["-threads", "4", "-noautorotate", "-i", Path(path).resolve(), "-map"]
    args += [f"0:{m['video']['index']}", "-an", "-vf", ",".join(vf), "-pix_fmt", "rgb24"]
    with raw_pipe(args) as pipe:
        for i in range(m["count"]):
            out[i] = np.frombuffer(read_exact(pipe, w * h * 3), "uint8").reshape(h, w, 3)
    return out


def window_proxies(path, m, size, path_boxes, lo):
    cs = Color.of(m)
    out = np.empty((len(path_boxes), size[1], size[0], 3), "uint8")
    for j, q in enumerate(frames(path, m, start=lo, stop=lo + len(path_boxes))):
        im = cs.rgb(crop(q, path_boxes[j]))
        out[j] = np.rint(clamp(cv.resize(im, size, interpolation=cv.INTER_AREA)) * 255)
    return out


def peak(x):
    """Largest channel. NumPy reduces a 3-long axis very slowly; OpenCV does not."""
    a, b, c = cv.split(np.ascontiguousarray(x))
    return cv.max(cv.max(a, b), c)


def lum(x):
    return cv.cvtColor(np.ascontiguousarray(x), cv.COLOR_RGB2GRAY)


# ---------------------------------------------------------------- clock


def clock_fit(S, G, step, packed, mode="auto"):
    """Fractional candidate position for every master frame, chosen by content, never by hope."""
    n, k = len(S), len(G)
    if n == 1:
        return np.zeros(1), dict(clock="single")
    require(k >= 2, "A one-frame candidate cannot cover a moving shot")
    real = np.arange(n) * step
    usable = float(np.clip(k * n / max(packed or n, 1), 2, k))
    span = np.linspace(0, usable - 1, n)

    def look(p):
        p = np.clip(p, 0, k - 1)
        a = np.floor(p).astype(int)
        b = np.minimum(a + 1, k - 1)
        t = (p - a)[:, None]
        d = (1 - t) * G[a] + t * G[b]
        d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-6)
        # The worst tenth has no vote: one glitched frame must not re-time a whole shot.
        miss = np.sort(1 - np.sum(S * d, axis=1))
        return float(miss[: max(1, int(np.ceil(0.9 * n)))].mean())

    if mode == "exact":
        require(abs(real[-1] - (k - 1)) < 1.01, "Expected exact candidate clock")
        return np.clip(np.rint(real), 0, k - 1), dict(clock="exact")
    if mode in ("uniform", "stretch"):
        return span, dict(clock="stretched", loss=look(span))
    fits = real[-1] <= k - 1 + 1.01
    name, best = ("real_time", real) if fits else ("stretched", span)
    score = first = look(best)
    rivals = [("stretched", span)] if fits and abs(span[-1] - real[-1]) > 0.75 else []
    rivals += [(f"real_time{d:+g}", real + d) for d in (-3, -2, -1.5, -1, -0.5, 0.5, 1, 1.5, 2, 3)]
    for label, p in rivals:
        v = look(p)
        if v < score and first - v > max(0.0016, 0.10 * first):
            name, best, score = label, p, v
    # Local re-timing around the winner, then smoothed so motion never stutters.
    r = 5
    prior, trace = {}, []
    for i in range(n):
        c0 = int(round(best[i]))
        now, back = {}, {}
        for j in range(max(0, c0 - r), min(k, c0 + r + 1)):
            cost = float(1 - np.dot(S[i], G[j])) + 0.0025 * abs(j - best[i])
            if i == 0:
                now[j] = cost
                continue
            opts = [(v + 0.004 * abs(j - q - step), q) for q, v in prior.items() if 0 <= j - q <= 3 + step]
            if opts:
                v, q = min(opts)
                now[j], back[j] = v + cost, q
        prior = now or {c0: 0.0}
        trace.append(back)
    j = min(prior, key=prior.get)
    road = [j]
    for i in range(n - 1, 0, -1):
        j = trace[i].get(j, j)
        road.append(j)
    drift = np.asarray(road[::-1], float) - best
    pad = np.pad(drift, 6, mode="edge")
    ker = np.exp(-0.5 * (np.arange(-6, 7) / 2.4) ** 2)
    local = best + np.convolve(pad, ker / ker.sum(), "valid")
    v = look(local)
    if score - v > max(0.0012, 0.12 * score):
        name, best, score = name + "+local", local, v
    p = np.maximum.accumulate(np.clip(best, 0, k - 1))
    snap = np.abs(p - np.rint(p)) < 0.12
    p = np.where(snap, np.rint(p), p)
    return p, dict(clock=name, loss_before=round(first, 5), loss=round(score, 5))


def between(a, b, t):
    """Motion-compensated in-between. The nearer frame wins where the two disagree."""
    t = float(t)
    h, w = a.shape[:2]
    f = min(1.0, 720 / max(h, w))
    size = (max(32, round(w * f)), max(32, round(h * f)))
    ga, gb = [np.rint(clamp(cv.resize(lum(x), size, interpolation=cv.INTER_AREA)) * 255).astype("uint8") for x in (a, b)]
    dis = cv.DISOpticalFlow_create(1)
    dis.setFinestScale(0)
    fwd, bwd = dis.calc(ga, gb, None), dis.calc(gb, ga, None)
    flow = cv.resize((fwd - bwd) * 0.5, (w, h), interpolation=cv.INTER_LINEAR)
    flow *= np.float32([w / size[0], h / size[1]])
    A, B = remap(a, -t * flow), remap(b, (1 - t) * flow)
    d = peak(cv.absdiff(A, B))
    risk = smooth((blur(d, 1.5) - 0.05) / 0.10)
    s = t + ((0.0 if t < 0.5 else 1.0) - t) * risk
    return A + (B - A) * s[..., None]


# ---------------------------------------------------------------- geometry and tone


def flat8(g):
    g = g.astype("f")
    mu = blur(g, 9)
    sd = np.sqrt(np.maximum(blur(g * g, 9) - mu * mu, 0))
    return np.clip((g - mu) / (sd + 7) * 42 + 128, 0, 255).astype("uint8")


def drift(a8, b8):
    """a(x) = b(x + u) plus its round-trip error."""
    dis = cv.DISOpticalFlow_create(1)
    dis.setFinestScale(1)
    u, v = dis.calc(a8, b8, None), dis.calc(b8, a8, None)
    return u, np.linalg.norm(u + remap(v, u), axis=2)


def pose(s8, g8, ctrl):
    """Affine master->candidate map from thousands of trusted vectors, with a confidence."""
    h, w = ctrl.shape
    eye = np.float64([[1, 0, 0], [0, 1, 0]])
    a = flat8(s8)
    u, err = drift(a, flat8(g8))
    mag = cv.magnitude(cv.Sobel(a, cv.CV_32F, 1, 0), cv.Sobel(a, cv.CV_32F, 0, 1))
    ok = (ctrl > 0) & (err < 0.6) & (mag > 60) & (np.abs(u).max(axis=2) < 0.05 * w)
    ok[:3], ok[-3:], ok[:, :3], ok[:, -3:] = False, False, False, False
    y, x = np.nonzero(ok[1::3, 1::3])
    y, x = y * 3 + 1, x * 3 + 1
    if len(x) < 160:
        return eye, 0.0
    X = np.stack([(x - w / 2) / w, (y - h / 2) / w, np.ones(len(x))], 1)
    d = u[y, x].astype(float)
    wt = np.ones(len(x))
    ridge = np.diag([40.0 * 0.08, 40.0 * 0.08, 1e-6])
    for _ in range(6):
        A = (X * wt[:, None]).T @ X + ridge
        k = np.linalg.solve(A, (X * wt[:, None]).T @ d)
        r = np.linalg.norm(d - X @ k, axis=1)
        s = max(0.12, 1.4826 * float(np.median(r)))
        wt = np.clip(1 - (r / (3.2 * s)) ** 2, 0, 1) ** 2
    inl = float((wt > 0.2).mean())
    M = eye.copy()
    M[:, :2] += k[:2].T / w
    M[:, 2] = k[2] - k[:2].T @ np.array([w / 2, h / 2]) / w
    return M, float(np.clip(len(x) / 900, 0, 1) * np.clip((inl - 0.25) / 0.4, 0, 1) * np.exp(-((s / 0.9) ** 2)))


def corners(M, w, h):
    p = np.float64([[0, 0, 1], [w, 0, 1], [0, h, 1], [w, h, 1], [w / 2, h / 2, 1]])
    return (p @ np.asarray(M).T) - p[:, :2]


def tone_fit(S, G, ctrl):
    """Robust per-channel gain and offset on unchanged picture. Shrinks to identity without evidence."""
    s = S[::2, ::2].reshape(-1, 3).astype("f") / 255
    g = G[::2, ::2].reshape(-1, 3).astype("f") / 255
    ok = (ctrl[::2, ::2].ravel() > 0) & (g.max(1) < 0.985) & (g.min(1) > 0.012) & (s.max(1) < 0.99)
    if ok.sum() < 300:
        return np.float64([[1, 1, 1], [0, 0, 0]]), 0.0
    s, g = s[ok], g[ok]
    k = np.float64([[1, 1, 1], np.median(s - g, axis=0)])
    for tol in (0.10, 0.06, 0.045, 0.04):
        r = np.abs(s - (g * k[0] + k[1])).max(1)
        w = np.clip(1 - (r / tol) ** 2, 0, 1) ** 2
        t = w.sum()
        if t < 200:
            return np.float64([[1, 1, 1], [0, 0, 0]]), 0.0
        mg, ms = (w[:, None] * g).sum(0) / t, (w[:, None] * s).sum(0) / t
        cov = (w[:, None] * (g - mg) * (s - ms)).sum(0) / t
        var = (w[:, None] * (g - mg) ** 2).sum(0) / t
        gain = np.clip((cov + 0.0012) / (var + 0.0012), 0.75, 1.33)
        k = np.stack([gain, np.clip(ms - gain * mg, -0.13, 0.13)])
    return k, float(np.clip(t / (0.35 * len(s)), 0, 1))


# ---------------------------------------------------------------- flicker


def abrupt(jump):
    """Keep only steps that stand clear of the ordinary change around them (moving shade is not a flip)."""
    size = np.abs(jump).max(axis=1)
    out = jump.copy()
    for i in range(len(jump)):
        near_by = np.r_[size[max(0, i - 7) : max(0, i - 1)], size[i + 2 : i + 8]]
        if len(near_by) and size[i] < 3.0 * np.percentile(near_by, 75) + 1.5:
            out[i] = 0
    return out


def flicker_runs(jump, fps, tau=5.0):
    """Pair a colour jump with its later return.

    `jump[i]` is the colour step from frame i-1 to i measured on the same surface points, zero where
    nothing coherent happened. Returns (first, stop, offsets) with offsets that undo the whole run,
    not just its two visible edges.
    """
    n = len(jump)
    limit = int(np.clip(round(1.7 * fps), 6, 60))
    # A flip may take two frames to arrive: join neighbouring steps of one direction.
    events, i = [], 1
    while i < n:
        if np.abs(jump[i]).max() < 0.5 * tau:
            i += 1
            continue
        e = i + 1
        total = jump[i].copy()
        while e < min(n, i + 3) and np.abs(jump[e]).max() >= 0.3 * tau and np.dot(jump[e], total) > 0:
            total += jump[e]
            e += 1
        if np.abs(total).max() >= tau:
            events.append((i, e, total))
        i = e
    runs, used = [], -1
    for x, (i, e, up) in enumerate(events):
        if i < used:
            continue
        for i2, e2, down in events[x + 1 :]:
            if i2 - e > limit:
                break
            if np.abs(up + down).max() < 0.45 * max(np.abs(up).max(), np.abs(down).max()) and np.dot(up, down) < 0:
                level = np.cumsum(jump[i:e2], axis=0)
                rest = level[-1]
                m = len(level)
                line = rest * (np.arange(1, m + 1) / m)[:, None]
                runs.append((i, e2 - 1, (line - level)[:-1]))
                used = e2
                break
    return runs


# ---------------------------------------------------------------- analysis


def analyse(a, m, *, target=None, protect=None, effect=None, scope=None):
    """Everything the renderer needs, measured once."""
    k = SimpleNamespace(m=m, cs=Color.of(m), source=str(a.source), candidate=str(a.candidate))
    W, H, N = m["width"], m["height"], m["count"]
    px = k.px = unit(m)
    k.cm = ready(inspect_media(a.candidate, hash_file=True), "Candidate")
    k.cc = Color.of(k.cm)
    require(
        k.cs.primaries == k.cc.primaries and k.cs.hdr == k.cc.hdr and (not k.cs.hdr or k.cs.trc == k.cc.trc),
        "SDR/HDR mismatch between master and take. Edit an SDR working master, or convert the take explicitly.",
    )
    rm = load(a.roi_meta) if getattr(a, "roi_meta", None) else {}
    if rm:
        require(rm.get("orig_dims", [W, H]) == [W, H] and rm.get("shot_frames", N) == N, "ROI metadata belongs to different footage")
    if rm.get("shot_sha256") and m.get("sha256"):
        require(m["sha256"] == rm["shot_sha256"], "Expected prep shot as source (not the full raw take or another edit)")
    k.lo, hi = map(int, rm.get("active_span", [0, N - 1]))
    n = k.n = hi - k.lo + 1
    require(0 <= k.lo <= hi < N, "Active range is invalid")
    roi = box(rm.get("roi", [0, 0, W, H]), W, H)
    k.path = [box(t, W, H) for t in rm.get("roi_path", [roi] * n)]
    k.whole_input = bool(getattr(a, "full_frame_cand", False)) and roi != (0, 0, W, H)
    if k.whole_input:
        k.path = [(0, 0, W, H)] * n
    rw, rh = k.path[0][2:]
    k.full = (rw, rh) == (W, H)
    k.size = (rw, rh)
    cw, ch = k.cm["width"], k.cm["height"]
    bend_ar = abs(cw * rh / (ch * rw) - 1)
    require(bend_ar <= 0.045, f"Candidate aspect changed ({cw}x{ch} for {rw}x{rh}); use the matching crop")
    # Long shots are analysed a little smaller so that a 45 s take still fits in memory.
    f = min(1.0, max(384, PROXY * min(1.0, (400 / n) ** 0.5)) / max(rw, rh))
    pw, ph = max(32, round(rw * f)), max(32, round(rh * f))
    k.proxy = (pw, ph)
    note = k.note = {}
    if len(set(k.path)) == 1:
        S = proxies(a.source, m, (pw, ph), None if k.full else k.path[0])[k.lo : k.lo + n]
    else:
        S = window_proxies(a.source, m, (pw, ph), k.path, k.lo)
    raw = proxies(a.candidate, k.cm, (pw, ph))
    # A transfer tag is often rewritten by a host without touching the samples. Measure, then decide.
    k.retag = False
    if k.cc.trc != k.cs.trc and not (k.cs.hdr or k.cc.hdr):
        lut = encode(decode(np.arange(256) / 255.0, k.cc.trc), k.cs.trc)
        pick = [0, n // 2, n - 1]
        gi = [min(len(raw) - 1, round(p * len(raw) / n)) for p in pick]
        same = np.median([np.median(np.abs(S[p].astype("f") - raw[g])) for p, g in zip(pick, gi)])
        conv = np.median([np.median(np.abs(S[p].astype("f") - 255 * lut[raw[g]])) for p, g in zip(pick, gi)])
        k.retag = bool(same <= conv)
        if not k.retag:
            raw = np.rint(255 * lut[raw]).astype("uint8")
        note["transfer_tag"] = "ignored_mismatched_tag" if k.retag else "converted"
    pool = ThreadPoolExecutor(workers(getattr(a, "workers", 0)))
    old_threads = cv.getNumThreads()
    cv.setNumThreads(1)
    try:
        return _analyse(a, k, S, raw, rm, target, protect, effect, scope, pool)
    finally:
        pool.shutdown()
        cv.setNumThreads(old_threads)


def _small_masks(path, m, k):
    if path is None or isinstance(path, str) and not path:
        return None
    pw, ph = k.proxy
    if isinstance(path, np.ndarray):
        return cv.resize(path.astype("f"), (pw, ph), interpolation=cv.INTER_AREA)[None]
    out = np.zeros((k.n, ph, pw), "f")
    for i, v in enumerate(field(path, m)):
        j = i - k.lo
        if 0 <= j < k.n:
            x, y, w, h = k.path[j]
            out[j] = cv.resize(np.ascontiguousarray(v[y : y + h, x : x + w]), (pw, ph), interpolation=cv.INTER_AREA)
    return out


def _analyse(a, k, S, raw, rm, target, protect, effect, scope, pool):
    m, n, (pw, ph), px, note = k.m, k.n, k.proxy, k.px, k.note
    r = pw / k.size[0]
    step = k.cm["fps"] / m["fps"]
    ds = np.stack(list(pool.map(lambda x: descriptor(lum(x)), S)))
    dg = np.stack(list(pool.map(lambda x: descriptor(lum(x)), raw)))
    packed = rm.get("out_frames") or getattr(a, "trim_pad", 0) or 0
    if rm.get("packed_fps") and packed:
        packed = packed * m["fps"] / float(rm["packed_fps"])
    k.pos, clock = clock_fit(ds, dg, step, packed or n, getattr(a, "timing", "auto"))
    note["clock"] = clock | dict(
        master_frames=n,
        candidate_frames=len(raw),
        interpolated=int(np.sum(np.abs(k.pos - np.rint(k.pos)) > 1e-6)),
        repeated=int(np.sum(np.diff(k.pos) == 0)),
    )

    def timed(j):
        p = k.pos[j]
        i = int(np.floor(p))
        t = p - i
        if t < 1e-6:
            return raw[i]
        return np.rint(255 * clamp(between(raw[i].astype("f") / 255, raw[min(i + 1, len(raw) - 1)].astype("f") / 255, t))).astype("uint8")

    G = np.stack(list(pool.map(timed, range(n))))
    T = _small_masks(target, m, k)
    P = _small_masks(protect, m, k)
    X = _small_masks(effect, m, k)
    F = _small_masks(scope, m, k)
    border = np.zeros((ph, pw), "uint8")
    border[2:-2, 2:-2] = 1

    def control(t, reach):
        return border & (1 - near(t, reach))

    def fit_all(ctrl):
        # Registration drifts slowly: measure every second frame, smooth across all of them.
        idle = (np.float64([[1, 0, 0], [0, 1, 0]]), 0.0)
        poses = list(pool.map(lambda j: pose(lum(S[j]), lum(G[j]), ctrl[j]) if j % 2 == 0 or j == n - 1 else idle, range(n)))
        shifts = np.stack([corners(M, pw, ph) for M, _ in poses]) / r
        conf = np.array([c for _, c in poses])
        sm, ok = steady(shifts, conf, 2.5, reject=0.7)
        worst = float(np.percentile(np.linalg.norm(sm, axis=2).max(1), 90)) if ok else 0.0
        geo = None
        if ok and worst >= 0.22:
            geo = np.empty((n, 2, 3))
            base = np.float64([[0, 0, 1], [pw, 0, 1], [0, ph, 1], [pw, ph, 1], [pw / 2, ph / 2, 1]])
            for j in range(n):
                geo[j] = np.linalg.lstsq(base, base[:, :2] + sm[j] * r, rcond=None)[0].T
        return geo, dict(max_shift_px=round(worst, 3), confidence=round(float(conf.mean()), 3), applied=geo is not None) | dict(confidence=round(float(conf[::2].mean()), 3))

    def placed(geo):
        if geo is None:
            return G
        flags = cv.INTER_LINEAR | cv.WARP_INVERSE_MAP
        return np.stack(list(pool.map(lambda j: cv.warpAffine(G[j], geo[j], (pw, ph), flags=flags, borderMode=cv.BORDER_REPLICATE), range(n))))

    def tones(Gw, ctrl):
        fits = list(pool.map(lambda j: tone_fit(S[j], Gw[j], ctrl[j]), range(n)))
        c = np.array([x[1] for x in fits])
        sm, ok = steady(np.stack([x[0] for x in fits]), c, 0.8, reject=0.12)
        big = ok and (np.abs(sm[:, 0] - 1).max() > 0.008 or np.abs(sm[:, 1]).max() > 0.003)
        return (sm if big else None), dict(confidence=round(float(c.mean()), 3), applied=bool(big))

    def graded(Gw, tone):
        if tone is None:
            return Gw
        return np.stack([np.rint(255 * clamp(Gw[j].astype("f") / 255 * tone[j, 0] + tone[j, 1])).astype("uint8") for j in range(n)])

    k.measured_target = T is None
    if T is None:
        # No matte supplied: the edit itself is the strongest coherent change.
        everywhere = np.repeat(border[None], n, 0)
        geo, _ = fit_all(everywhere)
        g0 = placed(geo)
        tone, _ = tones(g0, everywhere)
        T = _find_target(S, graded(g0, tone), pool)
        note["target"] = "measured_from_change"
    seen = np.array([(t > 0.5).sum() for t in T])
    require(seen.max() > 6, "The target matte is empty: check its prompt, crop and output=matte")
    known = [np.maximum(T[j], X[j] if X is not None else 0) > 0.08 for j in range(n)]
    reach = 0.05 * max(pw, ph)
    ctrl = [control(t, reach) for t in known]
    if np.mean([c.mean() for c in ctrl]) < 0.10:
        ctrl = [control(t, 0.012 * max(pw, ph)) for t in known]
    space = float(np.mean([c.mean() for c in ctrl]))
    note["control_area"] = round(space, 3)
    k.geo, note["geometry"] = fit_all(ctrl) if space > 0.02 else (None, dict(applied=False, confidence=0))
    Gw = placed(k.geo)
    k.tone, note["tone"] = tones(Gw, ctrl) if space > 0.02 and not getattr(a, "no_grade", False) else (None, dict(applied=False))
    Gc = graded(Gw, k.tone)

    # Regional exposure drift, extended smoothly underneath the edit.
    k.haze = None
    if space > 0.05 and not getattr(a, "no_grade", False):
        gh, gw = max(6, ph // 16), max(6, pw // 16)

        def haze(j):
            d = (S[j].astype("f") - Gc[j]) / 255
            w = ctrl[j] * np.exp(-((peak(np.abs(d)) / 0.028) ** 2))
            b = cv.resize(w.astype("f"), (gw, gh), interpolation=cv.INTER_AREA)
            v = cv.resize((d * w[..., None]).astype("f"), (gw, gh), interpolation=cv.INTER_AREA)
            return blur(fill(v / np.maximum(b, 1e-4)[..., None], b), 0.9)

        z = np.stack(list(pool.map(haze, range(n))))
        z = np.clip(cv.GaussianBlur(z.reshape(n, -1), (1, 9), 0, sigmaY=1.6).reshape(z.shape) if n > 2 else z, -0.045, 0.045)
        worst = float(np.percentile(np.abs(z), 95) * 255)
        note["regional_drift"] = round(worst, 3)
        if worst > 0.6:
            k.haze = z.astype("f")
            Gc = np.stack(list(pool.map(lambda j: np.rint(255 * clamp(Gc[j].astype("f") / 255 + cv.resize(k.haze[j], (pw, ph), interpolation=cv.INTER_LINEAR))).astype("uint8"), range(n))))

    # Local alignment of lines that cross the seam (table edges, door frames, shadows).
    k.bend = None
    if not getattr(a, "no_bend", False):
        gh, gw = max(8, ph // 4), max(8, pw // 4)

        def bend(j):
            sa, ga = flat8(lum(S[j])), flat8(lum(Gc[j]))
            u, err = drift(sa, ga)
            mag = cv.magnitude(cv.Sobel(sa, cv.CV_32F, 1, 0), cv.Sobel(sa, cv.CV_32F, 0, 1))
            before = blur(cv.absdiff(sa, ga).astype("f"), 1.2)
            after = blur(cv.absdiff(sa, np.rint(remap(ga.astype("f"), u)).astype("uint8")).astype("f"), 1.2)
            w = (near(known[j], 1.5) == 0) & (border > 0) & (err < 0.45) & (np.abs(u).max(axis=2) < 3.2)
            w = (w * np.clip(mag / 160, 0, 1) * np.clip((before - after) / 6 + 0.25, 0, 1)).astype("f")
            b = blur(cv.resize(w, (gw, gh), interpolation=cv.INTER_AREA), 2.0)
            v = blur(cv.resize(u * w[..., None], (gw, gh), interpolation=cv.INTER_AREA), 2.0)
            return v / np.maximum(b, 1e-4)[..., None] * clamp(b / 0.06)[..., None]

        def gain(j):
            ring = (near(known[j], 0.05 * pw) - near(known[j], 1.5)) > 0
            if ring.sum() < 60:
                return None
            u = cv.resize(bend(j).astype("f"), (pw, ph), interpolation=cv.INTER_LINEAR)
            x, y = S[j].astype("f"), Gc[j].astype("f")
            return float(peak(cv.absdiff(x, y))[ring].mean()), float(peak(cv.absdiff(x, remap(y, u)))[ring].mean())

        # Pay for the full pass only when a sample proves that lines really meet better.
        pair = [v for v in pool.map(gain, range(0, n, max(1, n // 10))) if v]
        if pair:
            p0, p1 = np.mean(pair, axis=0)
            note["seam_lines"] = dict(before=round(float(p0), 3), after=round(float(p1), 3))
            if p1 < 0.94 * p0 and p0 > 0.6:
                b = np.stack(list(pool.map(bend, range(n))))
                if n > 2:
                    b = cv.GaussianBlur(b.reshape(n, -1), (1, 7), 0, sigmaY=1.3).reshape(b.shape)
                k.bend = b.astype("f")
                Gc = np.stack(list(pool.map(lambda j: cv.remap(Gc[j], *_grid(k.bend[j], pw, ph), cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE), range(n))))

    k.veto = None
    k.fence, k.core = _regions(a, k, S, Gc, T, X, F, P, r, pool)
    forced = spans(ids(getattr(a, "mend", None), k.m["count"]))
    auto = not getattr(a, "no_auto_heal", False)
    k.mend = _mends(k, S, Gc, T, P, pool, auto, forced) if auto or forced else {}
    k.T = np.rint(T * 255).astype("uint8")
    _texture(a, k)
    k.report = note
    return k


def _grid(u, w, h):
    u = cv.resize(u, (w, h), interpolation=cv.INTER_LINEAR)
    return (np.arange(w, dtype="f")[None, :] + u[..., 0]), (np.arange(h, dtype="f")[:, None] + u[..., 1])


def energy(s, g):
    """Changed evidence. Detail displaced by about one proxy pixel does not count as a new object."""
    a, b = s.astype("f"), g.astype("f")
    e = blur(peak(cv.absdiff(a, b)), 1.0)
    box3 = np.ones((3, 3), "uint8")
    u = np.maximum(a - cv.dilate(b, box3), cv.erode(b, box3) - a)
    v = np.maximum(b - cv.dilate(a, box3), cv.erode(a, box3) - b)
    return e, blur(np.maximum(peak(cv.max(u, v)), 0), 1.0)


def _find_target(S, G, pool):
    n, h, w = S.shape[:3]
    E = list(pool.map(lambda j: energy(S[j], G[j]), range(n)))
    base = float(np.median([np.percentile(e, 60) for e, _ in E]))
    hi = max(14.0, 4 * base)
    out = np.zeros((n, h, w), "f")
    mass = []
    parts = []
    for e, u in E:
        q = cv.morphologyEx(((e > hi) & (u > 0.35 * hi)).astype("uint8"), cv.MORPH_OPEN, np.ones((3, 3), "uint8"))
        q = cv.morphologyEx(q, cv.MORPH_CLOSE, np.ones((7, 7), "uint8"))
        c, lab, st, _ = cv.connectedComponentsWithStats(q, connectivity=8)
        v = np.bincount(lab.ravel(), weights=e.ravel(), minlength=c)
        parts.append((lab, v))
        mass.append(v[1:].max() if c > 1 else 0)
    top = np.percentile(mass, 90)
    require(top > 0, "The candidate shows no coherent change. Check that it is the edited take.")
    for j, (lab, v) in enumerate(parts):
        keep = [i for i in range(1, len(v)) if v[i] > 0.12 * top]
        if keep:
            out[j] = np.isin(lab, keep)
    return out


def _regions(a, k, S, G, T, X, F, P, r, pool):
    """Permission grows only through change that is connected to the target, and says so."""
    n, (pw, ph), px, note = k.n, k.proxy, k.px, k.note
    margin = float(getattr(a, "margin_px", 0) or 28 * px) * r
    feather = 15 * px * r
    limit = float(getattr(a, "max_grow", 0) or 0.11 * max(k.m["width"], k.m["height"])) * r
    E = list(pool.map(lambda j: energy(S[j], G[j]), range(n)))
    e = np.stack([x[0] for x in E])
    u = np.stack([x[1] for x in E])
    if n > 2:
        # Averaging evidence over neighbours stops borderline patches from blinking on and off.
        ker = np.float32([1, 2, 3, 2, 1]) / 9
        es = cv.sepFilter2D(e.reshape(n, -1), -1, np.float32([1]), ker, borderType=cv.BORDER_REPLICATE).reshape(e.shape)
        e = np.maximum(es, 0.8 * e)
    base = [(np.maximum(T[j], X[j] if X is not None else 0) > 0.3).astype("uint8") for j in range(n)]
    area = np.array([b.sum() for b in base], float)
    # A tracker that loses the object for a few frames must not bring the old object back.
    usual = np.array([np.median(area[max(0, j - 12) : j + 13]) for j in range(n)])
    lost = (area < 0.35 * usual) & (usual > 12)
    quiet = []
    for j in range(n):
        far = near(base[j], limit) == 0
        far[:2], far[-2:], far[:, :2], far[:, -2:] = False, False, False, False
        v = e[j][far]
        quiet.append(np.percentile(v, 88) if v.size > 400 else np.percentile(e[j], 45))
    floor = float(np.median(quiet))
    t_lo, t_hi = float(np.clip(1.7 * floor, 4.5, 13)), float(np.clip(2.8 * floor, 10, 26))
    if getattr(a, "change_threshold", None):
        t_hi = float(a.change_threshold)
        t_lo = min(t_lo, 0.55 * t_hi)
    note["noise_floor"] = round(floor, 2)
    note["thresholds"] = [round(t_lo, 2), round(t_hi, 2)]
    k.t_hi = t_hi
    box3 = np.ones((3, 3), "uint8")
    if P is not None:
        # One pixel cannot be the visible target and something in front of it. The target matte wins
        # where the take really replaced the picture; a face or paw matched by mistake is dropped.
        k.veto = np.zeros((n, ph, pw), "uint8")
        for j in range(n):
            p = (P[j] > 0.5).astype("uint8")
            if not p.any():
                continue
            span_ = 12 if lost[j] else 3
            past, ahead = T[max(0, j - span_) : j], T[j + 1 : j + 1 + span_]
            sides = [x.max(axis=0) for x in (past, ahead) if len(x)]
            owner = np.maximum(T[j], np.minimum.reduce(sides)) if sides else T[j]
            clash = ((p > 0) & (owner > 0.5) & (e[j] > 0.8 * t_hi)).astype("uint8")
            if clash.sum() < 6:
                continue
            c, lab, st, _ = cv.connectedComponentsWithStats(p, connectivity=8)
            part = np.bincount(lab[clash > 0], minlength=c)
            whole = [i for i in range(1, c) if part[i] > 0.45 * st[i, 4]]
            z = cv.morphologyEx(clash, cv.MORPH_OPEN, box3)
            if whole:
                z |= np.isin(lab, whole).astype("uint8")
            k.veto[j] = near(z, 2.5)
        hits = np.flatnonzero(k.veto.any(axis=(1, 2)))
        if len(hits):
            note["protect_overruled"] = spans((hits + k.lo).tolist())
        else:
            k.veto = None

    def solve(j):
        b = base[j]
        if F is not None:
            allowed = (F[j] > 0.5).astype("uint8")
            home = near(b, margin) & allowed
        else:
            allowed = near(b, limit)
            # A mirror or wet floor shows the edit detached from the object.
            home = allowed if getattr(a, "mirror_reach", False) else near(b, margin)
        if not b.any() or not allowed.any():
            z = np.zeros((ph, pw), "uint8")
            return z, z, 0.0
        weak = ((e[j] > t_lo) & (allowed > 0)).astype("uint8")
        weak = cv.morphologyEx(weak, cv.MORPH_OPEN, box3) | (weak & b)
        strong = (e[j] > t_hi) & ((u[j] > 0.30 * t_hi) | (e[j] > 2.4 * t_hi))
        c, lab = cv.connectedComponents(weak, connectivity=8)
        hits = np.bincount(lab[strong & (home > 0)], minlength=c) > 0
        hits |= np.bincount(lab[(b > 0) & (e[j] > t_lo)], minlength=c) > 3
        hits[0] = False
        live = hits[lab]
        # Weak evidence belongs to the edit only beside strong evidence. Without this bound a mild
        # tone difference would carry the edit across a neighbouring surface.
        live &= near((live & strong) | ((b > 0) & (e[j] > t_lo)), 13 * px * r) > 0
        live = cv.morphologyEx(live.astype("uint8"), cv.MORPH_CLOSE, _disc(3))
        # Small enclosed holes inside a changed object belong to it.
        c, lab, st, _ = cv.connectedComponentsWithStats(1 - live, connectivity=4)
        for i in range(1, c):
            x, y, w, h, s = st[i]
            if s < 0.004 * pw * ph and x > 0 and y > 0 and x + w < pw and y + h < ph and s < 0.08 * max(1, live.sum()):
                live[lab == i] = 1
        live &= allowed
        edge = 0.0
        if live.any():
            rim = (cv.distanceTransform(allowed, cv.DIST_L2, 5) <= 2) & (allowed > 0)
            rim[:2], rim[-2:], rim[:, :2], rim[:, -2:] = False, False, False, False
            edge = float((live[rim] > 0).mean()) if rim.any() else 0.0
        gate = allowed if F is not None else near(np.maximum(b, live), margin + feather)
        return gate, live, edge

    got = list(pool.map(solve, range(n)))
    if F is None or not getattr(a, "strict_mask", False):
        # A tracker that drops the object, or half of it, for a few frames must not bring the old
        # object back. Neighbouring frames vouch for a region only where this frame really changed.
        # Where both pictures agree the object is hidden, not lost, and nothing is added.
        size = np.array([g[1].sum() for g in got], float)
        bridged = []
        for j in range(n):
            gone = lost[j] or (usual[j] > 12 and not got[j][1].any())
            reach_t = 12 if gone else 3
            old = np.zeros((ph, pw), "uint8")
            for side in (-1, 1):
                hits_ = 0
                for d in range(1, reach_t + 1):
                    i = j + side * d
                    if 0 <= i < n and got[i][1].any() and not (gone and lost[i]):
                        old |= got[i][1]
                        hits_ += 1
                        if hits_ == (1 if gone else 3):
                            break
            if not old.any():
                continue
            firm = ((e[j] > 1.15 * t_hi) & (near(old, 3) > 0) & (got[j][1] == 0)).astype("uint8")
            firm = cv.morphologyEx(firm, cv.MORPH_OPEN, box3)
            if firm.sum() > max(20, 0.03 * max(size[j], 1)):
                base[j] = np.maximum(base[j], firm)
                bridged.append(j)
        for j, g in zip(bridged, pool.map(solve, bridged)):
            got[j] = g
        if bridged:
            note["bridged_mask_frames"] = spans([k.lo + j for j in bridged])
    fence = np.stack([g[0] for g in got])
    core = np.stack([g[1] for g in got])
    if F is None and n > 2:
        wide = fence.copy()
        for d in (1, 2):
            wide[d:] |= fence[:-d]
            wide[:-d] |= fence[d:]
        fence = wide
    if not k.full:
        for j, (x, y, w, h) in enumerate(k.path):
            if x > 0:
                fence[j][:, :1] = 0
            if y > 0:
                fence[j][:1] = 0
            if x + w < k.m["width"]:
                fence[j][:, -1:] = 0
            if y + h < k.m["height"]:
                fence[j][-1:] = 0
    touching = [k.lo + j for j, g in enumerate(got) if g[2] > 0.12]
    note["edit_area"] = round(float(fence.mean()), 4)
    note["peak_edit_area"] = round(float(fence.mean(axis=(1, 2)).max()), 4)
    note["reaches_limit"] = spans(touching)
    note["wide_drift"] = bool(floor > 9)
    k.floor = floor
    return fence, core


def _disc(r):
    r = max(1, int(round(r)))
    return cv.getStructuringElement(cv.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def _mends(k, S, G, T, P, pool, auto=True, forced=(), gy=5, gx=6):
    """Colour repair for a whole flicker run, patch by patch in object space.

    Steps are measured along the master's own motion, on points that stay put in the master, and
    count only when most of a patch moves the same way. A crossing hand or a moving glint does not.
    """
    n, (pw, ph) = k.n, k.proxy
    f = min(1.0, 400 / max(pw, ph))
    w, h = max(32, round(pw * f)), max(32, round(ph * f))
    small = lambda x: cv.resize(x, (w, h), interpolation=cv.INTER_AREA)
    s = [small(x) for x in S]
    g = [small(x).astype("f") for x in G]
    y = [lum(x) for x in s]
    body = []
    for j in range(n):
        q = small(np.maximum(T[j], k.core[j].astype("f")).astype("f"))
        if P is not None:
            q = q * (near(small(P[j]) > 0.02, 3) == 0)
        body.append(q)
    boxes = np.zeros((n, 4))
    for j in range(n):
        q = (body[j] > 0.6).astype("uint8")
        if q.sum() >= 24:
            boxes[j] = cv.boundingRect(q)

    def step(j):
        out = np.zeros((gy * gx + 1, 3))
        plain = out.copy()
        if boxes[j, 2] <= 0 or boxes[j - 1, 2] <= 0:
            return out, plain
        u, err = drift(y[j], y[j - 1])
        old = remap(g[j - 1], u)
        ds = peak(cv.absdiff(s[j].astype("f"), remap(s[j - 1].astype("f"), u)))
        # Stay clear of anything that moves in the master itself: a passing hand is not a glitch.
        busy = near(ds > 9, 4)
        ok = (err < 0.5) & (busy == 0) & (body[j] > 0.7) & (remap(body[j - 1], u, black=True) > 0.7)
        yy, xx = np.nonzero(ok)
        if len(yy) < 40:
            return out, plain
        # Shade that also falls on the master's object is light, not flicker: compare as a ratio,
        # because the same shadow moves a bright replacement far more than a dark original.
        a1, a0 = y[j][yy, xx].astype("f"), remap(y[j - 1].astype("f"), u)[yy, xx]
        # On a black original a shadow leaves no trace, so ask for wider agreement instead.
        black = np.median(a0) < 14
        shade = 1.0 if black else float(np.clip(np.median((a1 + 6) / (a0 + 6)), 0.7, 1.4))
        d = g[j][yy, xx] - old[yy, xx] * shade
        bx, by, bw, bh = boxes[j]
        cell = np.clip((yy - by) * gy // bh, 0, gy - 1).astype(int) * gx + np.clip((xx - bx) * gx // bw, 0, gx - 1).astype(int)
        total = (body[j] > 0.7).sum()
        fy, fx = np.nonzero(body[j] > 0.7)
        full = np.clip((fy - by) * gy // bh, 0, gy - 1).astype(int) * gx + np.clip((fx - bx) * gx // bw, 0, gx - 1).astype(int)

        def coherent(v, share):
            med = np.median(v, axis=0)
            e = float(np.dot(med, med))
            return med if e > 4 and share > (0.55 if black else 0.3) and np.mean(v @ med > 0.5 * e) > 0.75 else np.zeros(3)

        out[-1] = coherent(d, len(yy) / max(total, 1))
        plain[:] = np.median(d, axis=0)
        for c in np.unique(cell):
            v = d[cell == c]
            if len(v) >= 24:
                out[c] = coherent(v, len(v) / max(1, np.count_nonzero(full == c)))
                plain[c] = np.median(v, axis=0)
        return out, plain

    J = np.zeros((n, gy * gx + 1, 3))
    seen = J.copy()
    for j, v in zip(range(1, n), pool.map(step, range(1, n))):
        J[j], seen[j] = v
    seen = np.where(np.abs(seen).max(axis=2, keepdims=True) < 2.5, 0, seen)
    entry = np.abs(J[:, -1]).max(axis=1) > 0
    if not auto:
        J[:] = 0
    off = np.zeros((n, gy * gx, 3))
    found = []
    for i, e, fix in flicker_runs(abrupt(J[:, -1]), k.m["fps"], 5.0):
        off[i:e] += fix[:, None]
        found.append((i, e))
    for c in range(gy * gx):
        for i, e, fix in flicker_runs(abrupt(J[:, c]), k.m["fps"], 8.0):
            if np.abs(off[i:e, c]).max() < 1:
                off[i:e, c] += fix
                found.append((i, e))
    for lo, hi in forced:
        # A range named by a person needs no proof: undo what was measured between its clean neighbours.
        i, e = max(0, lo - k.lo), min(n, hi - k.lo)
        if e <= i or (i == 0 and e == n):
            continue
        # When the whole object jumped together, one reading for all of it beats many small ones.
        steps = np.repeat(seen[:, -1:], seen.shape[1], axis=1) if entry[i if i else e] else seen
        if i > 0:
            level = np.cumsum(steps[i : min(e + 1, n)], axis=0)
            rest = level[-1] if e < n else 0
            fix = rest * (np.arange(1, e - i + 1) / (e - i + 1))[:, None, None] - level[: e - i]
        else:
            fix = np.cumsum(steps[1 : e + 1][::-1], axis=0)[::-1]
        off[i:e] = fix[:, :-1]
        found.append((i, e))
    out = {}
    for j in np.flatnonzero(np.abs(off).max(axis=(1, 2)) > 1.0):
        bx, by, bw, bh = boxes[j]
        if bw > 0:
            o = np.clip(off[j].reshape(gy, gx, 3), -230, 230).astype("f") / 255
            out[int(j)] = (o, (bx / w, by / h, bw / w, bh / h))
    k.note["flicker_runs"] = [[k.lo + i, k.lo + e] for i, e in sorted(set(found))]
    one_way = [i for i in range(1, n) if np.abs(abrupt(J[:, -1])[i]).max() > 12 and not any(a - 1 <= i <= b + 1 for a, b in found)]
    if one_way:
        k.note["colour_jumps"] = spans([k.lo + i for i in one_way])
    k.note["mended_frames"] = len(out)
    return out


# ---------------------------------------------------------------- native rendering


def span_frames(path, m, start, stop):
    """Exact presentation frames [start, stop) with a keyframe seek instead of a full decode."""
    c = Color.of(m)
    size = m["width"] * m["height"] * 3 // 2 * (2 if c.depth == 10 else 1)
    seek = ["-ss", f"{(start - 0.5) / m['fps']:.6f}"] if start else []
    args = ["-threads", "2", "-noautorotate", *seek, "-i", str(Path(path).resolve()), "-map", f"0:{m['video']['index']}", "-an"]
    with raw_pipe([*args, "-frames:v", stop - start, "-pix_fmt", m["pixel_format"]]) as pipe:
        for _ in range(start, stop):
            yield unpack(read_exact(pipe, size), m, c)


class Take:
    """Random-access view of the candidate, already in master time and colour."""

    def __init__(self, k, lo, hi):
        a = int(np.floor(k.pos[lo]))
        b = min(k.cm["count"], int(np.ceil(k.pos[hi - 1])) + 1)
        self.k, self.i = k, a - 1
        self.it = span_frames(k.candidate, k.cm, a, b)
        self.held = {}

    def _get(self, i):
        while self.i < i:
            self.i += 1
            self.held[self.i] = (next(self.it), None)
            self.held.pop(self.i - 3, None)
        planes, rgb = self.held[i]
        if rgb is None:
            rgb = self.k.cc.rgb(planes)
            if self.k.cc.trc != self.k.cs.trc and not self.k.retag:
                rgb = encode(decode(rgb, self.k.cc.trc), self.k.cs.trc)
            self.held[i] = (planes, rgb)
        return self.held[i]

    def __call__(self, j):
        p = self.k.pos[j]
        i = int(np.floor(p))
        t = p - i
        if t < 1e-6:
            return self._get(i)
        a = self._get(i)[1]
        return None, clamp(between(a, self._get(min(i + 1, self.k.cm["count"] - 1))[1], t))

    def close(self):
        self.it.close()


def lift(x, view, size, mode=cv.INTER_LINEAR):
    """Read a small field at native positions of one view, pixel centres aligned."""
    bx, by, bw, bh = view
    h, w = x.shape[:2]
    sx, sy = w / size[0], h / size[1]
    M = np.float64([[sx, 0, (bx + 0.5) * sx - 0.5], [0, sy, (by + 0.5) * sy - 0.5]])
    return cv.warpAffine(x, M, (bw, bh), flags=mode | cv.WARP_INVERSE_MAP, borderMode=cv.BORDER_REPLICATE)


def sample(k, j, rgb, view):
    """Candidate pixels for one native view: scale, global fit and seam fit in a single resampling."""
    rw, rh = k.size
    ch, cw = rgb.shape[:2]
    if cw > 1.3 * rw:
        rgb = cv.resize(rgb, (rw, rh), interpolation=cv.INTER_AREA)
        ch, cw = rh, rw
    bx, by, bw, bh = view
    r = k.proxy[0] / rw
    A = np.vstack([k.geo[j], [0, 0, 1]]) if k.geo is not None else np.eye(3)
    # proxy pixel centres -> native pixel centres
    D = np.float64([[r, 0, 0.5 * r - 0.5], [0, r, 0.5 * r - 0.5], [0, 0, 1]])
    A = np.linalg.inv(D) @ A @ D
    C = np.float64([[cw / rw, 0, 0.5 * cw / rw - 0.5], [0, ch / rh, 0.5 * ch / rh - 0.5], [0, 0, 1]])
    M = C @ A @ np.float64([[1, 0, bx], [0, 1, by], [0, 0, 1]])
    if k.bend is None:
        if np.allclose(M, np.float64([[1, 0, bx], [0, 1, by], [0, 0, 1]]), atol=1e-4):
            return rgb[by : by + bh, bx : bx + bw].copy()
        return cv.warpAffine(rgb, M[:2], (bw, bh), flags=cv.INTER_CUBIC | cv.WARP_INVERSE_MAP, borderMode=cv.BORDER_REPLICATE)
    u = lift(k.bend[j], view, k.size) / r
    X = np.arange(bw, dtype="f")[None, :] + u[..., 0]
    Y = np.arange(bh, dtype="f")[:, None] + u[..., 1]
    mx = (M[0, 0] * X + M[0, 1] * Y + M[0, 2]).astype("f")
    my = (M[1, 0] * X + M[1, 1] * Y + M[1, 2]).astype("f")
    return cv.remap(rgb, mx, my, cv.INTER_CUBIC, borderMode=cv.BORDER_REPLICATE)


def mended(k, j, g, view):
    if j not in k.mend:
        return g
    o, (x, y, w, h) = k.mend[j]
    gy, gx = o.shape[:2]
    bx, by, bw, bh = view
    sx, sy = gx / (w * k.size[0]), gy / (h * k.size[1])
    M = np.float64([[sx, 0, (bx + 0.5 - x * k.size[0]) * sx - 0.5], [0, sy, (by + 0.5 - y * k.size[1]) * sy - 0.5]])
    f = cv.warpAffine(o, M, (bw, bh), flags=cv.INTER_LINEAR | cv.WARP_INVERSE_MAP, borderMode=cv.BORDER_REPLICATE)
    body = np.maximum(k.T[j].astype("f") / 255, k.core[j].astype("f"))
    soft = clamp(lift(blur(body, 0.8), view, k.size) * 1.6 - 0.3)
    return g + f * soft[..., None]


def corrected(k, j, g, view, regional=True):
    if k.tone is not None:
        g = g * k.tone[j, 0].astype("f") + k.tone[j, 1].astype("f")
    if regional and k.haze is not None:
        g = g + lift(k.haze[j], view, k.size)
    return mended(k, j, g, view)


def crisp(k, g):
    if not k.sharp:
        return g
    a, b = k.sharp
    lo = blur(g, 0.9 * max(1.0, k.px))
    if b > 1.02:
        lo2 = blur(lo, 1.7 * max(1.0, k.px))
        return lo2 + (lo - lo2) * b + (g - lo) * a
    return lo + (g - lo) * a


def _texture(a, k):
    """Calibrate softness and grain on unchanged picture seen in both clips."""
    k.sharp, k.grain = None, 0.0
    k.report = k.note
    if getattr(a, "no_texture", False):
        return
    picks = sorted(set(np.linspace(0, k.n - 1, min(5, k.n), dtype=int).tolist()))
    num, den, ns, ng = [], [], [], []
    s1, s2 = 0.9 * max(1.0, k.px), 1.7 * max(1.0, k.px)
    for j in picks:
        take = Take(k, j, j + 1)
        g = take(j)[1]
        take.close()
        q = next(span_frames(k.source, k.m, k.lo + j, k.lo + j + 1))
        view = (0, 0, *k.size)
        s = k.cs.rgb(crop(q, k.path[j]))
        g = corrected(k, j, sample(k, j, g, view), view)
        ys, yg = lum(s.astype("f")), lum(np.ascontiguousarray(g, "f"))
        far = lift((near(k.fence[j], 6) == 0).astype("f"), view, k.size) > 0.99
        same = far & (blur(np.abs(ys - yg), 2.0) < 0.03)
        if same.sum() < 4000:
            continue
        bands = []
        for y in (ys, yg):
            lo = blur(y, s1)
            bands.append((y - lo, lo - blur(lo, s2)))
        num.append([float((bands[0][i] * bands[1][i])[same].sum()) for i in (0, 1)])
        den.append([float((bands[1][i] ** 2)[same].sum()) for i in (0, 1)])
        gy, gx = np.gradient(blur(ys, 2.0))
        calm = same & (np.hypot(gx, gy) < 0.0035)
        if calm.sum() > 2500:
            ns.append(1.4826 * float(np.median(np.abs(bands[0][0][calm]))) / 0.87)
            ng.append(1.4826 * float(np.median(np.abs(bands[1][0][calm]))) / 0.87)
    if num:
        g = np.sum(num, 0) / np.maximum(np.sum(den, 0), 1e-9)
        gains = [float(np.clip(v, 1.0, c)) for v, c in zip(g, (1.7, 1.45))]
        if max(gains) > 1.07:
            k.sharp = gains
        k.note["detail_gain"] = [round(v, 3) for v in gains]
    if ns:
        a0, b0 = float(np.median(ns)), float(np.median(ng))
        k.note["grain"] = [round(a0 * 255, 2), round(b0 * 255, 2)]
        if a0 > b0 + 0.45 / 255 and a0 > 0.8 / 255:
            k.grain = min(float(np.sqrt(a0 * a0 - b0 * b0)), 5 / 255)


def soften(s, p, r):
    """Fractional foreground coverage from the picture's own local colour line, in linear light.

    A tracker's matte is hard, a matting model's matte follows its own mixing convention. The pixels
    know the truth: S = pF + (1-p)B with F and B read just inside and just outside the edge. Where
    the two colours are too alike to tell, the supplied matte stands.
    """
    soft = (p > 0.02) & (p < 0.98)
    solid_now = (p > 0.5).astype("uint8")
    outline = cv.morphologyEx(solid_now, cv.MORPH_GRADIENT, np.ones((3, 3), "uint8"))
    if soft.sum() < 0.5 * max(1, int(outline.sum())):
        solid, empty = cv.erode(solid_now, _disc(r)), cv.erode(1 - solid_now, _disc(r))
        prior = blur(solid_now.astype("f"), 0.45 * r)
    else:
        one = np.ones((3, 3), "uint8")
        solid = cv.erode((p >= 0.985).astype("uint8"), one)
        empty = cv.erode((p <= 0.015).astype("uint8"), one)
        prior = p
    band = (solid | empty) == 0
    if not band.any() or not solid.any() or not empty.any():
        return p.astype("f")
    F, B = fill(s, solid.astype("f"), 0.2), fill(s, empty.astype("f"), 0.2)
    d = F - B
    one3 = np.ones((1, 3), "f")
    e = cv.transform(d * d, one3)
    line = clamp(cv.transform((s - B) * d, one3) / (e + 1e-5))
    sure = e / (e + 0.004)
    out = np.where(band, blur((sure * line + (1 - sure) * prior).astype("f"), 0.6), solid)
    return clamp(out).astype("f")


def locked_frame(k, j, sq, rgb, guard, row, text=None):
    """Master samples outside the measured edit; the take inside; one smooth seam between them."""
    got = compose(k, j, lambda at: k.cs.rgb(crop(sq, at)).astype("f"), rgb, guard, row, text)
    if got is None:
        return sq
    at, s, z, act, _ = got
    out = tuple(t.copy() for t in sq)
    for dst, src in zip(crop(out, at), k.cs.planes(z, crop(sq, at), s, act, strict=True)):
        dst[:] = src
    return out


def compose(k, j, read, rgb, guard, row, text=None):
    """(region, master, result, changed, alpha) in encoded RGB, or None when nothing changed here."""
    f = k.fence[j]
    if not f.any() or not k.core[j].any():
        row["state"] = "no_visible_change"
        return None
    rw, rh = k.size
    r = k.proxy[0] / rw
    x, y, w, h = cv.boundingRect(f)
    x0, y0 = max(0, int(x / r) - 8) // 2 * 2, max(0, int(y / r) - 8) // 2 * 2
    x1, y1 = min(rw, int((x + w) / r) + 10), min(rh, int((y + h) / r) + 10)
    x1, y1 = x0 + (x1 - x0 + 1) // 2 * 2, y0 + (y1 - y0 + 1) // 2 * 2
    x1, y1 = min(x1, rw), min(y1, rh)
    view = (x0, y0, x1 - x0, y1 - y0)
    ox, oy = k.path[j][:2]
    at = (ox + x0, oy + y0, x1 - x0, y1 - y0)
    s = read(at)
    g = clamp(crisp(k, corrected(k, j, sample(k, j, rgb, view), view))).astype("f")
    fence = (lift(blur(f.astype("f"), 0.7), view, k.size) > 0.5).astype("uint8")
    core = (lift(blur(k.core[j].astype("f"), 0.7), view, k.size) > 0.5).astype("uint8") & fence
    if not core.any():
        row["state"] = "no_visible_change"
        return None
    feather = 15.0 * k.px
    dout = cv.distanceTransform(fence, cv.DIST_L2, 5)
    dcore = cv.distanceTransform(1 - core, cv.DIST_L2, 5)
    alpha = 1 - smooth(dcore / np.maximum(np.minimum(feather, dcore + dout), 1.0))
    alpha = np.minimum(alpha, smooth(dout / (9.0 * k.px))).astype("f")
    alpha[fence == 0] = 0
    g = _membrane(k, s, g, alpha)
    z = s + (g - s) * alpha[..., None]
    seam = (alpha > 0.05) & (alpha < 0.95)
    p = None
    if guard is not None:
        p = guard[at[1] : at[1] + at[3], at[0] : at[0] + at[2]]
        if k.veto is not None and k.veto[j].any():
            p = p * (1 - clamp(lift(blur(k.veto[j].astype("f"), 0.8), view, k.size) * 1.5))
    if text is not None:
        # Burned-in letters the take damaged come back from the master; intact ones are left alone.
        ink = (text[at[1] : at[1] + at[3], at[0] : at[0] + at[2]] > 0.5) & (peak(s) > 0.9) & (lum(s) > 0.64)
        gone = ink & (peak(cv.absdiff(s, g)) > 0.23) & (lum(g) < lum(s) - 0.17)
        if ink.sum() > 20 and gone.sum() > 0.18 * ink.sum():
            p = ink.astype("f") if p is None else np.maximum(p, ink)
            row["text"] = True
    if p is not None:
        if (p > 0.002).any() and ((p > 0.002) & (alpha > 0)).any():
            z, alpha = _behind(k, s, g, alpha, p)
            seam &= cv.dilate((p > 0.02).astype("uint8"), _disc(4 * k.px)) == 0
    if k.grain:
        rng = np.random.default_rng(7919 * (k.lo + j) + 17)
        noise = blur(rng.standard_normal(alpha.shape, dtype="f"), 0.62)
        noise *= k.grain / max(float(noise.std()), 1e-6)
        y = lum(np.ascontiguousarray(z))
        z = z + (noise * alpha * np.clip(1.25 - y, 0.35, 1))[..., None]
    alpha[alpha <= 0.004] = 0
    act = alpha > 0
    if not act.any():
        row["state"] = "no_visible_change"
        return None
    z = np.where(act[..., None], clamp(z), s).astype("f")
    d = peak(cv.absdiff(g, s)) * 255
    row["edge"] = round(float(np.percentile(d[seam], 95)), 2) if seam.sum() > 30 else 0.0
    body = (lift(k.T[j].astype("f") / 255, view, k.size) > 0.6) & (d > 6)
    if p is not None:
        body &= p < 0.02
    if body.sum() > 40:
        moved = peak(cv.absdiff(z, s))[body].sum() * 255
        row["applied"] = round(float(moved / max(d[body].sum(), 1e-6)), 3)
    row["area"] = round(float(act.sum() / (k.m["width"] * k.m["height"])), 4)
    return at, s, z, act, alpha


def _membrane(k, s, g, alpha):
    """Meet the master's local tone at the seam and let go of it before the new object begins.

    The difference seen along the seam is extended inward as a smooth field. It fades where the
    picture truly changed, so a neighbouring face or wall continues without a step and the new
    object keeps its own colour.
    """
    inside = (alpha > 0.5).astype("uint8")
    if not inside.any():
        return g
    h, w = alpha.shape
    px = k.px
    r = s - g
    f = min(1.0, 0.25 / max(px, 0.5) * 1.0, 420 / max(h, w))
    size = (max(8, round(w * f)), max(8, round(h * f)))
    d = cv.distanceTransform(1 - inside, cv.DIST_L2, 5)
    e = blur(peak(np.abs(r)), 2.2 * px)
    top = max(k.t_hi / 255, 0.045)
    seed = ((d > 0) & (d <= 16 * px)).astype("f") * clamp(1.6 - e / (1.4 * top))
    if seed.sum() < 40:
        return g
    b = cv.resize(seed, size, interpolation=cv.INTER_AREA)
    v = cv.resize(r * seed[..., None], size, interpolation=cv.INTER_AREA)
    m = blur(fill(v / np.maximum(b, 1e-4)[..., None], b, trust=0.25), 1.0)
    m = np.clip(cv.resize(m, (w, h), interpolation=cv.INTER_LINEAR), -0.12, 0.12)
    same = 1 - smooth((e - 0.95 * top) / (0.9 * top))
    depth = cv.distanceTransform(inside, cv.DIST_L2, 5)
    hold = blur((same * np.exp(-((depth / (70 * px)) ** 2))).astype("f"), 1.5 * px)
    return clamp(g + m * hold[..., None])


def _behind(k, s, g, alpha, p):
    """Put the edit behind a real foreground edge.

    C = pF + (1-p)B, so a new background adds (1-p)(B'-B). That difference is only visible where the
    foreground is absent, so it is extended under the soft edge instead of being cut or guessed.
    """
    trc = k.cs.trc
    r = max(2.0, 3.0 * k.px)
    ys, xs = np.nonzero(p > 0.002)
    pad = int(14 * r)
    y0, y1 = max(0, ys.min() - pad), min(p.shape[0], ys.max() + pad + 1)
    x0, x1 = max(0, xs.min() - pad), min(p.shape[1], xs.max() + pad + 1)
    sl = np.s_[y0:y1, x0:x1]
    q = np.ascontiguousarray(p[sl], "f")
    a = alpha[sl]
    sl_s, sl_g = decode(s[sl], trc).astype("f"), decode(g[sl], trc).astype("f")
    q = soften(sl_s, q, r)
    q = np.where(q < 0.004, 0, np.where(q > 0.99, 1, q)).astype("f")
    d = sl_g - sl_s
    clear = (q <= 0.0) & (a > 0.02)
    strip = clear & (cv.distanceTransform((q <= 0.0).astype("uint8"), cv.DIST_L2, 5) <= 2.2 * r)
    open_ = clear & ~strip
    if open_.sum() > 60:
        near_w = open_.astype("f")
        den = blur(near_w, 3.0 * r)
        Bn = blur(sl_g * near_w[..., None], 3.0 * r) / np.maximum(den, 1e-4)[..., None]
        solid = (q >= 1).astype("f")
        fd = blur(solid, 2.5 * r)
        F = blur(sl_s * solid[..., None], 2.5 * r) / np.maximum(fd, 1e-4)[..., None]
        e = F - Bn
        n2 = (e * e).sum(2)
        like = clamp(((sl_g - Bn) * e).sum(2) / (n2 + 1e-5))
        # The model's own copy of the hand or head peeking out beside the real one.
        ghost = strip & (den > 0.02) & (fd > 0.02) & (n2 > 0.02) & (like > 0.4)
        if ghost.any():
            w = np.minimum(blur(ghost.astype("f"), 0.8) * 1.6, 1) * strip
            d = d + (Bn - sl_g) * w[..., None]
    hidden = (q > 0) & (a > 0)
    if hidden.any() and clear.any():
        away = clear & (cv.distanceTransform((q <= 0.0).astype("uint8"), cv.DIST_L2, 5) >= 1.5)
        seed = away if away.sum() > 40 else clear
        d = np.where(hidden[..., None], fill(d, seed.astype("f"), trust=0.15), d)
    out_lin = sl_s + (d * a[..., None]) * (1 - q)[..., None]
    z = s + (g - s) * alpha[..., None]
    touched = (cv.dilate((q > 0).astype("uint8"), _disc(2.4 * r)) > 0) & (a > 0)
    patch = z[sl]
    patch[touched] = encode(out_lin, trc).astype("f")[touched]
    patch[q >= 1] = s[sl][q >= 1]
    z[sl] = patch
    eff = alpha.copy()
    eff[sl] = a * (q < 1)
    return z, eff


def leak(k, j, sq, lq, guard):
    """Largest sample change where no change is allowed. Shares nothing with the compositor but the fence."""
    if lq is sq:
        return 0
    H, W = sq[0].shape
    allow = np.zeros((H, W), "uint8")
    x, y, w, h = k.path[j]
    allow[y : y + h, x : x + w] = lift(blur(k.fence[j].astype("f"), 0.7), (0, 0, w, h), k.size) > 0.5
    if guard is not None:
        solid = guard >= 0.98
        if k.veto is not None and k.veto[j].any():
            v = np.zeros((H, W), "f")
            v[y : y + h, x : x + w] = lift(blur(k.veto[j].astype("f"), 0.8), (0, 0, w, h), k.size)
            solid &= v < 0.002
        allow[cv.erode(solid.astype("uint8"), _disc(max(2.0, 3.0 * k.px) + 2)) > 0] = 0
    fixed = allow == 0
    worst = int(cv.absdiff(sq[0], lq[0])[fixed].max(initial=0))
    moved = np.zeros((H, W), "uint8")
    moved[::2, ::2] = (sq[1] != lq[1]) | (sq[2] != lq[2])
    if moved.any():
        # A chroma sample paints up to two luma pixels to each side when a player rebuilds RGB.
        nx = 3 if k.cs.chroma in ("left", "topleft") else 4
        ny = 3 if k.cs.chroma == "topleft" else 4
        reach = cv.dilate(moved, np.ones((ny, nx), "uint8"), anchor=(nx - 2, ny - 2)) > 0
        if (reach & fixed).any():
            worst = max(worst, 1)
    return worst


def normal_frame(k, j, sq, planes, rgb):
    m, cs = k.m, k.cs
    if k.full:
        alike = k.cc == cs or (k.retag and replace(k.cc, trc=cs.trc) == cs)
        same = planes is not None and alike and (k.cm["width"], k.cm["height"]) == k.size
        if same and k.tone is None and j not in k.mend:
            return planes
        g = rgb
        view = (0, 0, *k.size)
        if (g.shape[1], g.shape[0]) != k.size:
            up = g.shape[1] < k.size[0]
            g = clamp(cv.resize(g, k.size, interpolation=cv.INTER_LANCZOS4 if up else cv.INTER_AREA))
            if up:
                g = crisp(k, g)
        return cs.planes(clamp(corrected(k, j, g, view, regional=False)).astype("f"))
    r = k.path[j]
    view = (0, 0, *k.size)
    q = crop(sq, r)
    s = cs.rgb(q).astype("f")
    g = clamp(crisp(k, corrected(k, j, sample(k, j, rgb, view), view))).astype("f")
    alpha = border_mask(r[2], r[3], r, (m["width"], m["height"]), max(12, int(56 * k.px)))
    out = tuple(t.copy() for t in sq)
    z = s + (g - s) * alpha[..., None]
    for dst, src in zip(crop(out, r), cs.planes(z, q, s, alpha > 0, strict=True)):
        dst[:] = src
    return out


def still(base, edit, *, target=None, protect=None, effect=None, scope=None, margin=0, max_grow=0):
    """One keyframe through the same solver. Every byte outside the measured change is the base's own."""
    H, W = base.shape[:2]
    eh, ew = edit.shape[:2]
    m = dict(width=W, height=H, count=1, fps=24.0)
    f = min(1.0, 1.5 * PROXY / max(W, H))
    k = SimpleNamespace(m=m, cs=Color(trc=SRGB), cc=Color(trc=SRGB), px=unit(m), note={}, retag=False)
    k.cm = dict(width=ew, height=eh, count=1, fps=24.0)
    k.lo, k.n, k.path, k.full, k.size, k.whole_input = 0, 1, [(0, 0, W, H)], True, (W, H), False
    k.proxy = (max(32, round(W * f)), max(32, round(H * f)))
    S = cv.resize(base, k.proxy, interpolation=cv.INTER_AREA)[None]
    G = cv.resize(edit, k.proxy, interpolation=cv.INTER_AREA)[None]
    a = SimpleNamespace(timing="auto", no_auto_heal=True, no_texture=True, margin_px=margin, max_grow=max_grow)
    with ThreadPoolExecutor(1) as pool:
        _analyse(a, k, S, G, {}, target, protect, effect, scope, pool)
    row = {}
    fb = base.astype("f") / 255
    out, alpha = base.copy(), np.zeros((H, W), "f")
    got = compose(k, 0, lambda at: fb[at[1] : at[1] + at[3], at[0] : at[0] + at[2]], edit.astype("f") / 255, protect, row)
    if got is not None:
        (x, y, w, h), _, z, act, eff = got
        out[y : y + h, x : x + w][act] = np.rint(clamp(z) * 255).astype("uint8")[act]
        alpha[y : y + h, x : x + w] = eff * act
    k.note.pop("clock", None)
    return out, alpha, k.note | row


_K = None


def _boot(k):
    global _K
    _K = k
    cv.setNumThreads(1)


def _chunk(lo, hi, want):
    k = _K
    first, last = max(lo, k.lo), min(hi, k.lo + k.n)
    take = Take(k, first - k.lo, last - k.lo) if first < last else None
    out = []
    guard = None
    if k.guard is not None:
        guard = np.load(k.guard, mmap_mode="r")
    for i, sq in zip(range(lo, hi), span_frames(k.source, k.m, lo, hi)):
        j = i - k.lo
        row = dict(i=i)
        if not 0 <= j < k.n:
            out.append((sq if "normal" in want else None, sq if "locked" in want else None, row))
            continue
        planes, rgb = take(j)
        nq = normal_frame(k, j, sq, planes, rgb) if "normal" in want else None
        lq = None
        if "locked" in want:
            g = None
            if guard is not None:
                g = as_float(np.asarray(guard[i] if guard.ndim == 3 else guard))
            text = caption_hint(k.cs.rgb(sq), k.band) if getattr(k, "text", False) else None
            lq = locked_frame(k, j, sq, rgb, g, row, text)
            row["leak"] = leak(k, j, sq, lq, g)
        out.append((nq, lq, row))
    if take is not None:
        take.close()
    return out


def render(k, want=("normal", "locked"), jobs=0):
    """Yield (normal planes, locked planes, measurements) in presentation order."""
    n = k.m["count"]
    jobs = workers(jobs)
    # Each worker holds about fourteen float pictures of the master.
    need = k.m["width"] * k.m["height"] * 3 * 4 * 14
    jobs = max(1, min(jobs, int(0.7 * free_memory() / need)))
    size = int(np.clip(np.ceil(n / (jobs * 3)), 4, 24))
    cuts = [(i, min(n, i + size)) for i in range(0, n, size)]
    if jobs == 1 or n < 6:
        _boot(k)
        for lo, hi in cuts:
            yield from _chunk(lo, hi, want)
        return
    with ProcessPoolExecutor(jobs, mp_context=mp.get_context("fork"), initializer=_boot, initargs=(k,)) as pool:
        queue = deque()
        todo = iter(cuts)
        for _ in range(jobs + 1):
            c = next(todo, None)
            if c:
                queue.append(pool.submit(_chunk, *c, want))
        while queue:
            block = queue.popleft().result()
            c = next(todo, None)
            if c:
                queue.append(pool.submit(_chunk, *c, want))
            yield from block
