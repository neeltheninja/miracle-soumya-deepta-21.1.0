"""Zero-credit motion-compensated temporal spike & tint-bleed repair.

Fixes short 1..24 frame localized generator glitches (e.g., color bleed onto glass
or brief flicker) strictly inside approved scope & outside foreground holdouts,
using source-driven bidirectional optical flow from clean neighboring frames.
"""

from __future__ import annotations

import numpy as np

from .common import clamp, gray, ids, require, spans, u8
from .fields import field, remap
from .media import frames, inspect_media, ready, same_clock
from .motion import flow
from .optics import mix
from .render import write_delivery
from .transfer import Color, decode, encode, from_lab, oklab


def _group_spans(indices):
    out = []
    for i in sorted(set(indices)):
        if out and out[-1][1] + 1 == i:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out


def _heal_stream(a, m, cm, cs, cc, stats):
    n = m["count"]
    frame_spec = a.frames
    if getattr(a, "from_audit", None):
        from .common import load

        rep = load(a.from_audit)
        sp_list = rep.get("issues", {}).get("INSPECT_TEMPORAL_SPIKE", [])
        auto_spec = ",".join(f"{s}-{e - 1}" if e - 1 > s else str(s) for s, e in sp_list)
        frame_spec = (
            f"{frame_spec},{auto_spec}" if (frame_spec and auto_spec) else (frame_spec or auto_spec)
        )
    bad = ids(frame_spec, n)
    require(bad, "Specify at least one frame or range via --frames or --from-audit")
    groups = _group_spans(bad)
    for lo, hi in groups:
        require(hi - lo + 1 <= 24, f"Span {lo}-{hi} exceeds 24 frames; regenerate or narrow the repair")
    bad_set = set(bad)
    needed_anchors = set()
    span_anchors = {}
    for lo, hi in groups:
        left = lo - 1 if lo > 0 and (lo - 1) not in bad_set else None
        right = hi + 1 if hi < n - 1 and (hi + 1) not in bad_set else None
        require(left is not None or right is not None, f"Span {lo}-{hi} has no clean neighboring frame")
        if left is not None:
            needed_anchors.add(left)
        if right is not None:
            needed_anchors.add(right)
        for idx in range(lo, hi + 1):
            span_anchors[idx] = (lo, hi, left, right)

    src_anchors = {}
    cand_anchors = {}
    for i, (sq, cq) in enumerate(zip(frames(a.source, m), frames(a.candidate, cm), strict=True)):
        if i in needed_anchors:
            src_anchors[i] = u8(gray(cs.rgb(sq)))
            cand_anchors[i] = decode(cs.convert(cc.rgb(cq), cc), cs.trc)

    repaired = []
    for i, (sq, cq, scope, guard) in enumerate(
        zip(
            frames(a.source, m),
            frames(a.candidate, cm),
            field(a.scope_mask, m),
            field(a.protect_mask, m),
            strict=True,
        )
    ):
        if i not in span_anchors:
            yield cq if cc == cs else cs.planes(cs.convert(cc.rgb(cq), cc))
            continue
        lo, hi, left, right = span_anchors[i]
        base_rgb = cs.rgb(sq)
        cand_rgb = cs.convert(cc.rgb(cq), cc)
        cur_g = u8(gray(base_rgb))
        cur_lin = decode(cand_rgb, cs.trc)

        allow = np.ones(cur_g.shape, bool)
        if scope is not None:
            allow &= scope > 0.001
        if guard is not None:
            allow &= guard < 0.98

        preds = []
        weights = []
        if left is not None:
            d_l, c_l = flow(src_anchors[left], cur_g)
            w_t = (hi + 1 - i) / max(1, (hi + 1 - left)) if right is not None else 1.0
            preds.append(remap(cand_anchors[left], d_l))
            weights.append(c_l * w_t)
        if right is not None:
            d_r, c_r = flow(src_anchors[right], cur_g)
            w_t = (i - left) / max(1, (right - left)) if left is not None else 1.0
            preds.append(remap(cand_anchors[right], d_r))
            weights.append(c_r * w_t)

        total_w = sum(weights)
        valid = (total_w > 0.25) & allow
        if not valid.any():
            yield cq if cc == cs else cs.planes(cand_rgb)
            continue

        blended = sum(p * w[..., None] for p, w in zip(preds, weights)) / np.maximum(
            total_w[..., None], 1e-6
        )
        strength = clamp(total_w / np.maximum(total_w.max(), 0.75)) * float(a.strength)
        if guard is not None:
            strength *= 1.0 - guard
        strength[~valid] = 0.0

        if a.mode == "chroma":
            # Edge-preserving bilateral Retinex heal: replace opponent chroma (a, b) and
            # base lightness without crossing object boundaries, keeping fine grain/glints.
            import cv2 as cv

            lab_c = oklab(clamp(cur_lin))
            lab_b = oklab(clamp(blended))
            l_cur = lab_c[..., 0].astype("f")
            l_ref = lab_b[..., 0].astype("f")
            detail = l_cur - cv.bilateralFilter(l_cur, 5, 0.05, 2.5)
            target_l = clamp(l_ref + detail)
            lab_c[..., 0] = clamp(l_cur + (target_l - l_cur) * strength)
            lab_c[..., 1:] = lab_c[..., 1:] + (lab_b[..., 1:] - lab_c[..., 1:]) * strength[..., None]
            healed_lin = from_lab(lab_c)
        else:
            healed_lin = mix(cur_lin, clamp(blended), strength)

        out_rgb = encode(clamp(healed_lin), cs.trc)
        active = (strength > 0.001) & allow
        out_rgb[~active] = cand_rgb[~active]
        repaired.append(i)
        if a.strict and scope is not None:
            src_active = (scope > 0.001) & (guard < 0.98 if guard is not None else True)
            out_rgb[~src_active] = base_rgb[~src_active]
            yield cs.planes(out_rgb, sq, base_rgb, src_active, strict=True)
        else:
            yield cs.planes(
                out_rgb,
                cq if cc == cs else None,
                cand_rgb if cc == cs else None,
                active if cc == cs else None,
                strict=False,
            )

    stats.update(healed_spans=spans(repaired), healed_count=len(repaired), heal_mode=a.mode)
    if not repaired:
        stats.setdefault("warnings", []).append("NO_HEALED_FRAMES")


def heal_frames(a):
    m = ready(inspect_media(a.source, hash_file=True))
    cm = ready(inspect_media(a.candidate, hash_file=True), "Candidate")
    same_clock(m, cm, why="Heal input")
    cs, cc = Color.of(m), Color.of(cm)
    require(0 < a.strength <= 1.0, "Strength must be in (0, 1]")
    require(
        not a.strict or (a.archival and a.scope_mask), "Strict heal requires --archival and --scope-mask"
    )
    stats = dict(mode="heal-frames:" + a.mode, strict=a.strict, warnings=[], generation_calls=0)
    return write_delivery(a, m, _heal_stream(a, m, cm, cs, cc, stats), stats)
