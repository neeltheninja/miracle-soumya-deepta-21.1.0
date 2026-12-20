"""Precision keyframes and references. Native PNG verification, separate keep/need regions."""

from __future__ import annotations

import math
import os
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from .common import (
    Refuse,
    arg_json,
    aspect_ok,
    clamp,
    ensure_output,
    gray,
    load,
    load_rgb,
    png,
    require,
    resize,
    save,
    sha,
    u8,
)
from .fields import matte_image, refine
from .motion import apply_fit, fit
from .optics import mix, retinex
from .seam import detect, distance, match_grade
from .surfaces import quad
from .transfer import SRGB, decode, encode


def _norm_box(b, w, h):
    require(
        len(b) == 4 and 0 <= b[0] < b[2] <= 1 and 0 <= b[1] < b[3] <= 1,
        "Use normalized corners x0,y0,x1,y1",
    )
    x, y, a, d = [round(z * s) for z, s in zip(b, (w, h, w, h))]
    require(a > x and d > y, "Box too small")
    return x, y, a, d


def sketch(a):
    rgb = load_rgb(a.src)
    h, w = rgb.shape[:2]
    im = Image.fromarray(rgb)
    require(bool(a.sketch_spec) == bool(a.sketch_out), "Provide both --sketch-spec and --sketch-out")
    if a.sketch_out:
        marks = arg_json(a.sketch_spec)
        marks = marks if isinstance(marks, list) else [marks]
        colours = {
            "blue": "#2277ff",
            "red": "#ff3333",
            "cyan": "#28eeed",
            "green": "#13cc66",
            "yellow": "#ffda20",
        }
        canvas = im.copy()
        d = ImageDraw.Draw(canvas)
        lw = max(2, round(min(w, h) * 0.005))
        for mark in marks:
            kind = mark["type"]
            c = colours[mark.get("color", "red")]
            if kind == "arrow":
                pts = [mark[k] for k in ("from", "to")]
                require(all(0 <= x <= 1 and 0 <= y <= 1 for x, y in pts), "Arrow outside image")
                p, q = [(x * w, y * h) for x, y in pts]
                ang = math.atan2(q[1] - p[1], q[0] - p[0])
                d.line([p, q], c, lw)
                d.polygon(
                    [q]
                    + [
                        (q[0] - lw * 5 * math.cos(ang + r), q[1] - lw * 5 * math.sin(ang + r))
                        for r in (-0.5, 0.5)
                    ],
                    fill=c,
                )
            elif kind in ("box", "circle", "dashed_circle"):
                r = _norm_box(mark["box"], w, h)
                if kind == "dashed_circle":
                    for start in range(0, 360, 20):
                        d.arc(r, start, start + 12, fill=c, width=lw)
                else:
                    (d.rectangle if kind == "box" else d.ellipse)(r, outline=c, width=lw)
            else:
                raise Refuse("Unknown mark")
        canvas.save(ensure_output(a.sketch_out, a.src), quality=95)
    if a.coords_out:
        grid = im.copy()
        d = ImageDraw.Draw(grid)
        for i in range(1, 20):
            x, y = round(w * i / 20), round(h * i / 20)
            d.line([(x, 0), (x, h)], fill="#29eeef")
            d.line([(0, y), (w, y)], fill="#29eeef")
            if i % 2 == 0:
                d.text((x + 2, 3), f"{5 * i}%", fill="yellow")
                d.text((3, y + 2), f"{5 * i}%", fill="yellow")
        grid.save(ensure_output(a.coords_out, a.src), quality=92)

    def measure(b):
        x, y, r, t = _norm_box(b, w, h)
        sample = rgb[y:t, x:r]
        median = np.median(sample.reshape(-1, 3), axis=0)
        v = sample.astype("f") / 255
        lab = cv.cvtColor(v, cv.COLOR_RGB2LAB)
        return dict(
            hex="#%02X%02X%02X" % tuple(map(round, median)),
            lab=np.median(lab.reshape(-1, 3), axis=0).round(2).tolist(),
            box=b,
        )

    zones = {
        f"{row}_{side}": measure([x, y, x + 0.09, y + 0.09])
        for row, y in [("top", 0.06), ("mid", 0.45), ("bot", 0.84)]
        for side, x in [("left", 0.05), ("right", 0.86)]
    }
    if a.measure:
        zones.update({k: measure(v) for k, v in arg_json(a.measure).items()})
    return save(
        a.out,
        dict(
            width=w,
            height=h,
            sharpness=round(float(cv.Laplacian(gray(rgb), cv.CV_32F).var()), 3),
            anchor_zones=zones,
            source_sha256=sha(a.src),
        ),
    )


def isolate(a):
    ensure_output(a.out_rgba, a.src)
    im = ImageOps.exif_transpose(Image.open(a.src)).convert("RGBA")
    if a.mode == "crop_box":
        require(a.box, "Specify --box normalized corners")
        im = im.crop(_norm_box(list(map(float, a.box.split(","))), *im.size))
    rgba = np.array(im)
    rgb = rgba[..., :3]
    alpha = rgba[..., 3]
    h, w = alpha.shape
    border = np.concatenate((rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1])).astype("f")
    mode = a.mode
    if mode == "auto":
        if alpha.min() < 250:
            mode = "scrub_rgba"
        elif border.std(axis=0).mean() < 8:
            mode = "flat_lay"
        else:
            return dict(
                status="HOLD",
                issues=["NEEDS_NB3_SEGMENTATION"],
                reason="Heterogeneous backdrop; supply an isolated cutout with a genuine alpha channel.",
            )
    if mode == "scrub_rgba":
        require(
            alpha.min() < 250 and 0 <= a.alpha_thresh < 255,
            "Missing transparency or invalid alpha threshold",
        )
        alpha = np.maximum(alpha.astype(int) - a.alpha_thresh, 0) / (255 - a.alpha_thresh)
        core = np.where(alpha > 0.03)
        require(len(core[0]), "Empty cutout")
        if not a.keep_position:
            yl, xl = core
            sl = np.s_[
                max(0, yl.min() - 8) : min(h, yl.max() + 9), max(0, xl.min() - 8) : min(w, xl.max() + 9)
            ]
            rgb, alpha = rgb[sl], alpha[sl]
    elif mode == "flat_lay":
        bg = np.linalg.norm(rgb.astype("f") - np.median(border, axis=0), axis=2) < a.t
        _, lab = cv.connectedComponents(bg.astype("uint8"), connectivity=4)
        ids = np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]])
        mask = ~np.isin(lab, ids[ids > 0])
        require(mask.any() and not mask.all(), "No separable foreground")
        alpha = cv.GaussianBlur(mask.astype("f"), (3, 3), 0.55)
    else:
        alpha = alpha.astype("f") / 255
    obj = Image.fromarray(np.dstack([rgb, u8(alpha)]))
    w, h = obj.size
    if a.match_aspect:
        require(not a.keep_position, "A position-based occluder cannot be padded")
        val = a.match_aspect.replace(":", "x")
        ar = float(val) if "x" not in val else float(val.split("x")[0]) / float(val.split("x")[1])
        require(0.1 < ar < 10, "Implausible aspect")
        canvas = Image.new("RGBA", (max(w, round(h * ar)), max(h, round(w / ar))))
        canvas.paste(obj, ((canvas.width - w) // 2, (canvas.height - h) // 2))
        obj = canvas
    png(a.out_rgba, np.asarray(obj))
    if a.preview_jpg:
        bg = Image.new("RGB", obj.size, "#776F6B")
        bg.paste(obj, mask=obj.getchannel("A"))
        bg.save(a.preview_jpg, quality=95)
    return dict(
        status="REVIEW",
        size=obj.size,
        mode=mode,
        output=a.out_rgba,
        opaque_pct=round(float((alpha >= 0.98).mean()) * 100, 3),
    )


def eligibility(cfg, w, h):
    allowed = np.ones((h, w), "f")
    if cfg.get("allow_boxes"):
        allowed.fill(0)
        for b in cfg["allow_boxes"]:
            x, y, r, t = _norm_box(b, w, h)
            allowed[y:t, x:r] = 1
    if cfg.get("edit_mask"):
        allowed *= matte_image(cfg["edit_mask"], w, h)
    for b in cfg.get("protect_boxes", []):
        x, y, r, t = _norm_box(b, w, h)
        allowed[y:t, x:r] = 0
    for p in cfg.get("protect_quads", []):
        q = quad(np.asarray(p) * [w, h])
        cv.fillConvexPoly(allowed, q.astype("i"), 0)
    if cfg.get("protect_mask"):
        allowed *= 1 - matte_image(cfg["protect_mask"], w, h)
    return allowed


def shield(path, base):
    h, w = base.shape[:2]
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGBA")
    rgb = resize(np.asarray(im)[..., :3], w, h)
    matte = matte_image(path, w, h, channel="alpha")
    require(
        matte.min() < 0.04 and (matte > 0.7).sum() > 32, "Occluder needs real alpha and opaque samples"
    )
    solid = matte > 0.90
    size = int(solid.sum())
    require(size > 20, "Not enough opaque occluder pixels")

    # Ignore the backdrop, including black RGB data behind transparent pixels.
    def score(col, alpha):
        sel = alpha > 0.90
        if sel.sum() < size * 0.7:
            return 1e6
        return float(cv.absdiff(col, base)[sel].mean())

    before = score(rgb, matte)
    method = "native"
    err = before
    if before > 1:
        from .motion import feature_fit, plausible

        M, cnt = feature_fit(gray(rgb), gray(base), solid, minimum=10)
        if plausible(M, w, h, 0.06):
            candidate = apply_fit(matte, M, alpha=True)
            mae = score(apply_fit(rgb, M), candidate)
            if mae < before:
                matte, err, method = candidate, mae, f"features:{cnt}"
    require(
        err < 20,
        "Occluder registration failed. Supply a corrected RGBA cutout instead of dropping protection.",
    )
    return matte, dict(method=method, mae=round(err, 3), ok=True)


def _max(a, b, region):
    if not region.any():
        return None
    return int(cv.absdiff(a, b)[region].max())


def _save_result(a, base, pixels, alpha, report, occ=None):
    h, w = base.shape[:2]
    problems = report.setdefault("issues", [])
    path = ensure_output(a.output, a.edited, a.base, a.original)
    png(path, pixels)
    decoded = load_rgb(path)
    if a.roi_meta and path.stat().st_size > 14_500_000:
        problems.append("PNG_SIZE_CAP")
    mask = alpha > 0
    diff = cv.absdiff(base, decoded)
    n = int(np.count_nonzero(diff.max(axis=2) > 1))
    if n == 0 and not a.allow_identical:
        problems.append("NO_CHANGE")
    if a.mode != "global":
        report["outside_max_diff"] = _max(base, decoded, ~mask)
        if report["outside_max_diff"] != 0:
            problems.append("NO_OUTSIDE_CONTROL" if mask.all() else "PIXEL_LEAK")
        if occ is not None:
            report["occluder_solid_max_diff"] = _max(base, decoded, occ >= 0.98)
            if report["occluder_solid_max_diff"] != 0:
                problems.append("OCCLUDER_LEAK_OR_NO_CORE")
    if a.original:
        original = load_rgb(a.original)
        require(original.shape == base.shape, "Original canvas size changed")
        if a.prev_mask:
            mask = mask | (matte_image(a.prev_mask, w, h) > 0)
        report["cumulative_outside_max_diff"] = _max(original, decoded, ~mask)
        if report["cumulative_outside_max_diff"] != 0:
            problems.append("CHECK_PREVIOUS_SUPPORT")
    if a.mask_out:
        png(a.mask_out, mask.astype("uint8") * 255)
    if a.zoom:
        ys, xs = np.where(diff.max(axis=2) > 2)
        y, x = (int(np.median(ys)), int(np.median(xs))) if xs.size else (h // 2, w // 2)
        sl = np.s_[max(0, y - 300) : y + 300, max(0, x - 420) : x + 420]
        Image.fromarray(np.hstack((base[sl], decoded[sl]))).save(a.zoom, quality=97)
    if a.heatmap:
        png(a.heatmap, np.clip(diff.astype("i") * 8, 0, 255).astype("uint8"))
    report.update(
        status="HOLD" if problems else "REVIEW",
        file=os.path.relpath(path, Path(a.report).resolve().parent) if a.report else str(path),
        sha256=sha(path),
        base_sha256=sha(a.base),
        changed_pixels=n,
        dimensions=[w, h],
        size_bytes=path.stat().st_size,
    )
    return save(a.report, report)


def lock(a):
    from .checked import governed

    require(
        a.precision or not governed(),
        "Operator mode requires --precision with actual root and review assets",
    )
    if a.precision:
        from .precision import snap

        return snap(a)
    require(
        a.edited
        and not (a.parent or a.lead or a.focus_mask or a.need_mask or a.recipe or a.frame is not None),
        "Use --precision for measured anchors or supply --edited for legacy lock",
    )
    ensure_output(a.output, a.edited, a.base, a.original, a.roi_meta, a.edit_mask, a.occluder_matte)
    raw = load_rgb(a.edited)
    rh, rw = raw.shape[:2]
    meta = load(a.roi_meta) if a.roi_meta else None
    if not a.base:
        require(
            meta and not (a.edit_mask or a.occluder_matte or a.retinex_detail or a.protect_mask),
            "Aspect-only mode needs --roi-meta, no region controls",
        )
        w, h = meta["packed_dims"]
        p = ImageOps.fit(Image.fromarray(raw), (w, h), method=Image.Resampling.LANCZOS)
        png(a.output, np.asarray(p))
        size = Path(a.output).stat().st_size
        require(size <= 14_500_000, "PNG too large for guide; use a smaller working resolution")
        return save(
            a.report,
            dict(
                file=str(Path(a.output).resolve()),
                status="REVIEW",
                mode="aspect_only",
                pixel_check=False,
                sha256=sha(a.output),
                size_bytes=size,
            ),
        )
    base = load_rgb(a.base)
    h, w = base.shape[:2]
    cfg = load(a.config) if a.config else {}
    if meta:
        require(
            [w, h] == meta["packed_dims"],
            "Base must be a frame of this packed clip; no silent stretching",
        )
    if a.edit_mask:
        cfg["edit_mask"] = a.edit_mask
    if a.protect_mask:
        cfg["protect_mask"] = a.protect_mask
    if a.occluder_matte:
        cfg["occluder_matte"] = a.occluder_matte
    require(aspect_ok((rw, rh), (w, h)), "Aspect mismatch: reframe anchor at its correct aspect")
    raw = resize(raw, w, h)
    permit = eligibility(cfg, w, h)
    occ = None
    effect = matte_image(a.effect_mask, w, h) if a.effect_mask else None
    report = dict(
        mode=a.mode, issues=[], explicit_scope=bool(cfg.get("edit_mask") or cfg.get("allow_boxes"))
    )
    if cfg.get("occluder_matte"):
        occ, report["occluder_align"] = shield(cfg["occluder_matte"], base)
        m = refine(gray(base).astype("f") / 255, occ, 0.38)
        m[occ >= 0.98] = 1
        permit *= 1 - m
    if a.mode == "global":
        require(permit.min() == 1 and not a.effect_mask, "Use local mode for restricted changes")
        result = (
            raw
            if not a.retinex_detail
            else u8(encode(retinex(decode(base / 255.0, SRGB), decode(raw / 255.0, SRGB), 0.45), SRGB))
        )
        return _save_result(a, base, result, permit, report)
    regmask = permit < 0.01 if (permit < 0.01).mean() > 0.18 else None
    M, reg = fit(base, raw, mask=regmask)
    report["registration"] = reg
    if not reg["ok"]:
        return save(
            a.report,
            dict(status="HOLD", registration=reg, issues=["UNSTABLE_REGISTRATION"], mode=a.mode),
        )
    orig = base.astype("f") / 255
    edit = apply_fit(raw, M).astype("f") / 255
    if cfg.get("shade_match", True) and a.mode != "lighting":
        offset = match_grade(orig, edit, regmask, 5)
        edit = clamp(edit + offset)
        report["shade_offset"] = offset.tolist()
    if a.mode == "quad":

        def polygon(key):
            v = quad(np.asarray(cfg[key]) * [w, h])
            out = np.zeros((h, w), "uint8")
            cv.fillConvexPoly(out, np.rint(v).astype("i"), 255)
            return out > 0

        inner = polygon("inner_quad")
        outer = polygon("outer_quad")
        require(not (inner & ~outer).any(), "Screen quads are not nested")
        a_in = distance(~outer)
        a_out = distance(inner)
        alpha = permit * clamp(a_in / np.maximum(a_in + a_out, 1e-6))
    else:
        alpha, meter = detect(
            orig,
            edit,
            mode=a.mode,
            allowed=permit,
            effects=effect,
            mirror=a.mirror_reach,
            threshold=cfg.get("change_thr"),
            minimum=int(cfg.get("min_island_px", 6)),
            push=cfg.get("push", 5),
            feather=cfg.get("feather_px", 18),
            still=True,
        )
        report["support"] = meter
        if meter["coverage"] > 0.84 and not report["explicit_scope"]:
            report["issues"].append("WIDESPREAD_DRIFT")
    if a.retinex_detail:
        require(
            a.mode in ("surface", "lighting"), "Never transfer original detail onto a new silhouette"
        )
    s = decode(orig, SRGB)
    e = decode(edit, SRGB)
    if a.retinex_detail:
        e = retinex(s, e, 0.6, albedo=a.mode == "surface")
    alpha[alpha < 0.001] = 0
    result = u8(encode(mix(s, e, alpha), SRGB))
    result[alpha == 0] = base[alpha == 0]
    if effect is not None and not (cv.absdiff(base, result)[effect > 0.1] > 2).any():
        report["issues"].append("MISSING_SECONDARY_EFFECT")
    return _save_result(a, base, result, alpha, report, occ)


def fuse(a):
    base = load_rgb(a.base)
    dest = base.copy()
    covered = np.zeros(base.shape[:2], bool)
    h, w = covered.shape
    require(len(a.edits) >= 2, "At least two disjoint edits are required")
    require(not a.masks or len(a.edits) == len(a.masks), "Supply one support per image")
    ensure_output(a.output, a.base, *a.edits)
    for i, p in enumerate(a.edits):
        x = load_rgb(p)
        require(x.shape == base.shape, "Lock each still first at exact base dimensions")
        diff = cv.absdiff(x, base).max(axis=2)
        support = diff > 0
        if a.masks:
            allowed = matte_image(a.masks[i], w, h) > 0
            require(not (support & ~allowed).any(), "Unlocked change outside layer; lock first")
        require(support.any(), "Empty layer")
        require(
            not (covered & support).any(),
            "Overlapping edits: stage the next edit onto the first approved still",
        )
        dest[support] = x[support]
        covered |= support
    png(a.output, dest)
    if a.mask_out:
        png(a.mask_out, covered.astype("uint8") * 255)
    return save(
        a.report,
        dict(
            status="REVIEW",
            file=str(Path(a.output).resolve()),
            sha256=sha(a.output),
            base_sha256=sha(a.base),
            inputs=len(a.edits),
            outside_max_diff=_max(load_rgb(a.output), base, ~covered),
        ),
    )
