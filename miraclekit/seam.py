"""Find where a *change* ends rather than cutting around the old silhouette."""

from __future__ import annotations

import cv2 as cv
import numpy as np

from .common import clamp, gray, require, smooth, u8
from .fields import guided
from .optics import blur


def distance(seed):
    return cv.distanceTransform((~seed).astype("uint8"), cv.DIST_L2, 5)


def ell(r):
    r = max(1, int(round(r)))
    return cv.getStructuringElement(cv.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def lab_delta(base, edit):
    # Floating point CIE L*a*b* avoids uint8 wraparound or a 2.55x luma weight.
    a = cv.cvtColor(base, cv.COLOR_RGB2LAB)
    b = cv.cvtColor(edit, cv.COLOR_RGB2LAB)
    return np.linalg.norm(a - b, axis=2)


def islands(seed, energy, minimum=6, split=0.0):
    n, l, st, _ = cv.connectedComponentsWithStats(seed.astype("uint8"), connectivity=8)
    if n <= 1:
        return np.zeros_like(seed, dtype=bool), []
    largest = max(st[1:, 4])
    valid = np.zeros(n, dtype=bool)
    details = []
    totals = np.bincount(l.ravel(), weights=energy.ravel(), minlength=n)
    for k in range(1, n):
        x, y, w, h, area = map(int, st[k])
        amp = totals[k] / area
        thin = max(w, h) > max(8, minimum) and max(w, h) > min(w, h) * 3
        # Keep significant narrow lettering/straps and small separated panels; never largest-only.
        if area < minimum and not thin:
            continue
        if area < split * largest and not thin and amp < 16:
            continue
        valid[k] = True
        details.append(dict(xywh=[x, y, w, h], pixels=area, mean=round(float(amp), 3)))
    return valid[l], sorted(details, key=lambda k: k["pixels"], reverse=True)


def match_grade(base, raw, permit=None, limit=8):
    delta = base[::4, ::4] - raw[::4, ::4]
    val = np.max(np.abs(delta), axis=2)
    ok = val < 0.12
    if permit is not None:
        ok &= permit[::4, ::4]
    if ok.sum() < max(48, int(0.025 * val.size)):
        return np.zeros(3, "f")
    med = np.median(delta[ok], axis=0)
    dev = np.max(np.abs(delta - med), axis=2)
    ok &= dev < 0.042
    if ok.sum() < 48:
        return np.zeros(3, "f")
    return np.clip(np.median(delta[ok], axis=0), -limit / 255, limit / 255).astype("f")


def detect(
    base,
    edit,
    *,
    mode="object",
    allowed=None,
    effects=None,
    mirror=False,
    split=0.0,
    minimum=6,
    threshold=None,
    push=18,
    feather=22,
    still=False,
    focus=None,
    localize=False,
):
    """Image inputs are gamma-coded RGB in 0..1. Return a soft *support*, not object opacity."""
    h, w = base.shape[:2]
    require(
        push >= 0 and feather >= 1 and 0 <= split <= 1 and minimum >= 1, "Invalid envelope parameters"
    )
    scale = min(1.0, (1800 if still else 1080) / max(h, w))
    W, H = max(1, round(w * scale)), max(1, round(h * scale))

    def small(x):
        return cv.resize(x, (W, H), interpolation=cv.INTER_AREA) if (w, h) != (W, H) else x

    s, e = small(base), small(edit)
    permit = small(allowed) > 0.05 if allowed is not None else np.ones((H, W), bool)
    effect = small(effects) > 0.05 if effects is not None else np.zeros_like(permit)
    slow = blur(s, 0.8)
    elow = blur(e, 0.8)
    y = gray(slow)
    if still:
        energy = lab_delta(slow, elow)
    else:
        delta = (elow - slow) * 255
        chroma = np.maximum(np.abs(delta[..., 0] - delta[..., 1]), np.abs(delta[..., 2] - delta[..., 1]))
        energy = np.maximum(np.max(np.abs(delta), axis=2), 0.72 * chroma)
    typical = energy[energy < (10 if still else 18)]
    flat = float(np.percentile(typical, 86)) if typical.size >= 100 else 3.0
    dark_values = energy[(y < 0.32) & (energy < 11)]
    dark = float(np.percentile(dark_values, 86)) if dark_values.size >= 64 else 2.0
    thr = (
        threshold
        if threshold is not None
        else max((6 if mode == "lighting" else 9) if still else 18, flat * 2.0)
    )
    require(0 < thr <= 255, "Check change threshold")
    seed = (energy >= thr) & permit
    if localize:
        # Differences explained by a nearby sample of the SAME material are often
        # subpixel drift on a moving edge. Both directions matter for removals.
        radius = max(2, min(7, round(min(H, W) * 0.007)))
        kernel = ell(radius)

        def unexplained(a, b):
            return np.maximum(a - cv.dilate(b, kernel), cv.erode(b, kernel) - a).max(axis=2) * 255.0

        novelty = np.maximum(unexplained(slow, elow), unexplained(elow, slow))
        seed &= (novelty >= max(9.0, thr * 0.57)) | (energy > max(74.0, thr * 3.4))
    core, components = islands(seed, energy, minimum, split)
    if focus is not None:
        votes = small(focus) > 0.02
        # Unlike a cutout, a seed selects entire connected changes. Space around it
        # stays available for displaced geometry, blur, shadows, reflections.
        _, cc = cv.connectedComponents(core.astype("uint8"), connectivity=8)
        chosen = np.unique(cc[votes | effect])
        core = np.isin(cc, chosen[chosen > 0])
    # Indirect effects may be detached from the object and anywhere in the frame.
    soft = blur(energy.astype("f"), 1.6)
    weak = soft > np.where((y < 0.32) & (effect | mirror), max(2.0, 1.32 * dark), max(3.3, flat * 1.5))
    secondary = (effect & weak) & permit
    if mirror and not (localize and focus is not None):
        # Reject scattered exposure noise. Search beyond the main object only on smooth dark receivers.
        dark_seed = (y < 0.34) & (soft > max(3.0, 1.65 * dark)) & (energy < max(thr * 2, 35)) & permit
        graded, _ = islands(dark_seed, energy, max(16, round(W * H * 0.00025)))
        secondary |= graded
    core |= secondary
    if not core.any():
        return np.zeros((h, w), "f"), dict(
            status="NO_SUPPORT", islands=[], coverage=0, threshold=thr, core_pct=0
        )
    rad = max(1, round(scale * max(6, push)))
    local = distance(core) <= max(2 * rad, round(min(W, H) * 0.045))
    # Connected hysteresis, constrained to a neighbourhood; never fill protected holes.
    if localize:
        weak &= (novelty > max(2.5, 0.8 * flat)) | effect
    eligible = ((local & weak) | core) & permit
    _, labels = cv.connectedComponents(eligible.astype("uint8"), connectivity=8)
    keep = np.unique(labels[core])
    env = np.isin(labels, keep[keep != 0])
    if mode == "surface":
        env = cv.dilate(env.astype("uint8"), ell(1)) > 0
        mask = cv.resize(env.astype("f"), (w, h), interpolation=cv.INTER_LINEAR)
        mask = clamp(guided((gray(base) + gray(edit)) * 0.5, mask, r=max(2, round(min(h, w) * 0.003))))
    else:
        dist = distance(env)
        mask = 1 - smooth((dist - push * scale) / max(1.0, feather * scale))
        if (w, h) != (W, H):
            mask = cv.resize(mask, (w, h), interpolation=cv.INTER_LINEAR)
    if allowed is not None:
        mask *= allowed
    mask[mask < 0.001] = 0
    mask[mask > 0.999] = 1
    return mask.astype("f"), dict(
        status="DETECTED",
        threshold=round(float(thr), 3),
        core_pct=round(100 * float(core.mean()), 4),
        coverage=round(float(mask.mean()), 5),
        noise=[round(flat, 3), round(dark, 3)],
        analysis_size=[W, H],
        island_count=len(components),
        islands=components[:24],
    )


def border_mask(w, h, roi, canvas, feather):
    x, y, _, _ = roi
    W, H = canvas
    require(feather > 1 and min(w, h) >= 12, "Window is too small or feather invalid")
    f = min(w // 4, h // 4, feather)

    def ramp(length, touch_a, touch_b):
        v = np.ones(length, "f")
        u = 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, f, dtype="f"))
        if not touch_a:
            v[:f] = u
        if not touch_b:
            v[-f:] = u[::-1]
        return v

    return ramp(h, y == 0, y + h == H)[:, None] * ramp(w, x == 0, x + w == W)[None, :]


def caption_hint(src, band=(0.62, 1.0)):
    """Per-frame glyph candidates, including colored strokes. A heuristic, not OCR."""
    y = gray(src)
    h, w = y.shape
    top, bot = [int(t * h) for t in band]
    v = u8(src)
    hsv = cv.cvtColor(v, cv.COLOR_RGB2HSV)
    contrast = cv.dilate(y, ell(4)) - cv.erode(y, ell(4))
    bright = (hsv[..., 2] >= 180) & ((hsv[..., 1] <= 55) | (hsv[..., 1] >= 95)) & (contrast > 0.22)
    bright[:top] = False
    bright[bot:] = False
    n, l, st, centres = cv.connectedComponentsWithStats(bright.astype("uint8"), connectivity=8)
    ids = [
        i
        for i in range(1, n)
        if 3 <= st[i, 4] < 0.012 * w * h and 2 <= st[i, 3] < 0.12 * h and st[i, 2] < 0.36 * w
    ]
    # Require nearby characters at a compatible baseline, not isolated glints.
    ok = []
    for i in ids[:500]:
        x, t = centres[i]
        rad = max(st[i, 3], h * 0.014)
        if (
            sum(
                abs(centres[k, 1] - t) < 0.75 * rad and abs(centres[k, 0] - x) < 5 * rad
                for k in ids[:500]
            )
            >= 3
        ):
            ok.append(i)
    result = np.isin(l, ok).astype("uint8")
    outline = cv.dilate(result, ell(max(1, round(h / 520))))
    return np.maximum(result, outline * (y < 0.3)).astype("f")
