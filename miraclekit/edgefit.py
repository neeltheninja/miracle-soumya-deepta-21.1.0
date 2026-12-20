"""Bounded matte refinement against the *source*, never a candidate-derived edit permission.
For opaque edges only. Leave real motion blur, hair and transmission as soft alpha.
"""

from __future__ import annotations

import cv2 as cv
import numpy as np

from .common import require, smooth


def snap_edge(guide, prior, radius, permission, *, feather=1.35):
    """Fit a displacement along source normals, regularize along contour, reconstruct coverage.

    Guide is normalized encoded RGB; foreground convention is one. An unrelated
    high contrast edge does not win if endpoints, direction or distance disagree.
    Preserve ambiguous parts of the prior and every pixel outside the approved band.
    """
    require(
        1 <= radius <= 24 and 0.5 <= feather <= 6,
        "Use a small measured normal-search radius and optical edge width",
    )
    require(
        prior.shape == guide.shape[:2] == permission.shape,
        "The edge guide, seed and permission must be native",
    )
    allowed = permission > 0.5
    require(
        not np.any((prior > 0.001) & ~allowed),
        "Annotated coverage already exceeds your permission; inspect before snapping",
    )
    z = (prior >= 0.5).astype("uint8")
    outside = 1 - z
    require(z.any() and outside.any(), "No contour to refine")
    dist = cv.distanceTransform(z, cv.DIST_L2, 5) - cv.distanceTransform(outside, cv.DIST_L2, 5)
    dist -= np.sign(dist) * 0.5
    band = (np.abs(dist) <= 0.92) & allowed
    y, x = np.where(band)
    require(len(y) > 0, "Need a boundary to fit")
    norm = cv.GaussianBlur(dist, (0, 0), 1.6)
    gx = cv.Sobel(norm, cv.CV_32F, 1, 0)[y, x]
    gy = cv.Sobel(norm, cv.CV_32F, 0, 1)[y, x]
    length = np.maximum(0.01, np.hypot(gx, gy))
    nx, ny = gx / length, gy / length
    ox = x.astype("f") - dist[y, x] * nx
    oy = y.astype("f") - dist[y, x] * ny
    positions = np.arange(-radius - 2, radius + 2.01, 0.5, dtype="f")
    rs = []
    ws = []
    for j in range(0, len(x), 8192):
        sl = np.s_[j : j + 8192, None]
        p = ox[sl] + nx[sl] * positions
        q = oy[sl] + ny[sl] * positions
        samples = cv.remap(guide, p, q, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)
        # Compare short tangentially regularized normal profiles. Multi-channel
        # agreement handles red/green edges of nearly equal luminance.
        left = samples[:, :4].mean(1)
        right = samples[:, -4:].mean(1)
        axis = right - left
        sep = np.linalg.norm(axis, axis=1)
        axis /= np.maximum(0.01, sep)[:, None]
        change = np.einsum("ijk,ik->ij", samples[:, 8:] - samples[:, :-8], axis)
        grad = np.einsum("ijk,ik->ij", samples[:, 6:-2] - samples[:, 2:-6], axis)
        xx = positions[4:-4]
        signal = 0.5 * (grad + change) * np.exp(-0.43 * (xx / max(1, radius)) ** 2)
        winner = np.argmax(signal, axis=1)
        rows = np.arange(len(winner))
        v = signal[rows, winner]
        # Subpixel peak refinement by restricted local moment.
        weight = np.maximum(signal, 0) ** 2 * (np.abs(xx[None, :] - xx[winner, None]) <= 1.5)
        target = np.sum(weight * xx, axis=1) / np.maximum(1e-6, weight.sum(1))
        confidence = (
            smooth((sep - 0.04) / 0.16)
            * smooth((v - 0.03) / 0.14)
            * smooth((v / np.maximum(0.02, sep) - 0.15) / 0.35)
        )
        rs.append(target)
        ws.append(confidence)
    shift = np.concatenate(rs)
    conf = np.concatenate(ws)

    def average(v):
        canvas = np.zeros_like(prior, dtype="f")
        canvas[y, x] = v
        return cv.GaussianBlur(canvas, (0, 0), max(1.4, min(3.6, radius * 0.32)))

    avg = average(conf * shift) / np.maximum(1e-6, average(conf))
    strength = np.minimum(1, average(conf) / np.maximum(1e-6, average(1)))
    # Extend just the fitted scalar displacement from the nearest band sample.
    _, labels = cv.distanceTransformWithLabels(
        (~band).astype("uint8"), cv.DIST_L2, 5, labelType=cv.DIST_LABEL_PIXEL
    )
    lp = labels[y, x]
    slut = np.zeros(labels.max() + 1, "f")
    clut = slut.copy()
    slut[lp] = np.clip(avg[y, x], -radius, radius)
    clut[lp] = strength[y, x]
    cand = smooth(0.5 + (dist - slut[labels]) / feather)
    out = prior + (cand - prior) * clut[labels]
    out[~allowed] = 0
    out[np.abs(dist) > radius + feather] = prior[np.abs(dist) > radius + feather]
    return out, dict(
        confident_fraction=round(float((conf > 0.5).mean()), 4),
        p95_abs_shift=round(float(np.percentile(np.abs(slut[lp]), 95)), 3),
        max_abs_shift=float(np.max(abs(slut))),
        low_evidence_pixels=int(np.sum(conf < 0.18)),
    )
