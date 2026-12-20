"""Local effects on measured footage. Every operation describes what data it requires."""

from __future__ import annotations

import warnings
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np

from .common import arg_json, clamp, gray, ids, require, u8
from .fields import STILLS, field, refine
from .media import frames, inspect_media, ready
from .motion import Stabilizer, apply_fit, track_plane
from .optics import blur, glass, mix, reflection, replace_background, retinex, tint
from .render import write_delivery
from .surfaces import Placement, art, polygon_map, print_art, warp_art
from .transfer import Color, decode, encode, oklab, srgb_hex


def _clean_plate(a, m, cs):
    """Median of spatially registered, visible samples. Warp masks with the same plane transform.
    Bounded in RAM: temporaries live on disk; reduce one stripe at a time. Unknown is not an invitation to fill.
    """
    n = m["count"]
    h, w = m["height"], m["width"]
    k = n // 2
    ref = u8(cs.rgb(next(frames(a.source, m, start=k, stop=k + 1))))
    wanted = set(np.linspace(0, n - 1, min(11, n), dtype=int).tolist())
    wanted.add(k)
    with TemporaryDirectory() as d:
        stack = np.memmap(
            Path(d) / "registered", shape=(len(wanted), h, w, 3), dtype="float16", mode="w+"
        )
        j = 0
        target = np.zeros((h, w), bool)
        for i, (q, mask) in enumerate(zip(frames(a.source, m), field(a.mask, m), strict=True)):
            if i not in wanted:
                continue
            rgb = cs.rgb(q)
            matte = mask > 0.025
            H = np.eye(3) if a.static_plate or i == k else track_plane(u8(rgb), ref, ~matte)
            src = apply_fit(decode(rgb, cs.trc), H)
            observed = apply_fit((~matte).astype("uint8"), H, alpha=True) > 0
            vis = cv.erode(observed.astype("uint8"), np.ones((5, 5), "uint8")) > 0
            target |= apply_fit(matte.astype("uint8"), H, alpha=True) > 0
            src[~vis] = np.nan
            stack[j] = src
            j += 1
        plate = np.empty((h, w, 3), "f")
        missing = 0
        for y in range(0, h, 64):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                p = np.nanmedian(stack[:, y : y + 64].astype("f"), axis=0)
            unknown = ~np.isfinite(p[..., 0])
            missing += int(np.count_nonzero(unknown & target[y : y + 64]))
            p[unknown] = decode(ref[y : y + 64].astype("f") / 255, cs.trc)[unknown]
            plate[y : y + 64] = p
        del stack
        require(
            missing == 0,
            "Unseen pixels in the removal area. Supply a clean --amodal-plate or use a shot edit.",
        )
    return plate, ref


def _tau(a):
    if a.transmission_map:
        return None
    require(a.transmission is not None, "Measure transmission or supply a transmission map")
    v = np.float32([float(x) for x in a.transmission.split(",")])
    require(
        len(v) in (1, 3) and v.min() >= 0 and v.max() <= 1, "Transmission: one value or R,G,B in 0..1"
    )
    return v


def _process(a, m, stats):
    mode = a.mode
    n, w, h = m["count"], m["width"], m["height"]
    cs = Color.of(m)
    stats["warnings"] = []
    require(0 <= a.opacity <= 1 and -10 <= a.ev <= 10, "Invalid opacity or exposure")
    if mode not in ("relight-gloss", "decal") and not (mode == "gain" and a.whole):
        require(a.mask, "Supply coverage; refusing accidental full-frame effect")
    if a.whole:
        require(mode == "gain" and not a.mask, "--whole only applies to global exposure")
    if mode in ("glass", "bg", "reflection"):
        require(a.new_bg, "Supply --new-bg")
    if mode in ("glass", "reflection"):
        require(a.old_bg, "A registered --old-bg is required for optical delta transfer")
    if mode == "relight-gloss":
        require(a.candidate, "Supply a registered --candidate")
    if mode in ("tint", "garment", "decal", "relight-gloss"):
        require(
            not cs.hdr and cs.primaries != "bt2020",
            "Convert artwork to a managed SDR workflow first; do not mislabel 8-bit artwork as HDR",
        )
    if mode == "glass":
        require(
            bool(a.refraction) != bool(a.flat_glass),
            "Supply --refraction or explicitly choose --flat-glass",
        )
        require(not (a.transmission_map and a.transmission), "Specify a single transmission model")
        tau = _tau(a)
    hidden = set(ids(a.hidden, n))
    stable = Stabilizer(a.temporal)
    ref_l = None
    pref = None
    plate = None
    if mode == "tint":
        require(a.hex_color, "Specify a material color")
        srgb_hex(a.hex_color)
        ref_l = a.reference_l
        if ref_l is None:
            # Measure one robust reference per shot rather than changing the color at each glimpse.
            chosen = set(np.linspace(0, n - 1, min(18, n), dtype=int).tolist())
            samples = []
            for i, (q, mask) in enumerate(zip(frames(a.source, m), field(a.mask, m), strict=True)):
                if i in chosen and i not in hidden and np.count_nonzero(mask > 0.8) > 12:
                    x = cs.rgb(q)[mask > 0.8].reshape(-1, 1, 3)
                    samples.append(float(np.median(oklab(decode(x, cs.trc))[..., 0])))
            if samples:
                ref_l = float(np.median(samples))
    if mode in ("decal", "garment", "reflection"):
        placement = Placement(a, n)
        if mode != "reflection":
            require(a.decal_png, "Supply --decal-png")
            design = art(a.decal_png)
        else:
            require(
                not a.mesh and a.source_quad, "A planar reflection needs source and receiver corners"
            )
            srcquad = arg_json(a.source_quad)
    if mode == "cleanplate" and not a.amodal_plate:
        plate, pref = _clean_plate(a, m, cs)
    planes = field(a.amodal_plate, m, "plate")
    new_bg = field(a.new_bg, m, "plate")
    old_bg = field(a.old_bg, m, "plate")
    candidates = field(a.candidate, m, "plate")
    displacements = field(a.refraction, m, "flow")
    taus = field(a.transmission_map, m, "transmission")
    applied = 0
    live = 0
    has_mask = bool(a.mask)
    streams = zip(
        frames(a.source, m),
        field(a.mask, m),
        field(a.protect_mask, m),
        field(a.scope_mask, m),
        planes,
        new_bg,
        old_bg,
        candidates,
        displacements,
        taus,
        strict=True,
    )
    for i, (q, mask, protect, scope, fill, new, old, relit, D, T) in enumerate(streams):
        if i in hidden:
            stable.reset()
            yield q
            continue
        base = cs.rgb(q)
        s = decode(base, cs.trc)
        pixel = u8(base)
        g = gray(pixel)
        af = np.ones((h, w), "f")
        if mask is not None:
            af = stable(g, refine(g.astype("f") / 255, mask, a.refine))
            live += int(bool(af.max() > 0.001))
        if mode == "tint":
            output, ref_l = tint(s, af, a.hex_color, ref_l, a.preserve_steam)
        elif mode in ("gain", "shadow"):
            gain = a.ev if mode == "gain" else -abs(a.ev)
            strength = af if not a.softness else blur(af, a.softness)
            output = mix(s, clamp(s * 2.0**gain), strength)
        elif mode == "bg":
            output = replace_background(
                s, af, new, old=old, straight=a.straight, wrap=a.wrap, decontam=a.decontam
            )
        elif mode == "glass":
            output = glass(s, af, old, new, T if T is not None else tau, D, only_glass=a.glass_only)
        elif mode == "cleanplate":
            if plate is not None:
                fill = plate
            still = not a.amodal_plate or Path(a.amodal_plate).suffix.lower() in STILLS
            if still and not a.static_plate:
                if pref is None:
                    pref = u8(encode(fill, cs.trc))
                transform = track_plane(pref, pixel, af < 0.02)
                fill = apply_fit(fill, transform)
                valid = apply_fit(np.ones((h, w), "uint8"), transform, alpha=True)
                require(not ((af > 0.1) & (valid < 1)).any(), "A removal escapes the known plate")
            output = mix(s, fill, af)
        elif mode == "relight-gloss":
            output = mix(s, retinex(s, relit, a.restore_detail, a.albedo_mode), af)
        elif mode in ("garment", "decal"):
            uv = placement.at(i, pixel)
            warp = warp_art(design, uv, w, h)
            output, ref_l, _ = print_art(
                s, warp, af, shading=mode == "garment" or a.shading, reference=ref_l
            )
        elif mode == "reflection":
            transform = polygon_map(srcquad, placement.at(i, pixel))
            output = reflection(s, new, old, transform, af, a.strength, a.roughness)
        else:
            raise ValueError("Unknown local effect")
        support = np.full((h, w), a.opacity, "f")
        if protect is not None:
            support *= 1 - protect
            support[protect >= 0.98] = 0
        if scope is not None:
            support *= scope
        support[support <= 0.001] = 0
        result = encode(mix(s, output, support), cs.trc)
        touched = (np.abs(result - base).max(axis=2) > 1.0 / (4 * cs.peak)) & (support > 0)
        applied += int(bool(touched.any()))
        yield cs.planes(
            result, q, base, touched, strict=bool(a.strict or protect is not None or scope is not None)
        )
    stats.update(changed_frames=applied, nonempty_mattes=live, light_reference=ref_l)
    if has_mask and live == 0:
        stats["warnings"].append("EMPTY_MATTE")
    if not applied:
        stats["warnings"].append("EMPTY_EDIT")


def local_fx(a):
    m = ready(inspect_media(a.source, hash_file=True))
    stats = dict(mode="local-fx:" + a.mode, strict=a.strict)
    if a.mode == "layers":
        from .grade import render_stack

        return write_delivery(a, m, render_stack(a, m, stats), stats)
    require(not (a.recipe or a.chroma_margin), "Use --mode layers with --recipe")
    return write_delivery(a, m, _process(a, m, stats), stats)
