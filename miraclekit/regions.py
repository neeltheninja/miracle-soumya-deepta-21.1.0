"""Author independent intent regions. Shapes may have soft edges, sparse keys and gaps.

Coordinates are pixel-edge fractions of the source frame, not a screenshot.
They describe approvals and measurements, not an automatic segmentation result.
"""

from __future__ import annotations

import cv2 as cv
import numpy as np
from PIL import Image

from .common import Refuse, atomic, clamp, ensure_output, ids, load, require, save, sha, spans, u8
from .media import frames, inspect_media, ready
from .surfaces import interpolate, read_keys
from .transfer import Color


def paint(region, shape, keys, index):
    h, w = shape
    values = interpolate(keys, index)
    kind = region["kind"]
    opacity = float(region.get("opacity", 1))
    fade = float(region.get("feather_px", 0))
    require(0 <= opacity <= 1 and 0 <= fade <= 256, "Bad feather/opacity")
    require(((values >= 0) & (values <= 1)).all(), "Use normalized positions in [0,1]")
    result = np.zeros((h, w), "uint8")
    if kind in ("box", "ellipse"):
        require(
            values.shape == (4,) and values[2] > values[0] and values[3] > values[1],
            "Expected [left, top, right, bottom]",
        )
        x0, y0, x1, y1 = np.rint(values * [w, h, w, h]).astype(int)
        require(x1 > x0 and y1 > y0, "Empty region")
        if kind == "box":
            result[y0:y1, x0:x1] = 255
        else:
            cv.ellipse(
                result,
                ((int(x0) + int(x1)) // 2, (int(y0) + int(y1)) // 2),
                (int(x1 - x0) // 2, int(y1 - y0) // 2),
                0,
                0,
                360,
                255,
                -1,
                cv.LINE_AA,
            )
    elif kind == "poly":
        require(
            values.ndim == 2 and values.shape[1] == 2 and values.shape[0] >= 3,
            "Polygon needs at least three [x,y] positions",
        )
        cv.fillPoly(result, [np.rint(values * [w, h]).astype("int32")], 255, cv.LINE_AA)
    else:
        raise Refuse("Unknown region kind")
    alpha = result.astype("f") / 255
    if fade:
        # Fade *inside* the authored boundary only.
        dist = cv.distanceTransform((result > 0).astype("uint8"), cv.DIST_L2, 5)
        alpha *= 0.5 - 0.5 * np.cos(np.pi * clamp((dist - 0.5) / fade))
    return alpha * opacity


def regions(a):
    spec = load(a.spec)
    m = ready(inspect_media(a.source, hash_file=True))
    n = m["count"]
    w, h = m["width"], m["height"]
    if "source_sha256" in spec:
        require(spec["source_sha256"] == m["sha256"], "Shape file is for another video")
    if "frames" in spec:
        require(spec["frames"] == n, "Region timing mismatch")
    require(spec.get("regions") and isinstance(spec["regions"], list), "Supply at least one region")
    out = ensure_output(a.output, a.spec, a.source)
    require(out.suffix.lower() in (".npy", ".png"), "Use .npy for motion or .png for a static mask")
    temporal = out.suffix.lower() == ".npy"
    records = []
    active = []
    peak = 0
    for r in spec["regions"]:
        ks = read_keys(r["keys"], n)
        s, e = r.get("span", [0, n])
        require(0 <= s < e <= n, "Use a half-open span [start,stop]")
        require(s <= min(ks) <= max(ks) < e, "A key falls outside the visibility span")
        if not temporal:
            require(s == 0 and e == n and len(ks) == 1, "Moving or partial visibility requires .npy")
        require(r.get("op", "add") in ("add", "subtract", "intersect"), "Bad region boolean")
        records.append((r, ks, s, e))

    def plane(i):
        alpha = np.full((h, w), 1.0 if spec.get("base") == "white" else 0.0, "f")
        for r, ks, s, e in records:
            if s <= i < e:
                val = paint(r, (h, w), ks, i)
                op = r.get("op", "add")
                if op == "add":
                    np.maximum(alpha, val, out=alpha)
                elif op == "subtract":
                    alpha *= 1 - val
                else:
                    np.minimum(alpha, val, out=alpha)
        return alpha

    with atomic(out) as t:
        if temporal:
            target = np.lib.format.open_memmap(t, mode="w+", dtype="uint8", shape=(n, h, w))
            for i in range(n):
                target[i] = u8(plane(i))
                count = np.count_nonzero(target[i])
                peak = max(peak, int(count))
                if count:
                    active.append(i)
            target.flush()
            del target
        else:
            single = u8(plane(0))
            Image.fromarray(single).save(t)
            peak = int(np.count_nonzero(single))
            active = list(range(n)) if peak else []
        require(peak > 0, "Region has no visible coverage")
    if a.preview:
        ensure_output(a.preview, a.source, a.spec, a.output)
        where = ids(a.hard_frames, n) or sorted(
            set(np.linspace(0, n - 1, min(n, 6), dtype=int).tolist())
        )
        require(len(where) <= 16, "Keep the preview to 16 samples")
        strips = []
        cs = Color.of(m)
        for i, q in enumerate(frames(a.source, m)):
            if i not in where:
                continue
            rgb = cs.rgb(q)
            a0 = plane(i)
            accent = np.array([0.08, 0.9, 0.92], "f")
            color = u8(rgb * (1 - 0.36 * a0[..., None]) + 0.36 * a0[..., None] * accent)
            contours, _ = cv.findContours(
                (a0 > 0.5).astype("uint8"), cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE
            )
            cv.drawContours(color, contours, -1, (51, 248, 242), max(1, round(w / 800)))
            size = min(1, 640 / w, 420 / h)
            color = cv.resize(
                color, (max(1, round(w * size)), max(1, round(h * size))), interpolation=cv.INTER_AREA
            )
            cv.putText(
                color, f"f{i}", (10, 28), cv.FONT_HERSHEY_SIMPLEX, 0.74, (250, 250, 250), 2, cv.LINE_AA
            )
            strips.append(color)
        if len(strips) % 2 == 1:
            strips.append(np.zeros_like(strips[0]))
        Image.fromarray(
            np.vstack([np.hstack(strips[i : i + 2]) for i in range(0, len(strips), 2)])
        ).save(a.preview)
    return save(
        a.report,
        dict(
            status="REVIEW",
            active=spans(active),
            coverage_peak=peak / (w * h),
            output=str(out),
            source_sha256=m["sha256"],
            sha256=sha(out),
        ),
    )
