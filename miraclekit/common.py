"""Shared helpers. Never evaluate text from a run as a command."""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import subprocess as sp
import tempfile
from fractions import Fraction
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageOps


class Refuse(ValueError):
    """A bad input must not silently change the requested edit."""


def require(condition, why):
    if not condition:
        raise Refuse(why)


def sha(p):
    with open(p, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _json(obj):
    if isinstance(obj, np.generic):
        return obj.item()
    if isinstance(obj, (Path, Fraction)):
        return str(obj)
    if isinstance(obj, np.ndarray) and obj.size <= 256:
        return obj.tolist()
    raise TypeError(type(obj).__name__)


def dumps(obj):
    return json.dumps(obj, default=_json, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def arg_json(s):
    return json.loads(s) if str(s).lstrip().startswith(("{", "[")) else load(s)


def ensure_output(out, *inputs):
    dest = Path(out).resolve()
    require(
        all(dest != Path(x).resolve() for x in inputs if x), f"Output would overwrite an input: {out}"
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    return dest


@contextlib.contextmanager
def atomic(out):
    """Write on the same filesystem, ignore partial data after an exception."""
    p = ensure_output(out)
    fd, tmp = tempfile.mkstemp(prefix=".partial-", suffix=p.suffix, dir=p.parent)
    os.close(fd)
    t = Path(tmp)
    try:
        yield t
        require(t.exists() and t.stat().st_size > 0, "Missing or empty output")
        os.replace(t, p)
    finally:
        t.unlink(missing_ok=True)


def save(p, obj):
    if p:
        with atomic(p) as tmp:
            tmp.write_text(dumps(obj) + "\n", encoding="utf-8")
    return obj


def ff(*args):
    return [
        os.getenv("MIRACLE_FFMPEG", "ffmpeg"),
        "-hide_banner",
        "-nostdin",
        "-v",
        "error",
        "-y",
        "-filter_threads",
        "2",
        "-filter_complex_threads",
        "2",
        *map(str, args),
    ]


def run(*args):
    sp.run(ff("-stats", *args), check=True)


def probe_json(path, *args):
    require(Path(path).is_file(), f"Not a local file: {path}")
    return json.loads(
        sp.check_output(
            [
                os.getenv("MIRACLE_FFPROBE", "ffprobe"),
                "-v",
                "error",
                "-of",
                "json",
                *map(str, args),
                str(Path(path).resolve()),
            ]
        )
    )


def rat(x):
    try:
        return Fraction(str(x))
    except (ValueError, ZeroDivisionError):
        return Fraction(0)


def ratio(x):
    f = rat(str(x).replace(":", "/"))
    require(f > 0, f"Invalid rate or aspect: {x}")
    return f


def even(x):
    return max(2, int(round(x / 2)) * 2)


def clamp(v):
    return np.clip(v, 0.0, 1.0)


def u8(f):
    return np.rint(clamp(f) * 255).astype("uint8")


def smooth(t):
    v = clamp(t)
    return v * v * (3 - 2 * v)


def gray(img):
    return cv.cvtColor(np.ascontiguousarray(img), cv.COLOR_RGB2GRAY)


def aspect_ok(src_size, dest_size, tol=0.01):
    sw, sh = src_size
    dw, dh = dest_size
    return min(sw, sh, dw, dh) > 0 and abs(sw * dh / (sh * dw) - 1.0) <= tol + 1e-10


def resize(arr, w, h, *, matte=False, allow=False):
    oh, ow = arr.shape[:2]
    if (ow, oh) == (w, h):
        return arr
    require(
        allow or aspect_ok((ow, oh), (w, h)),
        f"Aspect mismatch {ow}x{oh} -> {w}x{h}. Align or crop explicitly.",
    )
    mode = cv.INTER_AREA if ow > w and oh > h else (cv.INTER_LINEAR if matte else cv.INTER_CUBIC)
    return cv.resize(arr, (w, h), interpolation=mode)


def load_rgb(path):
    with Image.open(path) as im:
        return np.asarray(ImageOps.exif_transpose(im).convert("RGB")).copy()


def png(path, array):
    require(str(path).lower().endswith(".png"), "Use a lossless PNG path for this output")
    with atomic(path) as out:
        Image.fromarray(array).save(out, format="PNG", compress_level=3)


def box(values, w, h):
    if isinstance(values, str):
        values = [int(v) for v in values.split(",")]
    require(
        len(values) == 4 and all(isinstance(v, int) for v in values),
        "ROI is x,y,width,height in integer pixels",
    )
    x, y, rw, rh = values
    require(
        0 <= x < x + rw <= w and 0 <= y < y + rh <= h and not any(i % 2 for i in values),
        "Use even in-frame 4:2:0 coordinates",
    )
    return x, y, rw, rh


def ids(spec, n):
    """Comma separated 0-based indices or inclusive ranges. No implicit clamping."""
    found = set()
    for token in (str(spec or "")).split(","):
        if not token.strip():
            continue
        items = token.split("-")
        lo, hi = int(items[0]), int(items[-1])
        require(len(items) <= 2 and 0 <= lo <= hi < n, f"Bad frame range {token}; expected 0..{n - 1}")
        found.update(range(lo, hi + 1))
    return sorted(found)


def spans(indices):
    seg = []
    for i in sorted(set(indices)):
        if seg and seg[-1][1] == i:
            seg[-1][1] += 1
        else:
            seg.append([i, i + 1])
    return seg


def describe_target(d):
    if not d:
        return None
    return {k: d[k] for k in ("target", "change", "preserve", "hard_intervals") if k in d}


def finite(a, name="tensor"):
    require(np.isfinite(a).all(), f"{name} contains NaNs or infinities")
    return a


def decimal_seconds(x):
    require(math.isfinite(float(x)), "Non-finite time")
    return f"{float(x):.9f}"
