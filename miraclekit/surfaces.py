"""Warp artwork in premultiplied linear light. User keys beat a weak track."""

from __future__ import annotations

import cv2 as cv
import numpy as np
from PIL import Image, ImageOps

from .common import arg_json, clamp, finite, load, require
from .motion import track_plane
from .optics import blur, mix
from .transfer import SRGB, decode, luminance


def quad(points):
    v = finite(np.asarray(points, dtype="f"), "quad")
    require(
        v.shape == (4, 2) and cv.isContourConvex(v) and abs(cv.contourArea(v)) >= 4,
        "Use non-self-intersecting TL,TR,BR,BL pixel points",
    )
    return v


def interpolate(keys, index):
    k = sorted(keys)
    require(k, "Provide at least one measured key")
    if index <= k[0]:
        return keys[k[0]]
    if index >= k[-1]:
        return keys[k[-1]]
    j = np.searchsorted(k, index)
    l, r = k[j - 1], k[j]
    return mix(keys[l], keys[r], (index - l) / (r - l))


def read_keys(spec, n):
    ks = {int(i): finite(np.asarray(v, dtype="f"), "track") for i, v in spec.items()}
    require(ks and min(ks) >= 0 and max(ks) < n, "Key index outside clip")
    require(len({a.shape for a in ks.values()}) == 1, "Inconsistent key geometry")
    return ks


class Placement:
    def __init__(self, a, n):
        require(
            sum(bool(x) for x in (a.quad, a.quad_track, a.mesh)) == 1,
            "Provide --quad, --quad-track or --mesh",
        )
        require(not a.track_quad or a.quad, "Automatic plane tracking needs an initial --quad")
        self.track = a.track_quad
        self.mesh = bool(a.mesh)
        self.reference = None
        data = load(a.mesh or a.quad_track) if not a.quad else {"0": arg_json(a.quad)}
        self.keys = read_keys(data, n)
        for v in self.keys.values():
            if self.mesh:
                require(
                    v.ndim == 3 and v.shape[2] == 2 and min(v.shape[:2]) >= 2,
                    "Mesh keys are rectangular grids of [x,y] points",
                )
            else:
                quad(v)

    def at(self, i, rgb8):
        v = interpolate(self.keys, i)
        if self.mesh:
            return v
        if self.track:
            if self.reference is None:
                self.reference = rgb8.copy()
            elif i:
                roi = np.zeros(rgb8.shape[:2], "uint8")
                cv.fillConvexPoly(roi, np.rint(v).astype("i"), 255)
                region = cv.dilate(roi, np.ones((15, 15), "uint8")) > 0
                m = track_plane(self.reference, rgb8, region)
                v = cv.perspectiveTransform(v[None], m)[0]
        return quad(v)


def polygon_map(s, d):
    return cv.getPerspectiveTransform(quad(s), quad(d))


def art(path):
    with Image.open(path) as im:
        x = np.asarray(ImageOps.exif_transpose(im).convert("RGBA")).astype("f") / 255
    require(min(x.shape[:2]) >= 2 and x[..., 3].max() > 0, "Design empty or too small")
    return np.dstack([decode(x[..., :3], SRGB) * x[..., 3:], x[..., 3]])


def mesh_map(src, w, h, grid):
    """Regular source UVs, deforming measured screen vertices. Rasterize inverse UVs once per frame."""
    nr, nc = grid.shape[:2]
    sh, sw = src.shape[:2]
    origin = np.stack(
        np.meshgrid(np.linspace(0, sw - 1, nc), np.linspace(0, sh - 1, nr)), axis=-1
    ).astype("f")
    uv = np.full((h, w, 2), -1000, dtype="f")
    claimed = np.zeros((h, w), bool)
    for y in range(nr - 1):
        for x in range(nc - 1):
            for offsets in (((0, 0), (0, 1), (1, 1)), ((0, 0), (1, 1), (1, 0))):
                pts = np.float32([grid[y + j, x + i] for j, i in offsets])
                coords = np.float32([origin[y + j, x + i] for j, i in offsets])
                require(
                    cv.contourArea(pts, oriented=True) > 0.1,
                    "Mesh foldover. Split occluded regions or supply new keys.",
                )
                bx, by, bw, bh = cv.boundingRect(pts)
                l, t = max(0, bx), max(0, by)
                r, b = min(w, bx + bw), min(h, by + bh)
                if r <= l or b <= t:
                    continue
                M = cv.getAffineTransform(pts, coords)
                yy, xx = np.mgrid[t:b, l:r].astype("f")
                inside = np.ones(xx.shape, bool)
                for p, q in zip(pts, np.roll(pts, -1, axis=0)):
                    inside &= (q[0] - p[0]) * (yy - p[1]) - (q[1] - p[1]) * (xx - p[0]) >= -0.001
                require(
                    not np.any(
                        claimed[t:b, l:r]
                        & inside
                        & (np.abs(uv[t:b, l:r, 0] - (xx * M[0, 0] + yy * M[0, 1] + M[0, 2])) > 1.5)
                    ),
                    "Stacked UVs: split hidden garment geometry",
                )
                for c in range(2):
                    uv[t:b, l:r, c][inside] = (xx * M[c, 0] + yy * M[c, 1] + M[c, 2])[inside]
                claimed[t:b, l:r] |= inside
    return cv.remap(src, uv, None, cv.INTER_LINEAR, borderMode=cv.BORDER_CONSTANT)


def warp_art(src, points, w, h):
    if points.ndim == 3:
        return mesh_map(src, w, h, points)
    a, b = src.shape[:2]
    srcpts = np.float32([[0, 0], [b - 1, 0], [b - 1, a - 1], [0, a - 1]])
    return cv.warpPerspective(
        src, polygon_map(srcpts, points), (w, h), flags=cv.INTER_LINEAR, borderMode=cv.BORDER_CONSTANT
    )


def print_art(base, rgba, visibility, *, shading=False, reference=None, opacity=1.0):
    alpha = clamp(rgba[..., 3])
    foreground = rgba[..., :3] / np.maximum(alpha[..., None], 1e-6)
    alpha = alpha * visibility * opacity
    if shading:
        y = luminance(base)
        mask = visibility > 0.65
        if reference is None and mask.sum() > 8:
            reference = max(float(np.median(y[mask])), 0.015)
        if reference:
            broad = blur(visibility, 4)
            light = blur(y * visibility, 4) / np.maximum(broad, 0.001)
            folds = np.clip((y + 0.01) / (light + 0.01), 0.52, 1.5)
            foreground = (
                foreground
                * folds[..., None]
                * np.clip((light + 0.015) / (reference + 0.015), 0.22, 2.5)[..., None]
            )
    return mix(base, clamp(foreground), alpha), reference, alpha
