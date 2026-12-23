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
    elif kind == "bezier":
        require(
            values.ndim == 2
            and values.shape[1] == 2
            and len(values) >= 4
            and (len(values) - 1) % 3 == 0,
            "Cubic path: start then groups of 2 controls and an end",
        )
        pieces = []
        for j in range(0, len(values) - 1, 3):
            a, b, c, d = values[j : j + 4] * [w, h]
            length = sum(np.linalg.norm(y - x) for x, y in [(a, b), (b, c), (c, d)])
            t = np.linspace(0, 1, int(np.clip(np.ceil(length / 2), 8, 512)))[:, None]
            u = 1 - t
            pieces.append(a * u**3 + 3 * b * u * u * t + 3 * c * u * t * t + d * t**3)
        poly = np.rint(np.vstack(pieces) * 16).astype("int32")
        cv.fillPoly(result, [poly], 255, cv.LINE_AA, shift=4)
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


def projection(a):
    from pathlib import Path

    from .common import box, png
    from .fields import field
    from .integrity import check_scope, native_file

    require(a.roi_meta and not a.spec, "Use an existing mask + ROI metadata or a new region spec")
    meta = load(a.roi_meta)
    m = ready(inspect_media(a.source, hash_file=True))
    require(m["sha256"] == meta["shot_sha256"], "Mask projection needs the exact prepared native shot")
    native_file(a.project_mask, m, "scope" if a.binary else "coverage")
    w, h = meta["packed_dims"]
    out = Path(a.output)
    out.mkdir(parents=True, exist_ok=True)
    records = {}
    wanted = {v["shot_frame"]: v for v in meta["heroes"].values()}
    for i, plane in enumerate(field(a.project_mask, m)):
        if i not in wanted:
            continue
        hero = wanted[i]
        j = hero["roi_frame"]
        require(i == j + meta["active_span"][0], "Clock mismatch")
        r = meta["roi_path"][j] if "roi_path" in meta else meta["roi"]
        x, y, rw, rh = box(r, m["width"], m["height"])
        patch = plane[y : y + rh, x : x + rw]
        projected = cv.resize(patch, (w, h), interpolation=cv.INTER_AREA if w <= rw else cv.INTER_LINEAR)
        if a.binary:
            check_scope(plane)
            # No new authority from partial resampling cells.
            projected = (projected >= 0.999999).astype("f")
            check_scope(projected)
        dest = out / f"f{j:06d}.png"
        ensure_output(dest, a.source, a.roi_meta, a.project_mask)
        png(dest, u8(projected))
        records[str(j)] = dict(png=str(dest), sha256=sha(dest), shot_frame=i, roi=r, root=hero["sha256"])
    require(records and len(records) == len(meta["heroes"]), "Missing or duplicate projected anchor")
    return save(
        a.report,
        dict(
            status="REVIEW",
            packed_sha256=meta["packed_sha256"],
            input_sha256=sha(a.project_mask),
            frames=records,
        ),
    )


def derive_from_target(a):
    from pathlib import Path

    from .fields import field
    from .integrity import check_scope, native_file

    m = ready(inspect_media(a.source, hash_file=True))
    n, w, h = m["count"], m["width"], m["height"]
    from .deliver import conform_matte

    Path(a.output).mkdir(parents=True, exist_ok=True)
    a.from_target, _ = conform_matte(a.from_target, m, Path(a.output) / "target_native.npy")
    if a.protect_mask:
        a.protect_mask, _ = conform_matte(a.protect_mask, m, Path(a.output) / "protect_native.npy", role="protect", soft=True)
    require(
        4 <= a.margin_px <= 256 and 0 <= a.focus_px <= a.margin_px and 0 <= a.erode_px <= 64,
        "Invalid margin/erode",
    )
    k_scope = cv.getStructuringElement(cv.MORPH_ELLIPSE, (2 * a.margin_px + 1, 2 * a.margin_px + 1))
    k_focus = (
        cv.getStructuringElement(cv.MORPH_ELLIPSE, (2 * a.focus_px + 1, 2 * a.focus_px + 1))
        if a.focus_px
        else None
    )
    k_need = (
        cv.getStructuringElement(cv.MORPH_ELLIPSE, (2 * a.erode_px + 1, 2 * a.erode_px + 1))
        if a.erode_px
        else None
    )

    out_dir = Path(a.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    scope_p = ensure_output(out_dir / "scope.npy", a.source, a.from_target, a.protect_mask)
    need_p = ensure_output(out_dir / "need.npy", a.source, a.from_target, a.protect_mask)
    focus_p = ensure_output(out_dir / "focus.npy", a.source, a.from_target, a.protect_mask)

    with atomic(scope_p) as ts, atomic(need_p) as tn, atomic(focus_p) as tf:
        sm = np.lib.format.open_memmap(ts, mode="w+", dtype="uint8", shape=(n, h, w))
        nm = np.lib.format.open_memmap(tn, mode="w+", dtype="uint8", shape=(n, h, w))
        fm = np.lib.format.open_memmap(tf, mode="w+", dtype="uint8", shape=(n, h, w))
        visible = []
        occluded = []
        for i, (tgt, guard) in enumerate(
            zip(field(a.from_target, m), field(a.protect_mask, m), strict=True)
        ):
            raw = (tgt > 0.1).astype("uint8")
            sc = cv.dilate(raw, k_scope) if raw.any() else raw
            if sc.all():
                sc[[0, -1], :] = 0
                sc[:, [0, -1]] = 0
            fc = (cv.dilate(raw, k_focus) if k_focus is not None else raw) & sc
            nd = (cv.erode(raw, k_need) if k_need is not None else raw) & fc
            if raw.any() and not nd.any():
                nd = raw & fc
            if guard is not None:
                clear = (guard < 0.98).astype("uint8")
                nd_vis = nd & clear
                if nd.any() and nd_vis.sum() < 16:
                    occluded.append(i)
                nd = nd_vis
                fc = fc & clear
            check_scope(sc.astype("f"))
            sm[i] = sc * 255
            nm[i] = nd * 255
            fm[i] = fc * 255
            if nd.any():
                visible.append(i)
        sm.flush()
        nm.flush()
        fm.flush()
        del sm, nm, fm
    require(visible, "Derived target had no unoccluded visible frames")
    return save(
        a.report,
        dict(
            status="REVIEW",
            source_sha256=m["sha256"],
            scope=str(scope_p),
            scope_sha256=sha(scope_p),
            need=str(need_p),
            need_sha256=sha(need_p),
            focus=str(focus_p),
            focus_sha256=sha(focus_p),
            visible_spans=spans(visible),
            occluded_frames=occluded,
        ),
    )


def regions(a):
    if getattr(a, "from_target", None):
        require(not (a.spec or a.project_mask), "Use --from-target alone (no --spec or --project-mask)")
        return derive_from_target(a)
    if a.project_mask:
        require(not a.snap_radius and not a.scope_mask, "Project separately from edge refinement")
        return projection(a)
    require(a.spec and not a.roi_meta, "Supply --spec or project an existing mask")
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

    snap_stats = {}
    guidance = None
    if a.snap_radius:
        from .edgefit import snap_edge
        from .fields import matte_image
        from .integrity import check_scope, native_file

        require(
            not temporal and not a.binary and a.scope_mask,
            "Edge snap is an opaque still seed only; supply a fixed native binary scope",
        )
        require(0 <= a.reference_frame < n, "Bad edge reference frame")
        require(
            not any(r.get("feather_px") for r, _, _, _ in records),
            "Do not fit a silhouette on soft optics",
        )
        native_file(a.scope_mask, m, "scope")
        fence = matte_image(a.scope_mask, w, h)
        check_scope(fence)
        guidance = Color.of(m).rgb(
            next(frames(a.source, m, start=a.reference_frame, stop=a.reference_frame + 1))
        )
    else:
        require(not a.scope_mask, "On regions, --scope-mask is for edge fitting only")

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
        if guidance is not None:
            alpha, metrics = snap_edge(guidance, alpha, a.snap_radius, fence, feather=a.edge_width)
            snap_stats.update(metrics)
        if a.binary:
            return (alpha >= 0.5).astype("f")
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
            edge_measurement=snap_stats,
            reference_frame=a.reference_frame if a.snap_radius else None,
            output=str(out),
            source_sha256=m["sha256"],
            sha256=sha(out),
        ),
    )
