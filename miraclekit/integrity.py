"""Independent permission checks; never infer authority from a candidate or a diff."""

from __future__ import annotations

from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageOps

from .common import require, sha
from .fields import STILLS
from .media import inspect_media


def native_file(path, m, role):
    """No resampled hard masks. Video alpha belongs to the visibility field, not permission."""
    if not path:
        return
    p = Path(path)
    require(p.is_file(), f"Missing {role}: {path}")
    want = (m["height"], m["width"])
    n = m["count"]
    if p.suffix.lower() == ".npy":
        x = np.load(p, allow_pickle=False, mmap_mode="r")
        require(x.shape in (want, (n, *want)), f"{role}: native H,W or N,H,W required")
    elif p.suffix.lower() in STILLS:
        with Image.open(p) as im:
            require(
                ImageOps.exif_transpose(im).size == want[::-1], f"{role}: native dimensions required"
            )
            if role == "scope":
                require(
                    im.format in ("PNG", "TIFF", "BMP") and im.mode in ("L", "1", "I;16"),
                    "Scope is a binary single-channel lossless image or array. Put softness on coverage.",
                )
    else:
        require(
            role != "scope",
            "Use a separately approved binary NPY scope, never compressed video permissions",
        )
        md = inspect_media(p)
        require(
            (md["height"], md["width"]) == want
            and md["count"] == n
            and not md["is_vfr"]
            and not md["rotation"]
            and not md["pts0"]
            and abs(md["fps"] - m["fps"]) * m["duration"] < 0.05,
            f"{role}: native clock and dimensions required",
        )


def check_scope(fence):
    require(
        fence is not None and np.all((fence == 0) | (fence == 1)),
        "Scope must be binary, 0/1 float or bool or 0/255 uint8. Use a separate continuous coverage mask.",
    )
    require(
        not fence.all(), "No independent outside control on this frame: use Normal for full-frame change"
    )


def fingerprints(a, m):
    out = {}
    for k in (
        "scope_mask",
        "protect_mask",
        "focus_mask",
        "need_mask",
        "effect_mask",
        "mask",
        "coverage",
    ):
        path = getattr(a, k, None)
        if path:
            native_file(path, m, k.removesuffix("_mask"))
            out[k] = sha(path)
    return out


def chroma_support(allow, siting):
    """A changed chroma sample affects more than its nominal 2x2 block.

    Color.rgb interpolates at (x/2 + offx, y/2 + offy); off is zero
    for a cosited axis, -1/4 otherwise. Sample j can influence [2j-1,2j+1]
    or [2j-1,2j+2] respectively. Out-of-raster influences are irrelevant.
    """
    nx = 3 if siting in ("left", "topleft") else 4
    ny = 3 if siting == "topleft" else 4
    gate = cv.erode(
        allow.astype(np.uint8),
        np.ones((ny, nx), "uint8"),
        anchor=(1, 1),
        borderType=cv.BORDER_CONSTANT,
        borderValue=1,
    )
    return gate[::2, ::2] != 0


def island_check(region, delta, minimum, guard=None):
    """Check each declared visible sample cluster. Broad p90 alone misses detached details."""
    k, labels, stats, _ = cv.connectedComponentsWithStats(region.astype("uint8"), connectivity=8)
    count = np.bincount(labels[delta >= minimum], minlength=k)
    area = stats[1:, cv.CC_STAT_AREA]
    needed = np.maximum(1, np.ceil(0.10 * area))
    lost = np.flatnonzero(count[1:] < needed) + 1
    if guard is not None and len(lost):
        # Slivers left between crossing fingers are not a missing edit.
        beside = cv.dilate((guard > 0.02).astype("uint8"), np.ones((9, 9), "uint8")) > 0
        cut = np.bincount(labels[beside], minlength=k) > 0
        small = stats[:, cv.CC_STAT_AREA] < max(24, 0.03 * area.sum())
        lost = lost[~(cut & small)[lost]]
    return dict(components=int(k - 1), missed=len(lost), first_boxes=stats[lost[:8], :4].tolist())


def changes(rgb0, rgb1, threshold=3, minimum=2):
    v = cv.absdiff(rgb0, rgb1).max(axis=2)
    n, l, st, _ = cv.connectedComponentsWithStats((v >= threshold).astype("uint8"), connectivity=8)
    valid = np.flatnonzero(st[1:, 4] >= minimum) + 1
    top = sorted(valid, key=lambda i: -st[i, 4])[:24]
    totals = np.bincount(l.ravel(), weights=v.ravel(), minlength=n)
    return dict(
        count=len(valid),
        largest=[
            dict(
                xywh=st[i, :4].tolist(),
                pixels=int(st[i, 4]),
                mean_max_rgb=round(float(totals[i] / st[i, 4]), 2),
            )
            for i in top
        ],
    )
