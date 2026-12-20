"""Conservative visibility and harmonized seam blending for pixel-locked edits.

Permission, required edit, receiver, occlusion and compositing weights are different data.
"""

from __future__ import annotations

import cv2 as cv
import numpy as np

from .common import clamp, require, smooth
from .optics import blur, mix, pyramid
from .registration import collar
from .seam import lab_delta


def _linked(allowed, seed):
    n, cc = cv.connectedComponents(allowed.astype("uint8"), connectivity=8)
    live = np.zeros(n, bool)
    live[cc[seed]] = True
    live[0] = False
    return live[cc]


def harmonize_boundary(base, cand, scope, core, protect=None, *, max_shift=0.14):
    """Smoothly diffuse the local boundary photometric offset across the transition band.

    Measures `base - cand` along the outer non-core rim inside `scope` (falling back to the
    immediate outer collar if the rim is narrow) so global VAE shifts AND local table-top
    ambient bounce approach zero cleanly at the scope border while leaving `core` untouched.
    """
    inside = scope > 0
    if not inside.any() or inside.all():
        return cand, 0.0
    h, w = inside.shape
    ring_r = max(8, min(18, round(min(h, w) * 0.018)))
    d_out = cv.distanceTransform(inside.astype("uint8"), cv.DIST_L2, 5)
    d_core = cv.distanceTransform((~core).astype("uint8"), cv.DIST_L2, 5)
    # Sample on the outer non-core rim just inside scope so cand + mem == base right at the seam.
    rim = inside & (d_out <= max(6.0, ring_r * 0.7)) & (d_core >= 5.0)
    if protect is not None:
        rim &= protect < 0.02
    diff = base - cand
    clean = rim & (np.max(np.abs(diff), axis=2) < 0.24)
    if int(clean.sum()) < 32:
        belt_out = (~inside) & collar(inside, ring_r)
        if protect is not None:
            belt_out &= protect < 0.02
        clean = belt_out & (np.max(np.abs(diff), axis=2) < 0.24)
    if int(clean.sum()) < 32:
        return cand, 0.0
    scale = min(1.0, 480.0 / max(h, w))
    sw, sh = max(16, round(w * scale)), max(16, round(h * scale))
    small_w = cv.resize(clean.astype("f"), (sw, sh), interpolation=cv.INTER_AREA)
    small_d = cv.resize(diff * clean[..., None], (sw, sh), interpolation=cv.INTER_AREA)
    sigma = max(4.0, min(28.0, min(sw, sh) * 0.055))
    num = blur(small_d, sigma)
    den = blur(small_w, sigma)[..., None]
    mem = np.where(den > 1e-4, num / np.maximum(den, 1e-4), 0.0)
    num2 = blur(small_d, sigma * 2.5)
    den2 = blur(small_w, sigma * 2.5)[..., None]
    mem2 = np.where(den2 > 1e-4, num2 / np.maximum(den2, 1e-4), 0.0)
    trust = clamp(den / 0.08)
    mem = mem * trust + mem2 * (1.0 - trust)
    mem = np.clip(mem, -max_shift, max_shift).astype("f")
    full_mem = cv.resize(mem, (w, h), interpolation=cv.INTER_LINEAR)
    ramp = smooth(d_core / max(6.0, ring_r * 0.9))
    weight = ramp * inside.astype("f")
    if protect is not None:
        weight *= protect < 0.98
    applied = full_mem * weight[..., None]
    return clamp(cand + applied), round(float(np.max(np.abs(applied)) * 255.0), 3)


def guarded_pyramid(orig, changed, alpha, protect=None):
    """Multi-band Laplacian blend in open transition zones; pure linear mix near foreground holdouts."""
    active = alpha > 0
    if not active.any():
        return orig.copy()
    h, w = active.shape
    lx, ly, rw, rh = cv.boundingRect(active.astype("uint8"))
    if min(rw, rh) < 20:
        return mix(orig, changed, alpha)
    pad = 40
    rx0, ry0 = max(0, lx - pad), max(0, ly - pad)
    rx1, ry1 = min(w, lx + rw + pad), min(h, ly + rh + pad)
    sl = np.s_[ry0:ry1, rx0:rx1]
    a_sl = alpha[sl]
    if protect is not None:
        # Decontaminate semi-transparent foreground edges (hair, fingers, motion-blurred jaw)
        # so residual color from the edited background does not bleed into the foreground fringe.
        p_sl = protect[sl]
        soft_fg = (p_sl > 0.02) & (p_sl < 0.98)
        if soft_fg.any():
            a_sl = a_sl.copy()
            a_sl[soft_fg] *= np.power(1.0 - p_sl[soft_fg], 0.35)
    lin = mix(orig[sl], changed[sl], a_sl)
    pyr = pyramid(orig[sl], changed[sl], a_sl)
    if protect is not None:
        fg = protect[sl] > 0.02
        if fg.any():
            d_fg = cv.distanceTransform((~fg).astype("uint8"), cv.DIST_L2, 5)
            open_w = smooth((d_fg - 2.0) / 10.0)[..., None]
            blended = lin + (pyr - lin) * open_w
        else:
            blended = pyr
    else:
        blended = pyr
    out = orig.copy()
    out[sl] = blended
    out[~active] = orig[~active]
    return clamp(out)


def corridor(
    a,
    b,
    scope,
    focus,
    receiver=None,
    shield=None,
    valid=None,
    *,
    reach=18,
    feather=16,
    still=False,
    threshold=None,
):
    """Start on live focus/receiver regions. Build a smooth transition corridor inside scope.

    Never drops 1->0 in a single pixel when margin inside scope is available.
    Handles full/near-full foreground occlusion cleanly without crashing.
    """
    require(0 <= reach <= 512 and 1 <= feather <= 512, "Check corridor width")
    require(
        scope is not None and focus is not None, "Supply independent scope and focus for a locked edit"
    )
    inside = scope > 0
    if valid is not None:
        inside &= valid
    if shield is not None:
        inside &= shield < 0.98
    fx = receiver > 0.01 if receiver is not None else np.zeros_like(inside)
    target = ((focus > 0.01) | fx) & inside
    if not target.any():
        return np.zeros_like(scope, dtype="f"), {
            "core_pct": 0.0,
            "status": "OCCLUDED_OR_NOT_VISIBLE",
            "limit_hits": 0,
            "rejected": 0,
            "coverage": 0.0,
        }
    raw = np.max(np.abs(b - a), axis=2) * 255.0
    ctrl = ~(scope > 0)
    v = raw[::3, ::3][ctrl[::3, ::3]]
    noise = min(float(np.percentile(v, 75)), 8.0) if len(v) > 24 else 1.0
    t = threshold if threshold is not None else max(6 if still else 8, 2.25 * noise)
    require(0 < t <= 255, "Invalid change threshold")
    energy = lab_delta(a, b) if still else raw
    near = collar(target, reach)
    strong = (energy >= t) & inside
    significant = _linked(strong, target & strong)
    excess = significant & ~near
    weak = ((energy >= max(3.0, noise * 1.45)) | (fx & (raw > 1.5))) & inside
    core = _linked(weak & near, (strong | fx) & target) | (target & (raw > 1.5))
    if not core.any():
        return np.zeros_like(scope, dtype="f"), dict(
            core_pct=0.0, status="NO_SUPPORT", limit_hits=0, rejected=0, coverage=0.0
        )

    rejected = strong & ~core
    avail = inside.copy()
    if rejected.any():
        avail &= ~collar(rejected, 1.5)

    d_core = cv.distanceTransform((~core).astype("uint8"), cv.DIST_L2, 5)
    d_out = cv.distanceTransform(avail.astype("uint8"), cv.DIST_L2, 5)

    quiet = (raw <= max(6.0, min(18.0, 2.0 * noise))) & avail
    mild = (raw <= max(26.0, min(42.0, t * 2.4))) & avail & (d_core <= feather)
    shell = ((d_core < feather + 1) & quiet) | mild
    support = _linked(shell | core, core)

    # Use wider gentle ramps automatically when generous quiet margin exists inside scope.
    eff_feather = np.where(d_out > feather * 1.4, float(feather) * 1.35, float(feather))
    denom = np.maximum(1.0, np.minimum(eff_feather, d_core + d_out))
    ramp_out = smooth(d_out / denom)
    ramp_core = 1.0 - smooth(d_core / denom)
    alpha = np.minimum(ramp_core, ramp_out) * support
    safe_core = core & (d_out >= 2.0)
    alpha[safe_core] = 1.0
    alpha[core & ~safe_core] = np.maximum(
        alpha[core & ~safe_core], smooth(d_out[core & ~safe_core] / 2.0)
    )
    alpha[~inside] = 0.0
    if shield is not None:
        alpha *= 1.0 - shield
    return clamp(alpha).astype("f"), dict(
        status="MEASURED",
        core_pct=float(100 * core.mean()),
        noise=round(noise, 3),
        limit_hits=int(excess.sum()),
        rejected=int(rejected.sum()),
        coverage=float(alpha.mean()),
    )


def boundary_report(s, g, alpha, permit, protect, limit=18.0):
    """Actual final edge, including hard truncated seams, with actionable repair diagnosis."""
    d = np.max(np.abs(g - s), axis=2) * 255.0
    inside = (alpha > 0.001).astype("uint8")
    edge = inside > cv.erode(inside, np.ones((3, 3), "uint8"))
    fade = (alpha > 0.04) & (alpha < 0.96)
    if protect is not None:
        fade &= protect < 0.02
        edge &= ~collar(protect > 0.02, 2.0)
        border = (protect >= 0.98) & collar(alpha > 0.1, 6.0)
        border = (
            cv.erode((protect >= 0.98).astype("uint8"), np.ones((7, 7), "uint8")).astype(bool) & border
        )
    else:
        border = np.zeros_like(edge)

    def p95(region):
        return float(np.percentile(d[region], 95)) if region.any() else 0.0

    disputed = (edge | fade) & (d > limit)
    if disputed.any():
        nn, _, st, _ = cv.connectedComponentsWithStats(disputed.astype("uint8"))
        biggest = int(st[1:, 4].max()) if nn > 1 else 0
    else:
        biggest = 0
    alpha_edge = p95(edge)
    alpha_p95 = p95(fade)
    fg = p95(border)
    outside = int(np.count_nonzero(inside & (permit <= 0)))
    # Require a visually meaningful contiguous dispute (>=18 px) rather than a 2x3 micro-glint.
    bad = max(alpha_edge, alpha_p95) > limit or biggest >= 18 or fg > limit
    severity = (
        "BLOCKING"
        if (outside > 0 or fg > limit or max(alpha_edge, alpha_p95) > limit * 1.35 or biggest >= 36)
        else ("MINOR_REVIEW" if bad else "OK")
    )

    diagnosis = "OK"
    expand_sides = {}
    if bad:
        if fg > limit:
            diagnosis = "OCCLUDER_BOUNDARY_MISMATCH: candidate shifted foreground edge; refine occluder or re-anchor"
        else:
            d_scope = cv.distanceTransform((permit > 0).astype("uint8"), cv.DIST_L2, 5)
            near_scope = disputed & (d_scope <= 4.5)
            if near_scope.sum() >= max(4, int(0.35 * max(1, disputed.sum()))):
                ys, xs = np.where(permit > 0)
                if xs.size:
                    cx, cy = float(xs.mean()), float(ys.mean())
                    dy, dx = np.where(near_scope)
                    for side, cond in [
                        ("left", dx < cx - 0.15 * (xs.max() - xs.min() + 1)),
                        ("right", dx > cx + 0.15 * (xs.max() - xs.min() + 1)),
                        ("top", dy < cy - 0.15 * (ys.max() - ys.min() + 1)),
                        ("bottom", dy > cy + 0.15 * (ys.max() - ys.min() + 1)),
                    ]:
                        if cond.any():
                            expand_sides[side] = 28
                diagnosis = "SCOPE_TOO_TIGHT: new silhouette or reflection touches scope edge; EXPAND scope (never tighten!) or use Normal"
            else:
                diagnosis = "TRANSITION_MISMATCH: interior blend crosses contrast jump; widen scope or harmonize lighting"

    res = dict(
        edge=round(alpha_edge, 3),
        fade=round(alpha_p95, 3),
        foreground=round(fg, 3),
        largest_dispute=biggest,
        bad=bad,
        outside=outside,
        severity=severity,
        diagnosis=diagnosis,
    )
    if expand_sides:
        res["expand_scope_px"] = expand_sides
    return res
