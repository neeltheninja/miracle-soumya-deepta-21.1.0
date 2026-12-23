"""Time-aligned data, not pictures posing as alpha. All fields are normalized float32.

A displacement is a backwards lookup: output pixel (x,y) reads (x+dx,y+dy).
Full-size displacement (in source pixels) is never resized implicitly.
"""

from __future__ import annotations

from itertools import repeat
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageOps

from .common import clamp, finite, rat, require, resize
from .media import frames, inspect_media, raw_pipe, read_exact, ready
from .transfer import SRGB, Color, decode

STILLS = {".png", ".tif", ".tiff", ".jpg", ".jpeg", ".webp", ".bmp", ".avif"}


def as_float(a):
    if a.dtype == bool:
        return a.astype("f")
    if a.dtype.kind == "u":
        return a.astype("f") / np.iinfo(a.dtype).max
    require(a.dtype.kind == "f", "Use unsigned or normalized floating point")
    return finite(np.asarray(a, dtype="f"))


def matte_image(path, w, h, *, channel="auto"):
    """Prefer true alpha, otherwise the grey values. Do not threshold coverage."""
    if Path(path).suffix.lower() == ".npy":
        a = as_float(np.load(path, allow_pickle=False))
    else:
        with Image.open(path) as p:
            im = ImageOps.exif_transpose(p)
            if im.mode in ("I;16", "L", "1", "F"):
                a = as_float(np.asarray(im))
            else:
                rgba = np.asarray(im.convert("RGBA"))
                if channel == "alpha" or (channel == "auto" and np.min(rgba[..., 3]) < 255):
                    a = as_float(rgba[..., 3])
                else:
                    a = as_float(np.asarray(im.convert("L")))
    require(a.ndim == 2 and a.min() >= -0.002 and a.max() <= 1.002, "Mask must be a single plane in 0..1")
    return resize(clamp(a), w, h, matte=True)


def field(path, m, kind="mask"):
    """Yields exactly n frames. Missing, short, mis-timed or stretched mattes must fail closed."""
    n, w, h = m["count"], m["width"], m["height"]
    if not path:
        yield from repeat(None, n)
        return
    require(Path(path).is_file(), "Missing " + kind + ": " + str(path))
    suffix = Path(path).suffix.lower()
    if suffix == ".npy":
        data = np.load(path, mmap_mode="r", allow_pickle=False)
        scalar = kind == "mask" or (
            kind == "transmission" and (data.ndim == 2 or (data.ndim == 3 and data.shape[-1] != 3))
        )
        dims = 2 if scalar else 3
        require(data.ndim in (dims, dims + 1), "Unexpected tensor rank for " + kind)
        sequence = data.ndim == dims + 1
        require(not sequence or len(data) == n, "Field time axis must equal frame count")
        for i in range(n):
            x = data[i] if sequence else data
            # Float memmap inputs are immutable. Operators may make local holdout edits.
            if not x.flags.writeable:
                x = x.copy()
            if kind == "flow":
                require(
                    x.shape == (h, w, 2) and x.dtype.kind == "f",
                    "Flow is float H x W x 2 in native pixels",
                )
                yield finite(np.asarray(x, dtype="f"), "displacement")
                continue
            a = as_float(x)
            require(a.min() >= -0.002 and a.max() <= 1.002, "Expected 0..1 coverage/linear color values")
            require(
                (scalar and a.ndim == 2) or (a.ndim == 3 and a.shape[-1] == 3),
                "Color data needs three channels",
            )
            yield clamp(resize(a, w, h, matte=scalar))
        return
    require(kind != "flow", "Supply backward XY displacements as .npy")
    if suffix in STILLS:
        if kind == "mask":
            f = matte_image(path, w, h)
        else:
            require(not m.get("is_hdr"), "Use a same-space video plate or linear float .npy for HDR")
            with Image.open(path) as img:
                arr = np.asarray(ImageOps.exif_transpose(img).convert("RGB"))
                val = as_float(arr)
                f = clamp(resize(decode(val, SRGB) if kind == "plate" else val, w, h))
        yield from repeat(f, n)
        return
    info = inspect_media(path)
    index = None
    if kind == "mask" and info["count"] != n:
        from .deliver import clock_index

        index = clock_index(info, m, kind)
    require(
        index is not None
        or (
            info["count"] == n
            and abs(float(rat(info["rate"]) - rat(m["rate"]))) * m["duration"] < 0.05
            and not info["is_vfr"]
            and not info["rotation"]
            and not info["pts0"]
        ),
        f"{kind} timing mismatch. Conform and verify its first and last frames.",
    )
    if kind == "mask":
        W, H = info["width"], info["height"]
        embedded = info["pixel_format"].startswith(
            ("yuva", "rgba", "argb", "bgra", "abgr", "gbrap", "ya")
        )
        vf = (
            "alphaextract,format=gray16le"
            if embedded
            else "scale=in_range=auto:out_range=full,format=gray16le"
        )
        args = [
            "-threads",
            "2",
            "-i",
            Path(path).resolve(),
            "-map",
            f"0:{info['video']['index']}",
            "-an",
            "-vf",
            vf,
            "-pix_fmt",
            "gray16le",
        ]
        with raw_pipe(args) as pipe:
            at = -1
            for i in range(n):
                want = i if index is None else int(index[i])
                while at < want:
                    data = read_exact(pipe, 2 * H * W)
                    at += 1
                v = np.frombuffer(data, "<u2").reshape(H, W)
                x = resize(as_float(v), w, h, matte=True).copy()
                # Remove only the extreme codec pedestal. Do not binarize the rest.
                x[x < 0.003] = 0
                x[x > 0.997] = 1
                yield x
    else:
        require(kind == "plate", "Use a calibrated RGB image or .npy for transmission")
        ready(info, "Plate")
        cs = Color.of(info)
        dst = Color.of(m)
        for q in frames(path, info):
            yield clamp(resize(decode(dst.convert(cs.rgb(q), cs), dst.trc), w, h))


def guided(guide, a, r=4, eps=0.0003):
    """Local linear guided filter. The RGB itself is never blurred here."""
    k = 2 * max(1, int(r)) + 1

    def mean(z):
        return cv.boxFilter(z, -1, (k, k))

    x = np.ascontiguousarray(guide, dtype="f")
    v = np.ascontiguousarray(a, dtype="f")
    mx, mv = mean(x), mean(v)
    b = (mean(x * v) - mx * mv) / (np.maximum(mean(x * x) - mx * mx, 0) + eps)
    return clamp(mean(b) * x + mean(mv - b * mx))


def refine(guide, a, amount=0.45):
    require(0 <= amount <= 1, "Refine must be 0..1")
    if not amount:
        return a
    # An already continuous matte is stronger evidence than the brightness edge.
    soft = ((a > 0.01) & (a < 0.99)).mean()
    blend = amount * (0.3 if soft > 0.004 else 1)
    v = guided(guide, a)
    out = clamp(a + blend * (v - a))
    # Guidance may refine uncertainty, not invent coverage or cut holes into sure foreground.
    out[a <= 0] = 0
    out[a >= 1] = 1
    return out


def remap(arr, delta, *, black=False):
    h, w = arr.shape[:2]
    require(delta.shape == (h, w, 2), "Offset map has wrong shape")
    xx = np.arange(w, dtype="f")[None, :] + delta[..., 0]
    yy = np.arange(h, dtype="f")[:, None] + delta[..., 1]
    return cv.remap(
        arr, xx, yy, cv.INTER_LINEAR, borderMode=cv.BORDER_CONSTANT if black else cv.BORDER_REPLICATE
    )
