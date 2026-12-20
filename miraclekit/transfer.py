"""Explicit 4:2:0 range/matrix and transfer math. Compositing works in linear RGB.

Only the changed residual re-enters a source chroma plane. No RGB round-trip
for the untouched plates. Restore shared cells only when the whole cell is allowed.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import cv2 as cv
import numpy as np

from .common import clamp, require

MATRIX = {
    "bt709": (0.2126, 0.0722),
    "smpte170m": (0.299, 0.114),
    "bt470bg": (0.299, 0.114),
    "bt2020nc": (0.2627, 0.0593),
}
PQ = "smpte2084"
HLG = "arib-std-b67"
SRGB = "iec61966-2-1"


def decode(x, trc="bt709"):
    x = clamp(np.asarray(x, dtype=np.float32))
    if trc == SRGB:
        return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
    if trc == PQ:
        p = x ** (32 / 2523)
        return (np.maximum(p - 3424 / 4096, 0) / np.maximum(2413 / 128 - 2392 / 128 * p, 1e-6)) ** (
            16384 / 2610
        )
    if trc == HLG:
        return np.where(x <= 0.5, x * x / 3, (np.exp((x - 0.55991073) / 0.17883277) + 0.28466892) / 12)
    if trc == "linear":
        return x
    require(trc in ("bt709", "smpte170m", "bt2020-10", "bt2020-12"), "Unsupported transfer: " + trc)
    return np.where(x < 0.081, x / 4.5, ((x + 0.099) / 1.099) ** (1 / 0.45))


def encode(x, trc="bt709"):
    x = clamp(np.asarray(x, dtype=np.float32))
    if trc == SRGB:
        return np.where(x <= 0.0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - 0.055)
    if trc == PQ:
        p = x ** (2610 / 16384)
        return ((3424 / 4096 + 2413 / 128 * p) / (1 + 2392 / 128 * p)) ** (2523 / 32)
    if trc == HLG:
        return np.where(
            x <= 1 / 12,
            np.sqrt(x * 3),
            0.17883277 * np.log(np.maximum(12 * x - 0.28466892, 1e-7)) + 0.55991073,
        )
    if trc == "linear":
        return x
    require(trc in ("bt709", "smpte170m", "bt2020-10", "bt2020-12"), "Unsupported transfer: " + trc)
    return np.where(x < 0.018, x * 4.5, 1.099 * x**0.45 - 0.099)


def cells(x):
    h, w = x.shape[:2]
    return x.reshape(h // 2, 2, w // 2, 2)


def luminance(x, kr=0.2126, kb=0.0722):
    return kr * x[..., 0] + (1 - kr - kb) * x[..., 1] + kb * x[..., 2]


def crop(planes, roi):
    x, y, w, h = roi
    return tuple(a[y // s : (y + h) // s, x // s : (x + w) // s] for s, a in zip((1, 2, 2), planes))


@dataclass(frozen=True)
class Color:
    depth: int = 8
    matrix: str = "bt709"
    full: bool = False
    trc: str = "bt709"
    primaries: str = "bt709"
    chroma: str = "left"

    @classmethod
    def of(cls, m, depth=None):
        s = m["video"]

        def pick(k, alt):
            return s[k] if s.get(k) not in ("", "unknown", "unspecified", None) else alt

        mat = pick(
            "color_space",
            "bt2020nc"
            if m.get("is_hdr")
            else ("smpte170m" if m["width"] < 1280 and m["height"] < 720 else "bt709"),
        )
        spec = cls(
            depth or m["depth"],
            mat,
            pick("color_range", "tv") == "pc" or s.get("pix_fmt", "").startswith("yuvj"),
            pick("color_transfer", "bt709"),
            pick("color_primaries", "bt2020" if mat == "bt2020nc" else "bt709"),
            pick("chroma_location", "left"),
        )
        require(
            spec.matrix in MATRIX and spec.depth in (8, 10),
            "Normalize unsupported matrix or depth first",
        )
        return spec

    @property
    def pix(self):
        return "yuv420p10le" if self.depth == 10 else "yuv420p"

    @property
    def hdr(self):
        return self.trc in (HLG, PQ)

    @property
    def dtype(self):
        return "<u2" if self.depth == 10 else "u1"

    @property
    def peak(self):
        return (1 << self.depth) - 1

    @property
    def units(self):
        s = 1 << (self.depth - 8)
        return (0, self.peak, self.peak, 128 * s) if self.full else (16 * s, 219 * s, 224 * s, 128 * s)

    @property
    def tags(self):
        return [
            "-color_range",
            "pc" if self.full else "tv",
            "-colorspace",
            self.matrix,
            "-color_primaries",
            self.primaries,
            "-color_trc",
            self.trc,
            "-chroma_sample_location",
            self.chroma,
        ]

    @property
    def signal(self):
        return f"setparams=range={'full' if self.full else 'limited'}:colorspace={self.matrix}:color_primaries={self.primaries}:color_trc={self.trc}"

    def rgb(self, q):
        """Encoded, normalized RGB. Chroma is reconstructed once, never through BGR8."""
        y, u, v = q
        h, w = y.shape
        lo, yr, cr, mid = self.units
        kr, kb = MATRIX[self.matrix]
        yy = (y.astype("f") - lo) / yr

        def plane(a):
            z = (a.astype("f") - mid) / cr
            # Use pixel-centred bilinear upsampling. Shift by 1/4 of a chroma cell for cosited samples.
            if self.chroma in ("left", "topleft"):
                # separable via a single affine inverse sampling; borders replicate, not black
                return cv.warpAffine(
                    z,
                    np.float32([[0.5, 0, 0], [0, 0.5, 0 if self.chroma == "topleft" else -0.25]]),
                    (w, h),
                    flags=cv.INTER_LINEAR | cv.WARP_INVERSE_MAP,
                    borderMode=cv.BORDER_REPLICATE,
                )
            return cv.resize(z, (w, h), interpolation=cv.INTER_LINEAR)

        r = yy + 2 * (1 - kr) * plane(v)
        b = yy + 2 * (1 - kb) * plane(u)
        return clamp(np.stack((r, (yy - kr * r - kb * b) / (1 - kr - kb), b), axis=2))

    def convert(self, encoded, source):
        require(
            self.primaries == source.primaries,
            "Different primaries: color-convert the candidate before editing",
        )
        require(
            not (self.hdr or source.hdr) or self.trc == source.trc,
            "SDR/PQ/HLG mismatch. Use an explicit approved color conversion.",
        )
        return encoded if self.trc == source.trc else encode(decode(encoded, source.trc), self.trc)

    def planes(self, rgb, source=None, base=None, allow=None, strict=True, chroma_fence=None):
        """No-op is exactly source. Partial 2x2 permissions are never rounded out in strict mode."""
        lo, yr, cr, mid = self.units
        kr, kb = MATRIX[self.matrix]
        d = clamp(rgb) if base is None else clamp(rgb) - base
        if source is not None:
            # Filtering must not borrow a residual from a denied/protected sample.
            require(allow is not None and base is not None, "A residual needs its source and support")
            d[~allow] = 0
        dy = luminance(d, kr, kb)

        def chroma(i, k):
            cb = (d[..., i] - dy) / (2 * (1 - k))
            if self.chroma in ("left", "topleft"):
                cb = cv.sepFilter2D(
                    cb,
                    -1,
                    np.float32([0.25, 0.5, 0.25]),
                    np.float32([0.25, 0.5, 0.25])
                    if self.chroma == "topleft"
                    else np.float32([0.5, 0.5]),
                    anchor=(-1, -1 if self.chroma == "topleft" else 0),
                    borderType=cv.BORDER_REPLICATE,
                )
                return cb[::2, ::2]
            return cells(cb).mean(axis=(1, 3))

        def quant(z):
            return np.clip(np.rint(z), 0, self.peak).astype(self.dtype)

        du, dv = chroma(2, kb), chroma(0, kr)
        if source is None:
            return quant(lo + yr * dy), quant(mid + cr * du), quant(mid + cr * dv)
        require(allow is not None and base is not None, "A residual needs its source and support")
        from .integrity import chroma_support

        if chroma_fence is not None:
            require(
                strict and chroma_fence.shape == allow.shape and not (allow & ~chroma_fence).any(),
                "Invalid chroma write fence",
            )
        chroma_ok = (
            chroma_support(allow if chroma_fence is None else chroma_fence, self.chroma)
            if strict
            else cells(allow).any(axis=(1, 3))
        )
        y, u, v = source
        return (
            np.where(allow, quant(y + yr * dy), y),
            np.where(chroma_ok, quant(u + cr * du), u),
            np.where(chroma_ok, quant(v + cr * dv), v),
        )

    def at(self, depth):
        require(not self.hdr or depth == 10, "HDR editing needs 10-bit samples")
        return replace(self, depth=depth)


def srgb_hex(s):
    h = str(s).removeprefix("#")
    require(len(h) == 6, "Specify six sRGB digits")
    return decode(np.asarray(list(bytes.fromhex(h)), np.float32) / 255, SRGB)


def oklab(linear):
    m1 = np.float32(
        [
            [0.4122214708, 0.5363325363, 0.0514459929],
            [0.2119034982, 0.6806995451, 0.1073969566],
            [0.0883024619, 0.2817188376, 0.6299787005],
        ]
    )
    m2 = np.float32(
        [
            [0.2104542553, 0.793617785, -0.0040720468],
            [1.9779984951, -2.428592205, 0.4505937099],
            [0.0259040371, 0.7827717662, -0.808675766],
        ]
    )
    return cv.transform(np.cbrt(np.maximum(cv.transform(linear, m1), 0)), m2)


def from_lab(lab, *, clip=True):
    m1 = np.float32(
        [
            [1, 0.3963377774, 0.2158037573],
            [1, -0.1055613458, -0.0638541728],
            [1, -0.0894841775, -1.291485548],
        ]
    )
    m2 = np.float32(
        [
            [4.0767416621, -3.3077115913, 0.2309699292],
            [-1.2684380046, 2.6097574011, -0.3413193965],
            [-0.0041960863, -0.7034186147, 1.707614701],
        ]
    )
    data = cv.transform(cv.transform(lab, m1) ** 3, m2)
    return clamp(data) if clip else data
