"""Anchor snapback and chain integrity for both standalone stills and video guidance.

Origin = native source at THIS instant, parent = prior approved pass at this instant,
lead = creative identity guide, never the coordinate system. A REVIEW result is not approval.
"""

from __future__ import annotations

import os
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image

from .common import Refuse, aspect_ok, clamp, ensure_output, gray, load, load_rgb, require, save, sha, u8
from .corridor import boundary_report, corridor, guarded_pyramid, harmonize_boundary
from .fields import matte_image
from .grade import Stack
from .integrity import changes, check_scope, island_check, native_file
from .optics import mix, retinex
from .registration import collar, footprint, register, structural
from .seam import detect, distance
from .surfaces import quad
from .transfer import SRGB, decode, encode


def _write_debug(a, base, other):
    h, w = base.shape[:2]
    diff = cv.absdiff(base, other)
    ys, xs = np.where(diff.max(axis=2) > 2)
    y, x = (int(np.median(ys)), int(np.median(xs))) if xs.size else (h // 2, w // 2)
    sl = np.s_[max(0, y - 300) : y + 300, max(0, x - 420) : x + 420]
    Image.fromarray(np.hstack((base[sl], other[sl]))).save(a.zoom, quality=97)
    Image.fromarray(np.clip(diff.astype("i") * 8, 0, 255).astype("uint8")).save(
        a.heatmap, format="PNG", compress_level=3
    )


def _bbox_text(mask):
    ys, xs = np.where(mask)
    if not xs.size:
        return "none"
    return f"px=[{int(xs.min())},{int(ys.min())},{int(xs.max()) + 1},{int(ys.max()) + 1}] count={int(xs.size)}"


def read_guide(path):
    j = load(path)
    folder = Path(path).parent
    require(
        j.get("status") == "REVIEW" and not j.get("issues") and j.get("protocol") == "snap/2",
        "Guide must be a current precision receipt with no unresolved issues",
    )
    for k, digest in [
        ("file", "sha256"),
        ("support_file", "support_sha256"),
        ("zoom_file", "zoom_sha256"),
        ("heatmap_file", "heatmap_sha256"),
    ]:
        p = folder / j[k]
        require(p.is_file() and sha(p) == j[digest], f"Stale or missing {k}")
    with Image.open(folder / j["file"]) as im:
        require(
            list(im.size) == j["dimensions"] and im.format == "PNG" and im.mode == "RGB",
            "Non-native guide format",
        )
        im.verify()
    if j.get("mode") != "global":
        require(
            j.get("outside_max_diff") == 0
            and (j.get("auto_scope") or j.get("permission_max_diff") == 0)
            and j.get("cumulative_outside_max_diff") == 0
            and j.get("registration", {}).get("ok")
            and j.get("ssim_aligned", 0) >= 0.65
            and j.get("occluder_solid_max_diff", 0) == 0,
            "Inadequate precision receipt",
        )
    else:
        require(j.get("grad_ssim", 0) >= 0.82, "Global guidance failed its structural check")
    return j


def shade(base, edit, mask):
    # Estimate on a robust, neutral, approved *unchanged* belt. Do not derive a
    # compensating exposure from the intentionally darkened surface or the room.
    m = mask & (np.max(np.abs(base - edit), axis=2) < 0.095)
    if m.sum() < 96:
        return edit, [0.0, 0.0, 0.0]

    def lab(img):
        return cv.cvtColor(img, cv.COLOR_RGB2LAB)

    p = base[m][:: max(1, int(m.sum()) // 12000)].reshape(-1, 1, 3)
    q = edit[m][:: max(1, int(m.sum()) // 12000)].reshape(-1, 1, 3)
    cap = np.float32([3.0, 1.75, 1.75])
    d = np.clip(np.median(lab(p) - lab(q), axis=(0, 1)), -cap, cap)
    if np.max(np.abs(d)) < 0.2:
        return edit, [0.0, 0.0, 0.0]
    return clamp(cv.cvtColor(lab(edit) + d, cv.COLOR_LAB2RGB)), d.tolist()


def identity(a, meta, orig, base, w, h):
    r = dict(
        protocol="snap/2",
        mode=a.mode,
        issues=[],
        dimensions=[w, h],
        original_sha256=sha(orig),
        base_sha256=sha(a.base),
        frame=a.frame,
        pass_index=1,
    )
    if meta:
        require(
            a.frame is not None and meta["packed_dims"] == [w, h],
            "Declare the exact --frame on the packed clip and use its dimensions",
        )
        heroes = [v for v in meta["heroes"].values() if v["roi_frame"] == a.frame]
        require(
            len(heroes) == 1 and heroes[0]["sha256"] == r["original_sha256"],
            "Wrong pristine root for this frame",
        )
        v = heroes[0]
        require(v["shot_frame"] == meta["active_span"][0] + a.frame, "Guide outside source instant")
        r.update(
            packed_sha256=meta["packed_sha256"],
            shot_sha256=meta["shot_sha256"],
            shot_frame=v["shot_frame"],
            keyframe_time=v["keyframe_time"],
        )
    else:
        require(a.frame is None, "--frame requires packed source metadata")
    if a.lead:
        lead = read_guide(a.lead)
        require(
            not lead.get("lead_sha256"),
            "Always reference the root lead, not a descendant in a daisy chain",
        )
        r["lead_sha256"] = lead["sha256"]
    if a.parent:
        p = read_guide(a.parent)
        require(
            a.prev_mask
            and sha(a.prev_mask) == p["support_sha256"]
            and p["sha256"] == r["base_sha256"]
            and r["original_sha256"] == p["original_sha256"]
            and p.get("frame") == a.frame
            and r.get("packed_sha256") == p.get("packed_sha256"),
            "Parent, root, instant or cumulative mask mismatch",
        )
        require(p["mode"] != "global" and a.mode != "global", "Start a new explicit global baseline")
        require(p.get("lead_sha256") == r.get("lead_sha256"), "Different lead in a staged pass")
        r.update(pass_index=1 + p["pass_index"], parent_sha256=sha(a.parent))
    else:
        require(
            not a.prev_mask and r["original_sha256"] == r["base_sha256"],
            "Changing a base requires a verified parent and cumulative mask",
        )
    if a.edited:
        r["raw_sha256"] = sha(a.edited)
    return r


def _inner_quad(base, cfg):
    h, w = base.shape[:2]

    def plane(key):
        p = np.asarray(cfg[key])
        require(np.all((p >= 0) & (p <= 1)), "Quad coordinates are fractions")
        q = quad(p * [w, h])
        out = np.zeros((h, w), "uint8")
        cv.fillConvexPoly(out, np.rint(q).astype("i"), 1)
        return out != 0

    inner, outer = plane("inner_quad"), plane("outer_quad")
    require(inner.any() and not (inner & ~outer).any(), "Invalid inner/outer quad pair")
    din, dout = distance(~outer), distance(inner)
    return 0.5 - 0.5 * np.cos(np.pi * clamp(din / np.maximum(din + dout, 1e-6)))


def snap(a):
    from .stills import _save_result, shield

    require(bool(a.recipe) != bool(a.edited), "Supply one edited still OR a local grade recipe")
    require(
        a.base and a.original and a.mask_out and a.report and a.zoom and a.heatmap,
        "Precision needs --base, --original, --mask-out, --report, --zoom and --heatmap",
    )
    outputs = [a.output, a.mask_out, a.report, a.zoom, a.heatmap]
    inputs = [
        a.original,
        a.base,
        a.edited,
        a.edit_mask,
        a.occluder_matte,
        a.protect_mask,
        a.effect_mask,
        a.focus_mask,
        a.need_mask,
        a.roi_meta,
        a.prev_mask,
        a.parent,
        a.lead,
        a.recipe,
        a.config,
    ]
    require(
        len({Path(p).resolve() for p in outputs}) == len(outputs), "Separate output files are required"
    )
    for x in outputs:
        ensure_output(x, *inputs)
        require(not Path(x).exists(), "Use a new path per anchor attempt")
        Path(x).parent.mkdir(exist_ok=True, parents=True)
    b = load_rgb(a.base)
    h, w = b.shape[:2]
    s = b.astype("f") / 255
    meta = load(a.roi_meta) if a.roi_meta else None
    r = identity(a, meta, a.original, b, w, h)
    r["inputs"] = {
        k: sha(getattr(a, k))
        for k in (
            "edit_mask",
            "need_mask",
            "focus_mask",
            "protect_mask",
            "occluder_matte",
            "effect_mask",
            "config",
        )
        if getattr(a, k)
    }
    cfg = load(a.config) if a.config else {}
    require(
        not set(cfg)
        - {
            "inner_quad",
            "outer_quad",
            "feather_px",
            "reach",
            "change_thr",
            "shade_match",
            "harmonize",
            "allow_boxes",
            "protect_boxes",
            "protect_quads",
            "min_island_px",
            "push",
        },
        "Unknown precision control; use explicit file flags",
    )
    m = dict(
        width=w,
        height=h,
        count=1,
        fps=1,
        duration=1,
        rate="1",
        is_hdr=False,
        depth=8,
        sha256=sha(a.base),
        video={"color_space": "bt709", "color_transfer": SRGB, "color_primaries": "bt709"},
    )

    def read(path, role):
        if path:
            native_file(path, m, role)
            return matte_image(path, w, h)

    scope = read(a.edit_mask, "scope")
    need = read(a.need_mask, "need")
    focus = read(a.focus_mask, "focus")
    fx = read(a.effect_mask, "effect")
    hold = read(a.protect_mask, "protect")
    if a.occluder_matte:
        occ, r["occluder_align"] = shield(a.occluder_matte, b)
        hold = occ if hold is None else np.maximum(hold, occ)
    fused = False
    auto_scope = bool(getattr(a, "auto_scope", False) and scope is None and a.mode != "global")
    r["auto_scope"] = auto_scope
    if a.mode == "global":
        require(all(t is None for t in (scope, hold, need, focus, fx)), "Global is not a pixel lock")
    elif auto_scope:
        require(
            not a.recipe,
            "Code-only layers require an explicit mask; do not combine --auto-scope with --recipe",
        )
        if hold is not None:
            require(
                np.any(hold >= 0.98),
                "No solid occlusion sample to verify: use partial alpha as layer coverage",
            )
    else:
        check_scope(scope)
        require(need is not None and need.max() > 0.1, "Declare an independent visible target witness")
        if focus is None:
            focus = need
        if hold is not None:
            require(
                np.any(hold >= 0.98),
                "No solid occlusion sample to verify: use partial alpha as layer coverage",
            )
        for label, witness in (("focus", focus), ("need", need), ("effect", fx)):
            if witness is not None:
                bad_w = (witness > 0.01) & (scope == 0)
                if bad_w.any():
                    require(
                        False,
                        f"Witness ({label}) outside explicit permission at {_bbox_text(bad_w)}; expand scope or use M regions --from-target",
                    )
    if a.recipe:
        require(
            not a.retinex_detail and a.mode != "quad",
            "Do not apply detail reinjection or quad transforms to a local grade",
        )
        recipe = Stack(a.recipe, m, strict=scope is not None, allow_whole=a.mode == "global")
        out, active = recipe.run(0, decode(s, SRGB), gray(b), scope, hold)
        result = u8(encode(out, SRGB))
        result[~active] = b[~active]
        r.update(
            registration={"ok": True, "method": "native_computed"},
            adjustments=recipe.report(),
            ssim_aligned=1.0,
        )
        if r["adjustments"]["missing"]:
            r["issues"].append("INACTIVE_REQUIRED_LAYER")
        alpha = active.astype("f")
    else:
        with Image.open(a.edited) as im:
            if "A" in im.getbands():
                require(
                    im.getchannel("A").getextrema() == (255, 255),
                    "Use a composited image, not an RGBA subject",
                )
        raw = load_rgb(a.edited)
        hh, ww = raw.shape[:2]
        require(aspect_ok((ww, hh), (w, h)), "Reframe at source aspect, never squeeze a mismatched edit")
        # Isotropic fit with pixel-centred axes. Near-equal aspect roundoff is cropped, never stretched.
        if (ww, hh) != (w, h):
            scale = max(w / ww, h / hh)
            raw = cv.warpAffine(
                raw,
                np.float64(
                    [
                        [scale, 0, (w - 1 - scale * (ww - 1)) / 2],
                        [0, scale, (h - 1 - scale * (hh - 1)) / 2],
                    ]
                ),
                (w, h),
                flags=cv.INTER_LANCZOS4,
                borderMode=cv.BORDER_REPLICATE,
            )
        r["input_dims"] = [ww, hh]
        if a.mode == "global":
            result = raw
            alpha = np.ones((h, w), "f")
            r["registration"] = {"ok": True, "method": "global_no_lock"}
            if a.retinex_detail:
                result = u8(encode(retinex(decode(s, SRGB), decode(raw / 255, SRGB), 0.5), SRGB))
        elif a.mode in ("object", "surface") and cfg.get("solver", "fuse") == "fuse" and not a.retinex_detail:
            from .fuse import still
            from .stills import eligibility

            fused = True
            permit = scope
            if permit is None:
                area = eligibility(cfg, w, h)
                permit = (area > 0.5).astype("f") if (area <= 0.5).any() else None
            seed = need if need is not None else focus
            try:
                result, alpha, r["fusion"] = still(b, raw, target=seed, protect=hold, effect=fx, scope=permit)
            except Refuse as why:
                _write_debug(a, b, raw)
                r.update(
                    status="HOLD",
                    issues=["NO_MEASURABLE_CHANGE"],
                    reason=str(why),
                    zoom_file=os.path.relpath(a.zoom, Path(a.report).resolve().parent),
                    heatmap_file=os.path.relpath(a.heatmap, Path(a.report).resolve().parent),
                )
                return save(a.report, r)
            r["registration"] = dict(ok=True, method="fusion", **r["fusion"].get("geometry", {}))
            r["ssim_aligned"] = structural(b, raw, alpha <= 0)
            r["look_at"] = []
            if r["fusion"].get("edge", 0) > 18:
                r["look_at"].append("SEAM")
            if r["fusion"].get("reaches_limit"):
                r["look_at"].append("EDIT_LIMIT")
            if r["fusion"].get("peak_edit_area", 0) > 0.9:
                r["look_at"].append("WIDESPREAD_CHANGE")
            if not (alpha > 0).any():
                r["issues"].append("NO_MEASURABLE_CHANGE")
            elif r["fusion"].get("applied", 1) < 0.5:
                r["issues"].append("EDIT_NOT_APPLIED")
        elif auto_scope:
            from .motion import apply_fit
            from .stills import eligibility

            permit = eligibility(cfg, w, h)
            if hold is not None:
                permit *= 1.0 - hold
            d0 = cv.absdiff(b, raw).max(axis=2)
            ctrl = (d0 < max(14, int(np.percentile(d0, 55)))) & (permit >= 0.0)
            if ctrl.mean() < 0.12:
                ctrl = np.ones((h, w), bool)
            if hold is not None:
                ctrl &= hold < 0.01
            T, reg = register(b, raw, ctrl, still=True)
            r["registration"] = reg
            if not reg["ok"]:
                _write_debug(a, b, raw)
                r.update(
                    status="HOLD",
                    issues=["UNSTABLE_REGISTRATION"],
                    zoom_file=os.path.relpath(a.zoom, Path(a.report).resolve().parent),
                    heatmap_file=os.path.relpath(a.heatmap, Path(a.report).resolve().parent),
                )
                return save(a.report, r)
            mapped = apply_fit(raw, T)
            valid = footprint(T, h, w)
            e = mapped.astype("f") / 255
            # Cancel tiny global NB3/model exposure drift on the quietest 50% of pixels BEFORE building the change envelope.
            if cfg.get("shade_match", True) and a.mode != "lighting":
                d_pre = np.max(np.abs(e - s), axis=2)
                quiet_half = valid & (d_pre <= max(0.05, float(np.percentile(d_pre[valid], 50))))
                if hold is not None:
                    quiet_half &= hold < 0.01
                if int(quiet_half.sum()) >= 96:
                    e, r["pre_shade_lab"] = shade(s, e, quiet_half)
            alpha, r["support"] = detect(
                s,
                e,
                mode=a.mode,
                allowed=permit * valid,
                effects=fx,
                mirror=a.mirror_reach,
                threshold=cfg.get("change_thr"),
                minimum=int(cfg.get("min_island_px", 12)),
                push=cfg.get("push", 6),
                feather=cfg.get("feather_px", 20),
                still=True,
                focus=focus,
            )
            if hold is not None:
                alpha *= 1.0 - hold
                alpha[hold >= 0.98] = 0.0
            outside = (alpha <= 0.001) & valid
            if hold is not None:
                outside &= hold < 0.01
            r["ssim_aligned"] = score = structural(b, mapped, outside)
            if score is None or score < 0.65:
                r["issues"].append("LOW_CONTROL_STRUCTURE")
            if r["support"]["coverage"] > 0.84:
                r["issues"].append("WIDESPREAD_DRIFT")
            if cfg.get("shade_match", True) and a.mode != "lighting" and outside.sum() > 96:
                e, r["shade_lab"] = shade(
                    s, e, outside & collar(alpha > 0.02, max(14, round(0.05 * min(w, h))))
                )
            x = decode(s, SRGB)
            y = decode(e, SRGB)
            if a.retinex_detail:
                require(
                    a.mode in ("lighting", "surface"),
                    "Never transfer original texture into new geometry",
                )
                y = retinex(x, y, 0.6, albedo=a.mode == "surface")
            result = u8(encode(guarded_pyramid(x, y, alpha, hold), SRGB))
            result[alpha <= 0] = b[alpha <= 0]
        else:
            ctrl = scope == 0
            if hold is not None:
                ctrl &= hold < 0.01
            T, reg = register(b, raw, ctrl, still=True)
            r["registration"] = reg
            if not reg["ok"]:
                _write_debug(a, b, raw)
                r.update(
                    status="HOLD",
                    issues=["UNSTABLE_REGISTRATION"],
                    zoom_file=os.path.relpath(a.zoom, Path(a.report).resolve().parent),
                    heatmap_file=os.path.relpath(a.heatmap, Path(a.report).resolve().parent),
                )
                return save(a.report, r)
            from .motion import apply_fit

            mapped = apply_fit(raw, T)
            valid = footprint(T, h, w)
            ctrl &= valid
            r["ssim_aligned"] = score = structural(b, mapped, ctrl)
            if score is None or score < 0.65:
                r["issues"].append("LOW_CONTROL_STRUCTURE")
            e = mapped.astype("f") / 255
            r["raw_outside_islands"] = changes(b, np.where(ctrl[..., None], mapped, b), 32, 12)
            if cfg.get("shade_match", True) and a.mode != "lighting":
                e, r["shade_lab"] = shade(
                    s, e, ctrl & collar(scope > 0.5, max(12, round(0.05 * min(w, h))))
                )
            if a.mode == "quad":
                alpha = _inner_quad(b, cfg) * scope * valid
                if hold is not None:
                    alpha *= 1 - hold
            else:
                alpha, r["support"] = corridor(
                    s,
                    e,
                    scope,
                    focus,
                    fx,
                    hold,
                    valid,
                    reach=cfg.get("reach", 32),
                    feather=cfg.get("feather_px", 18),
                    still=True,
                    threshold=cfg.get("change_thr"),
                )
                if cfg.get("harmonize", True) and a.mode in ("object", "surface") and alpha.max() > 0.01:
                    e, r["boundary_harmonize_max"] = harmonize_boundary(s, e, scope, focus > 0.01, hold)
                if r["support"]["limit_hits"] > 3:
                    r["issues"].append("GEOMETRY_OUTSIDE_INTENT")
                r["seam"] = boundary_report(s, e, alpha, scope, hold)
                if r["seam"]["bad"]:
                    r["issues"].append("SEAM_DISAGREEMENT")
            if hold is not None:
                alpha[hold >= 0.98] = 0
            x = decode(s, SRGB)
            y = decode(e, SRGB)
            if a.retinex_detail:
                require(
                    a.mode in ("lighting", "surface"),
                    "Never transfer original texture into new geometry",
                )
                y = retinex(x, y, 0.6, albedo=a.mode == "surface")
            blended = mix(x, y, alpha) if a.mode == "quad" else guarded_pyramid(x, y, alpha, hold)
            result = u8(encode(blended, SRGB))
            result[alpha <= 0] = b[alpha <= 0]
    if a.mode == "global":
        r["grad_ssim"] = grad = structural(b, result, np.ones((h, w), bool), gradient=True)
        if grad is None or grad < 0.82:
            r["issues"].append("GLOBAL_LAYOUT_CHANGE")
        a.original = None  # A global grade has no cumulative outside support.
    elif fused:
        fixed = alpha <= 0
        if scope is not None:
            fixed |= scope == 0
        r["permission_max_diff"] = int(cv.absdiff(b, result)[fixed].max(initial=0))
        if r["permission_max_diff"]:
            r["issues"].append("EXPLICIT_SCOPE_LEAK")
        if need is not None:
            test = (need > 0.1) & ~(hold >= 0.98 if hold is not None else np.zeros((h, w), bool))
            if test.sum() >= 16:
                r["target_check"] = info = island_check(test, cv.absdiff(b, result).max(axis=2), 3, hold)
                if not info["components"] or info["missed"]:
                    r["issues"].append("MISSING_TARGET_ISLAND")
    elif auto_scope:
        fixed = (alpha <= 0.001) | (hold >= 0.98 if hold is not None else np.zeros((h, w), bool))
        r["permission_max_diff"] = int(cv.absdiff(b, result)[fixed].max()) if fixed.any() else 0
        if need is not None:
            test = (need > 0.1) & ~(hold >= 0.98 if hold is not None else np.zeros((h, w), bool))
            if test.sum() >= 16:
                r["target_check"] = info = island_check(test, cv.absdiff(b, result).max(axis=2), 3)
                if not info["components"] or info["missed"]:
                    r["issues"].append("MISSING_TARGET_ISLAND")
    else:
        fixed = scope == 0
        if hold is not None:
            fixed |= hold >= 0.98
        r["permission_max_diff"] = int(cv.absdiff(b, result)[fixed].max())
        if r["permission_max_diff"]:
            r["issues"].append("EXPLICIT_SCOPE_LEAK")
        for which, v in [("TARGET", need), ("RECEIVER", fx)]:
            if v is None:
                continue
            test = (v > 0.1) & ~fixed
            if (
                test.sum() < 16
                and (v > 0.1).any()
                and hold is not None
                and ((v > 0.1) & (hold >= 0.98)).any()
            ):
                r[which.lower() + "_check"] = {"occluded": True, "components": 0, "missed": 0}
                continue
            r[which.lower() + "_check"] = info = island_check(test, cv.absdiff(b, result).max(axis=2), 3)
            if not info["components"] or info["missed"]:
                r["issues"].append("MISSING_" + which + "_ISLAND")
    r["changed_islands"] = changes(b, result)
    # Store AND verify the resulting PNG and the cumulative support map.
    report = _save_result(a, b, result, alpha, r, hold)
    for key, f in [("support", a.mask_out), ("zoom", a.zoom), ("heatmap", a.heatmap)]:
        report[key + "_sha256"] = sha(f)
        report[key + "_file"] = os.path.relpath(f, Path(a.report).resolve().parent)
    return save(a.report, report)
