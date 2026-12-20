"""Candidate -> source. Estimate against fixed context, then challenge the fit near the subject.

Only one global, bounded transform per frame. Never warp a source or a protected actor.
A feature-free scene can establish sample identity, not the location of a new object.
"""

from __future__ import annotations

import cv2 as cv
import numpy as np

from .common import gray, require
from .motion import apply_fit, fit, plausible


def collar(mask, radius):
    return cv.distanceTransform((~mask).astype("uint8"), cv.DIST_L2, 5) <= radius


def corrected(g, reference, good):
    # Registration proxy only. Gain/offset are not used to paint anyone.
    p = np.percentile(g[good], (15, 50, 85))
    q = np.percentile(reference[good], (15, 50, 85))
    scale = np.clip((q[2] - q[0]) / max(p[2] - p[0], 1), 0.81, 1.24) if p[2] - p[0] > 8 else 1.0
    return np.clip((g.astype("f") - p[1]) * scale + q[1], 0, 255).astype("uint8")


def _tracks(a, b, ctrl):
    p = cv.goodFeaturesToTrack(
        a, 520, 0.008, max(5, min(a.shape) // 65), mask=ctrl.astype("uint8") * 255, blockSize=5
    )
    if p is None or len(p) < 8:
        return None
    opts = dict(winSize=(19, 19), maxLevel=3, criteria=(3, 24, 0.015))
    q, ok, d = cv.calcOpticalFlowPyrLK(a, b, p, None, **opts)
    t, bk, _ = cv.calcOpticalFlowPyrLK(b, a, q, None, **opts)
    u = p[:, 0]
    v = q[:, 0]
    keep = ((ok & bk)[:, 0] > 0) & (d[:, 0] < 25) & (np.linalg.norm(u - t[:, 0], axis=1) < 0.65)
    h, w = ctrl.shape
    keep &= (v[:, 0] >= 2) & (v[:, 0] < w - 2) & (v[:, 1] >= 2) & (v[:, 1] < h - 2)
    if keep.sum() < 8:
        return None
    return u[keep], v[keep]


def structural(a, b, ctrl, *, gradient=False):
    """Masked local structure. Windows touching the edited subject are not controls."""

    def prep(v):
        g = gray(v).astype("f")
        if gradient:
            he = cv.magnitude(cv.Sobel(g, cv.CV_32F, 1, 0), cv.Sobel(g, cv.CV_32F, 0, 1))
            return np.minimum(255, he * 110 / max(4, float(np.percentile(he, 93))))
        return g

    x, y = prep(a), prep(b)

    def mean(z):
        return cv.GaussianBlur(z, (7, 7), 1.35)

    ok = cv.erode(ctrl.astype("uint8"), np.ones((7, 7), "uint8")) > 0
    if np.count_nonzero(ok) < 60:
        return None
    mx, my = mean(x), mean(y)
    prod = mx * my
    vx = np.maximum(mean(x * x) - mx * mx, 0)
    vy = np.maximum(mean(y * y) - my * my, 0)
    score = (
        (2 * prod + 6.5025)
        / (mx * mx + my * my + 6.5025)
        * (2 * (mean(x * y) - prod) + 58.5225)
        / (vx + vy + 58.5225)
    )
    return round(float(np.clip(score[ok], -1, 1).mean()), 5)


def register(base, cand, control, *, still=False, identity_only=False):
    require(
        base.shape == cand.shape and control.shape == base.shape[:2],
        "Use co-rasterized registration inputs",
    )
    h, w = control.shape
    I = np.eye(3)

    def fail(code):
        return I, dict(ok=False, method=code)

    if control.sum() < max(80, round(h * w * 0.06)):
        return fail("insufficient_controls")
    # A lightly eroded context prevents edge mix from driving motion. Preserve native
    # coordinates for final warp; work above thumbnail resolution for subtle drift.
    r = min(1, (1600 if still else 960) / max(h, w))
    W, H = round(w * r), round(h * r)
    if min(W, H) < 16:
        return fail("raster_too_small")
    shape = (W, H)
    mask = cv.resize(control.astype("f"), shape, interpolation=cv.INTER_AREA) > 0.999
    mask = cv.erode(mask.astype("uint8"), np.ones((5, 5), "uint8")) > 0
    if mask.sum() < max(80, round(0.035 * W * H)):
        return fail("insufficient_controls")

    def small(x):
        return cv.resize(gray(x), shape, interpolation=cv.INTER_AREA)

    x = small(base)
    z = small(cand)
    rgb_identical = np.array_equal(base[control], cand[control])
    if rgb_identical:
        return I, dict(
            ok=True,
            method="sample_identity",
            matrix=I.tolist(),
            texture_observable=bool(x[mask].std() > 3),
            residual=0.0,
        )
    y = corrected(z, x, mask)
    q = cv.GaussianBlur(x, (3, 3), 0.6)
    belt = mask & collar(~mask, max(12, round(min(W, H) * 0.075)))
    if belt.sum() < 150:
        belt = mask
    keep = mask.copy()
    keep[[0, -1], :] = False
    keep[:, [0, -1]] = False
    if keep.sum() < 50:
        return fail("insufficient_controls")
    mag = cv.magnitude(cv.Sobel(q, cv.CV_32F, 1, 0), cv.Sobel(q, cv.CV_32F, 0, 1))
    texture = (mag > 20) & mask

    def score(a):
        v = cv.absdiff(q, cv.GaussianBlur(a, (3, 3), 0.6))
        return (
            float(np.minimum(v[keep], 32).mean()),
            float(np.percentile(v[belt], 93)),
            float(np.percentile(v[texture], 85)) if texture.any() else 0.0,
        )

    first = score(y)
    props = [(first, "identity", I)]
    mm = np.array([[W / w, 0, (W / w - 1) / 2], [0, H / h, (H / h - 1) / 2], [0, 0, 1]], float)

    def test(t, name):
        if t is None or not plausible(t, W, H, 0.022 if still else 0.016):
            return
        singular = np.linalg.svd(t[:2, :2], compute_uv=False)
        if (
            singular.min() < 0.97
            or singular.max() > 1.03
            or abs(np.arctan2(t[1, 0], t[0, 0])) > np.deg2rad(1.0)
        ):
            return
        v = score(apply_fit(y, t))
        if v[0] < first[0] and v[1] <= first[1] + 1.0 and v[2] <= first[2] + 1.0:
            props.append((v, name, t))

    tracks = None
    if (still or first[0] > 0.55 or first[1] > 3 or first[2] > 4) and not identity_only:
        tracks = _tracks(x, y, mask)
        if tracks:
            dst, src = tracks
            robust = np.median(dst - src, axis=0)
            test(np.array([[1, 0, robust[0]], [0, 1, robust[1]], [0, 0, 1.0]]), "lk_offset")
            warp, inside = cv.estimateAffinePartial2D(
                src, dst, method=cv.RANSAC, ransacReprojThreshold=1.15
            )
            if warp is not None and inside.sum() >= 12 and inside.mean() > 0.60:
                hull = cv.convexHull(dst[inside.ravel() != 0])
                spread = cv.contourArea(hull) / max(W * H, 1)
                if spread > 0.07:
                    test(np.vstack((warp, [0, 0, 1])), "lk_ransac")
        # Try multiple motion families without accumulating multiple resamplings.
        if still or min(v[0][0] for v in props) > 1.2:
            t, info = fit(
                base, cand, method="still" if still else "motion", mask=control, max_size=max(W, H)
            )
            if info["ok"]:
                test(mm @ t @ np.linalg.inv(mm), info["method"])
        init = min(props, key=lambda z: z[0][0])[2]
        if texture.sum() > 120 and not np.any(abs(init[2, :2]) > 1e-8):
            try:
                inv = np.linalg.inv(init)[:2].astype("f")
                cc, warp = cv.findTransformECC(
                    x,
                    y,
                    inv,
                    cv.MOTION_AFFINE if still else cv.MOTION_TRANSLATION,
                    (3, 24, 0.00001),
                    mask.astype("uint8") * 255,
                    5,
                )
                if cc >= 0.8:
                    test(np.linalg.inv(np.vstack((warp, [0, 0, 1]))), "refined_ecc")
            except (cv.error, np.linalg.LinAlgError):
                pass
    best, name, t = min(props, key=lambda z: z[0][0] + 0.03 * z[0][1] + 0.03 * z[0][2])
    if first[0] - best[0] < 0.04 and first[2] - best[2] < 1.0:
        best, name, t = props[0]
    motion_err = None
    ring_err = None
    if tracks:
        dst, src = tracks
        err = np.linalg.norm(cv.perspectiveTransform(src[None], t)[0] - dst, axis=1)
        ring = belt[dst[:, 1].astype(int), dst[:, 0].astype(int)]
        motion_err = float(np.percentile(err, 70) / r)
        if ring.sum() >= 8:
            ring_err = float(np.percentile(err[ring], 70) / r)
    valid = bool(
        best[0] <= 7
        and best[1] <= 18
        and best[2] <= 23
        and (texture.sum() >= 36 or np.array_equal(x[mask], z[mask]))
        and (motion_err is None or motion_err < 1.35)
        and (ring_err is None or ring_err < 1.25)
    )
    T = np.linalg.inv(mm) @ t @ mm
    return T, dict(
        ok=valid,
        method=name,
        control=float(mask.mean()),
        tracks=len(tracks[0]) if tracks else 0,
        before=first[0],
        residual=best[0],
        ring_p93=best[1],
        edge_p85=best[2],
        motion_p70=motion_err,
        ring_motion_p70=ring_err,
        matrix=T.tolist(),
    )


def footprint(T, h, w):
    if np.allclose(T, np.eye(3), atol=1e-6):
        return np.ones((h, w), bool)
    # Cubic interpolation needs a valid four-sample neighbourhood. Never paint replicated borders.
    m = np.zeros((h, w), np.uint8)
    m[2:-2, 2:-2] = 1
    return cv.warpPerspective(m, T, (w, h), flags=cv.INTER_NEAREST, borderMode=cv.BORDER_CONSTANT) > 0
