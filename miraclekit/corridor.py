"""Conservative visibility for edits where a single inaccurate edge can spoil the shot.
Permission, required edit, receiver, occlusion and compositing weights are different data.
"""

from __future__ import annotations

import cv2 as cv
import numpy as np

from .common import clamp, require, smooth
from .registration import collar
from .seam import lab_delta


def _linked(allowed, seed):
    n, cc = cv.connectedComponents(allowed.astype("uint8"), connectivity=8)
    live = np.zeros(n, bool)
    live[cc[seed]] = True
    live[0] = False
    return live[cc]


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
    """Start on live focus/receiver regions. Do not treat every large difference as intent.

    Corridor dilation extends the seam into *quiet* material only. Large unrelated changes,
    occluders and holes cannot seed/flood a corridor. Fixed-size floor is intentionally absent.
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
            "status": "NOT_VISIBLE",
            "limit_hits": 0,
        }
    raw = np.max(np.abs(b - a), axis=2) * 255
    # Estimate a floor outside requested change, not on the garment, hands, or receiver.
    ctrl = ~(scope > 0)
    v = raw[::3, ::3][ctrl[::3, ::3]]
    noise = min(float(np.percentile(v, 75)), 8.0) if len(v) > 24 else 1.0
    t = threshold if threshold is not None else max(6 if still else 8, 2.25 * noise)
    require(0 < t <= 255, "Invalid change threshold")
    energy = lab_delta(a, b) if still else raw
    # Reach limits geometric replacement. New limbs, tails and any separated shadow
    # must have independent witnesses. Neighbouring contrast does not authorize an edit.
    near = collar(target, reach)
    strong = (energy >= t) & inside
    significant = _linked(strong, target & strong)
    excess = significant & ~near
    # Pull back noise near hard foreground. Weak differences can connect only locally.
    weak = ((energy >= max(3.0, noise * 1.45)) | (fx & (raw > 1.5))) & inside
    core = _linked(weak & near, (strong | fx) & target) | (target & (raw > 1.5))
    if not core.any():
        return np.zeros_like(scope, dtype="f"), dict(core_pct=0.0, status="NO_SUPPORT", limit_hits=0)
    # Soft fade only on unchanged samples in the same reachable island as a voted core.
    distance = cv.distanceTransform((~core).astype("uint8"), cv.DIST_L2, 5)
    quiet = (raw <= max(4.0, min(12.0, 1.65 * noise))) & inside
    shell = (distance < feather + 1) & quiet
    # Adjacent edges of rejected islands are not a safe place to blend.
    rejected = strong & ~core
    if rejected.any():
        shell &= ~collar(rejected, 1.5)
    support = _linked(shell | core, core)
    alpha = (1 - smooth(distance / feather)) * support
    alpha[core] = 1
    alpha[~inside] = 0
    if shield is not None:
        alpha *= 1 - shield
    return clamp(alpha).astype("f"), dict(
        status="MEASURED",
        core_pct=float(100 * core.mean()),
        noise=round(noise, 3),
        limit_hits=int(excess.sum()),
        rejected=int(rejected.sum()),
        coverage=float(alpha.mean()),
    )


def boundary_report(s, g, alpha, permit, protect, limit=18.0):
    """Actual final edge, including *hard* truncated seams with no feather pixels."""
    d = np.max(np.abs(g - s), axis=2) * 255
    inside = (alpha > 0.001).astype("uint8")
    edge = inside > cv.erode(inside, np.ones((3, 3), "uint8"))
    fade = (alpha > 0.04) & (alpha < 0.96)
    if protect is not None:
        # A real fractional foreground is not an arbitrary fade. Check candidate
        # agreement on its opaque side rather than punishing a valid target change.
        fade &= protect < 0.02
        edge &= ~collar(protect > 0.02, 2.0)
        # 4:2:0 candidates can inherit chroma from a new backdrop up to two
        # samples *inside* a stable foreground; judge its reliable core, and
        # independently verify every holdout sample on final readback.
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
    return dict(
        edge=round(alpha_edge, 3),
        fade=round(alpha_p95, 3),
        foreground=round(fg, 3),
        largest_dispute=biggest,
        bad=max(alpha_edge, alpha_p95) > limit or biggest >= 6 or fg > limit,
        outside=int(np.count_nonzero(inside & (permit <= 0))),
    )
