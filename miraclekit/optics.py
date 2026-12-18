"""Linear-light optical operators. All masks are coverages, not three-channel colors."""

from __future__ import annotations

import cv2 as cv
import numpy as np

from .common import clamp, require, smooth
from .fields import remap
from .transfer import from_lab, luminance, oklab, srgb_hex


def blur(x, r):
    return cv.GaussianBlur(x, (0, 0), r) if r > 0 else x


def mix(a, b, t):
    if np.ndim(t) == 2:
        t = t[..., None]
    return a + (b - a) * t


def retinex(source, edit, strength=0.5, albedo=False, radius=1.6):
    """Transfer the missing band only. Suppress hard edges, clipped areas and disagreeing gradients."""
    require(0 <= strength <= 1, "Detail must be 0..1")
    if not strength:
        return edit
    # Work on patches at 4K to avoid allocating two full float pyramids.
    h, w = source.shape[:2]
    if h * w > 1_400_000:
        dst = np.empty_like(edit)
        pad = max(42, int(radius * 8))
        for y in range(0, h, 512):
            for x in range(0, w, 768):
                a, b = max(0, y - pad), max(0, x - pad)
                r, s = min(y + 512, h), min(x + 768, w)
                sl = np.s_[a : r + pad, b : s + pad]
                v = retinex(source[sl], edit[sl], strength, albedo, radius)
                dst[y:r, x:s] = v[y - a : r - a, x - b : s - b]
        return dst
    lo = blur(source, radius)
    new = blur(edit, radius)
    p, q = luminance(lo), luminance(new)
    gx, gy = np.gradient(p)
    ux, uy = np.gradient(q)
    dot = blur(gx * ux + gy * uy, 3.2)
    n1 = blur(gx * gx + gy * gy, 3.2)
    n2 = blur(ux * ux + uy * uy, 3.2)
    corr = dot / np.sqrt(n1 * n2 + 1e-12)
    flat = clamp((0.000045 - np.maximum(n1, n2)) / 0.00004)
    certainty = np.maximum(smooth((corr - 0.35) / 0.52), flat)
    peak = np.maximum(np.hypot(gx, gy), np.hypot(ux, uy))
    edge = cv.dilate(peak, np.ones((5, 5), "uint8"))
    keep = (
        certainty
        * (1 - smooth((edge - 0.02) / 0.09))
        * (1 - smooth((np.maximum(p, q) - 0.74) / 0.22))
        * strength
    )
    orig = source - lo
    if albedo:
        detail = new * np.clip(luminance(orig) / (p + 0.018), -0.32, 0.32)[..., None]
    else:
        detail = orig * np.clip((q + 0.02) / (p + 0.02), 0.12, 2.15)[..., None]
    return clamp(edit + keep[..., None] * np.clip(detail - (edit - new), -0.12, 0.12))


def replace_background(src, alpha, new, *, old=None, straight=False, decontam=0.5, wrap=0.0):
    """If we have the old plate, subtract its *premultiplied* contribution; never divide by a near-zero alpha."""
    require(not (old is not None and straight), "Specify either straight foreground or source+old plate")
    require(0 <= decontam <= 1 and 0 <= wrap <= 1, "Wrap/decontam must be 0..1")
    a = clamp(alpha)[..., None]
    if old is not None:
        out = src + (new - old) * (1 - a)
    else:
        fg = src
        if not straight and decontam:
            core = smooth((alpha - 0.90) / 0.09)
            coverage = blur(core, 5)
            pred = blur(src * core[..., None], 5) / np.maximum(coverage[..., None], 0.0001)
            # Fall back to the source, not black, where no reliable foreground exists.
            edge = 4 * alpha * (1 - alpha) * smooth(coverage / 0.16)
            fg = mix(src, pred, edge * decontam)
        out = mix(new, fg, a)
    if wrap:
        coverage = blur(1 - alpha, 6)
        rim = blur((1 - a) * new, 6) / np.maximum(coverage[..., None], 0.001)
        out = mix(out, rim, wrap * 4 * alpha * (1 - alpha) * smooth(coverage / 0.3))
    # Background and opaque pixels must not inherit an inaccurate plate residual.
    out[alpha <= 0] = new[alpha <= 0]
    out[alpha >= 1] = src[alpha >= 1]
    return clamp(out)


def glass(src, coverage, old, new, transmission, delta=None, *, only_glass=False):
    """Hold the original surface/specular term and change only radiance behind the medium.
    Model: C = (1-M)*B + M*(R + tau * warp(B,D)). Never treat glass as an opaque cutout.
    """
    diff = new - old
    m = clamp(coverage)[..., None]
    refracted = diff if delta is None else remap(diff, delta)
    tau = np.asarray(transmission, dtype="f")
    require(np.all((tau >= 0) & (tau <= 1)), "Transmission must be in [0,1]")
    if tau.ndim == 2:
        tau = tau[..., None]
    return clamp(src + m * tau * refracted + (0.0 if only_glass else (1 - m) * diff))


def tint(src, cover, hex_code, reference=None, preserve_steam=False):
    """One stable material reference per shot, scene-linear OKLab luminance modulation."""
    lab = oklab(src)
    L = lab[..., 0]
    sol = cover > 0.82
    if reference is None and sol.sum() >= 12:
        reference = float(np.median(L[sol]))
    if reference is None:
        return src, reference
    req = oklab(srgb_hex(hex_code).reshape(1, 1, 3))[0, 0]
    # Preserve the folds and surface modelling, not the old material's hue.
    new_l = clamp(req[0] + (L - reference) * np.clip((req[0] + 0.16) / (reference + 0.16), 0.65, 1.6))
    chroma = np.minimum(1.0, new_l / max(0.025, req[0]))
    target = from_lab(np.stack((new_l, chroma * req[1], chroma * req[2]), axis=2))
    if preserve_steam:
        neutral = (1 - smooth(np.hypot(lab[..., 1], lab[..., 2]) / 0.085)) * smooth((L - 0.70) / 0.25)
        cover = cover * (1 - neutral)
    return mix(src, target, cover), reference


def reflection(src, new_patch, old_patch, mat, receiver, strength=0.4, roughness=2.0):
    """Project a signed change onto a calibrated planar receiver, not a flipped opaque sticker."""
    require(0 <= strength <= 1 and 0 <= roughness <= 100, "Bad reflection parameters")
    delta = cv.warpPerspective(
        new_patch - old_patch,
        mat,
        (src.shape[1], src.shape[0]),
        flags=cv.INTER_LINEAR,
        borderMode=cv.BORDER_CONSTANT,
    )
    return clamp(src + blur(delta, roughness) * receiver[..., None] * strength)


def edge_excess(out, a, b):
    return np.maximum(np.maximum(out - np.maximum(a, b), np.minimum(a, b) - out), 0)


def pyramid(a, b, alpha, levels=4):
    """Burt-Adelson with exact opaque/clear limits and a local convex limiter to stop chromatic ringing."""
    require(a.shape == b.shape and alpha.shape == a.shape[:2], "Blend shape mismatch")
    pairs = []
    x, y, t = a, b, alpha
    for _ in range(levels):
        if min(t.shape) < 8:
            break
        nx, ny = cv.pyrDown(x), cv.pyrDown(y)
        size = (t.shape[1], t.shape[0])
        pairs.append((x - cv.pyrUp(nx, dstsize=size), y - cv.pyrUp(ny, dstsize=size), t, size))
        x, y, t = nx, ny, cv.pyrDown(t)
    z = mix(x, y, t)
    for dx, dy, t, size in reversed(pairs):
        z = cv.pyrUp(z, dstsize=size) + mix(dx, dy, t)
    z = np.clip(z, np.minimum(a, b), np.maximum(a, b))
    # Return fractional transmission/soft occluders to straight linear coverage at steep contrast.
    spread = np.abs(a - b).max(axis=2)
    weight = np.minimum(4 * alpha * (1 - alpha), 1 - smooth((spread - 0.03) / 0.17))
    result = mix(mix(a, b, alpha), z, weight)
    result[alpha <= 0] = a[alpha <= 0]
    result[alpha >= 1] = b[alpha >= 1]
    return result
