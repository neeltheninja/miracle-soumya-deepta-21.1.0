"""Streaming shot renderers. Full-frame changes have no silhouette seam.

Only guidance fields can be temporally filtered, not foreground color.
For crops, never infer the coordinate system of the candidate from its width.
"""

from __future__ import annotations

from collections import Counter
from contextlib import ExitStack
from pathlib import Path

import cv2 as cv
import numpy as np

from .clock import mapping
from .common import (
    aspect_ok,
    box,
    clamp,
    ensure_output,
    gray,
    ids,
    load,
    require,
    resize,
    save,
    spans,
    u8,
)
from .corridor import boundary_report, corridor
from .evidence import audit
from .fields import field
from .integrity import check_scope
from .media import export, frames, inspect_media, ready, same_clock
from .motion import Stabilizer, apply_fit, fit
from .optics import blur, mix, pyramid, retinex
from .registration import footprint, register
from .seam import border_mask, caption_hint, detect, match_grade
from .transfer import Color, crop, decode, encode


def _active(text):
    t = tuple(int(q) for q in text.split(","))
    require(len(t) == 2, "Use inclusive start,end")
    return t


class Candidate:
    def __init__(self, p, metadata, a, m, which):
        self.p = p
        w, h, n = m["width"], m["height"], m["count"]
        self.a = a
        self.cm = ready(inspect_media(p, hash_file=True), "Candidate")
        self.cm["_path"] = p
        self.cc = Color.of(self.cm)
        self.cs = Color.of(m)
        self.src = m
        if a.candidate_as_source:
            require(
                not self.cs.hdr
                and not self.cc.hdr
                and self.cc.primaries == self.cs.primaries
                and self.cc.matrix == self.cs.matrix
                and self.cc.full == self.cs.full,
                "Only a verified SDR transfer-tag correction can be requested",
            )
            from dataclasses import replace

            self.cc = replace(self.cc, trc=self.cs.trc)
        rm = load(metadata) if metadata else {}
        require(
            not (which == 0 and metadata and a.roi),
            "Specify ROI metadata or manual coordinates, not both",
        )
        if rm.get("shot_sha256"):
            require(
                m["sha256"] == rm["shot_sha256"],
                "Expected prep shot as source (not the full raw take or another edit)",
            )
        if rm:
            require(
                rm.get("orig_dims", [w, h]) == [w, h] and rm.get("shot_frames", n) == n,
                "ROI metadata belongs to different footage",
            )
        self.lo, self.hi = map(int, rm.get("active_span", [0, n - 1]))
        if a.active_span and which == 0:
            require(not metadata, "Do not override the packed clip timeline")
            self.lo, self.hi = _active(a.active_span)
        require(0 <= self.lo <= self.hi < n, "Active range is invalid")
        size = self.hi - self.lo + 1
        roi = box(rm.get("roi", a.roi or [0, 0, w, h]), w, h)
        self.path = [box(t, w, h) for t in rm.get("roi_path", [roi] * size)]
        require(len(self.path) == size and all(t[2:] == roi[2:] for t in self.path), "Invalid crop path")
        self.full = roi == (0, 0, w, h)
        self.full_input = bool(a.full_frame_cand and not self.full)
        iw, ih = (w, h) if self.full_input else roi[2:]
        outw, outh = self.cm["width"], self.cm["height"]
        require(
            aspect_ok((iw, ih), (outw, outh)),
            "Candidate aspect changed; use an aligned crop or matching frame",
        )
        if not a.allow_resize:
            require(
                outw >= iw - 2 and outh >= ih - 2,
                "Candidate is smaller; request native detail or explicitly permit --allow-resize",
            )
        self.idx = mapping(
            a.source,
            m,
            self.cm,
            (self.lo, self.hi),
            int(rm.get("out_frames", a.trim_pad or size)),
            mode=a.timing,
            packed_rate=rm.get("packed_fps"),
            rois=None if self.full_input else self.path,
        )
        self.it = frames(p, self.cm)
        self.pos = -1
        self.frame = None
        self.motion = Stabilizer(a.temporal)
        self.offset = None
        self.registration = Counter()
        self.no_reg = []
        self.skips = []
        self.peak = 0
        self.clipped = []
        self.rings = []
        self.fully_changed = 0

    def read(self, i):
        j = i - self.lo
        target = self.idx[j]
        require(target >= self.pos, "Nonmonotone candidate clock")
        while self.pos < target:
            self.frame = next(self.it)
            self.pos += 1
        return self.frame, self.path[j]

    def pixels(self, f, r):
        if self.full_input:
            x, y, w, h = r
            f = self.cs.convert(self.cc.rgb(f), self.cc)
            return clamp(resize(f, self.src["width"], self.src["height"]))[y : y + h, x : x + w]
        return clamp(resize(self.cs.convert(self.cc.rgb(f), self.cc), *r[2:]))

    def grade(self, s, g, control):
        v = match_grade(s, g, control)
        self.offset = v if self.offset is None else self.offset * 0.80 + 0.2 * v
        return clamp(g + self.offset)

    def diagnostics(self):
        return dict(
            candidate_sha256=self.cm["sha256"],
            source_span=[self.lo, self.hi],
            candidate_indices=self.idx,
            repeated=sum(j == i for i, j in zip(self.idx, self.idx[1:])),
            dropped=sum(max(j - i - 1, 0) for i, j in zip(self.idx, self.idx[1:])),
            registration=dict(self.registration),
            unregistered=spans(self.no_reg),
            empty_support=spans(self.skips),
            seam_risk=spans(self.clipped),
            peak_seam_p95=round(max(self.rings, default=0.0), 3),
            max_support=round(self.peak, 3),
            near_global_frames=self.fully_changed,
        )


def _paste(a, layers, mode, m, stats):
    cs = Color.of(m)
    W, H = m["width"], m["height"]
    anchors = iter(())
    if a.anchor:
        am = inspect_media(a.anchor)
        same_clock(m, am)
        require(Color.of(am) == cs, "Anchor color mismatch")
        anchors = frames(a.anchor, am)
    prot = field(a.protect_mask, m)
    allowed = field(a.scope_mask, m)
    effects = field(a.effect_mask, m)
    focuses = field(a.focus_mask or (a.need_mask if a.strict else None), m)
    problems = []
    stats["frame_controls"] = []
    stats["caption_frames"] = 0
    stats["warnings"] = []
    hits = []
    borders = []
    glyph_review = []
    stats["transfer_override"] = a.candidate_as_source
    require(0 <= a.scope_taper <= 256, "Use 0..256 pixels of internal scope taper")
    for fi, (orig, guard, fence, fx) in enumerate(
        zip(frames(a.source, m), prot, allowed, effects, strict=True)
    ):
        anchor = next(anchors) if a.anchor else None
        focus = next(focuses)
        if a.strict:
            check_scope(fence)
        labels = None
        if a.preserve_text:
            labels = caption_hint(cs.rgb(orig), a.caption_band)
            if labels.any():
                stats["caption_frames"] += 1
        result = orig
        reserved = np.zeros((H, W), bool) if len(layers) > 1 else None
        for layer in layers:
            if not layer.lo <= fi <= layer.hi:
                continue
            f, r = layer.read(fi)
            x, y, w, h = r
            sl = np.s_[y : y + h, x : x + w]
            q = crop(orig, r)
            if (
                mode == "direct"
                and layer.cc == cs
                and (layer.cm["width"], layer.cm["height"]) == (W, H)
                and not (a.match_grade or a.retinex_detail)
            ):
                # No warp, grading, blending or RGB conversion in this path.
                result = f
                continue
            g = layer.pixels(f, r)
            if mode == "direct":
                if a.match_grade:
                    g = layer.grade(cs.rgb(q), g, None)
                if a.retinex_detail:
                    g = encode(
                        retinex(
                            decode(cs.rgb(q), cs.trc), decode(g, cs.trc), a.restore_detail, a.albedo_mode
                        ),
                        cs.trc,
                    )
                result = cs.planes(g)
                continue
            s = cs.rgb(q)
            protect = guard[sl] if guard is not None else None
            permit = fence[sl] if fence is not None else None
            indirect = fx[sl] if fx is not None else None
            if mode == "window":
                alpha = border_mask(w, h, r, (W, H), a.feather)
                fit_area = alpha < 0.85
                if fit_area.mean() < 0.08:
                    fit_area = None
            else:
                fit_area = (
                    (permit <= 0.01) if permit is not None and (permit <= 0.01).mean() > 0.12 else None
                )
            locked = a.strict and mode == "smart-seam"
            record = {}
            if locked:
                if not permit.any():
                    layer.motion.reset()
                    layer.skips.append(fi)
                    continue
                # Context must be independent of both new geometry and crossing foreground.
                fit_area = permit == 0
                if protect is not None:
                    fit_area &= protect < 0.01
                M, info = register(u8(s), u8(g), fit_area, identity_only=a.no_ecc)
                layer.registration[info["method"]] += 1
                record = {"i": fi, "layer": layers.index(layer), "fit": info}
                stats["frame_controls"].append(record)
                if not info["ok"]:
                    layer.no_reg.append(fi)
                    layer.motion.reset()
                    continue
                valid = footprint(M, h, w)
                g = clamp(apply_fit(g, M))
            elif a.no_ecc:
                layer.registration["disabled"] += 1
            else:
                M, info = fit(u8(s), u8(g), method="motion", mask=fit_area)
                layer.registration[info["method"]] += 1
                if info["ok"]:
                    g = clamp(apply_fit(g, M))
                else:
                    layer.no_reg.append(fi)
            if not a.no_grade:
                g = layer.grade(s, g, fit_area)
            if labels is not None:
                # A burned-in antialiased edge includes the old backdrop. If the candidate
                # already has a matching caption, reintroducing the edge creates a colored fringe.
                strokes = (labels[sl] > 0.5) & (s.max(axis=2) > 0.9) & (gray(s) > 0.64)
                if strokes.sum() > 20:
                    gone = strokes & (np.max(np.abs(s - g), axis=2) > 0.23) & (gray(g) < gray(s) - 0.17)
                    if gone.sum() > 0.18 * strokes.sum():
                        glyph_review.append(fi)
                    # Only rescue truly opaque interior pixels, not the old mixed edge.
                    rescue = cv.erode(strokes.astype("uint8"), np.ones((3, 3), "uint8")) * gone
                    if rescue.any():
                        protect = rescue if protect is None else np.maximum(protect, rescue)
            if locked:
                primary = focus[sl]
                alpha, regions = corridor(
                    s,
                    g,
                    permit,
                    primary,
                    indirect,
                    protect,
                    valid,
                    reach=a.reach,
                    feather=a.taper,
                    threshold=a.change_threshold,
                )
                record["corridor"] = regions
                if regions.get("limit_hits", 0) > 3:
                    problems.append(fi)
                if ((primary > 0.10) & ~valid).any():
                    problems.append(fi)
                if regions["core_pct"] > 85:
                    layer.fully_changed += 1
                # Never average RGB or use old support to write newly occluded pixels.
                # Fractional occlusion is measured on this frame and must win after transport.
                bound = alpha.copy()
                alpha = layer.motion(u8(gray(s)), alpha)
                if protect is not None:
                    alpha[protect > 0.001] = bound[protect > 0.001]
                alpha[(bound == 0) | ~valid] = 0.0
            elif mode == "smart-seam":
                alpha, regions = detect(
                    s,
                    g,
                    allowed=permit,
                    effects=indirect,
                    mirror=a.mirror_reach,
                    split=a.split_min_frac,
                    minimum=a.minimum,
                    threshold=a.change_threshold,
                    push=a.push,
                    feather=a.taper,
                    localize=a.localize,
                    focus=focus[sl] if focus is not None else None,
                )
                if regions["core_pct"] > 85:
                    layer.fully_changed += 1
                alpha = layer.motion(u8(gray(s)), alpha)
                if permit is not None:
                    alpha = np.minimum(alpha, permit)
            elif permit is not None:
                alpha *= permit
            if permit is not None and a.scope_taper:
                taper = cv.distanceTransform((permit > 0.001).astype("uint8"), cv.DIST_L2, 5)
                alpha *= 0.5 - 0.5 * np.cos(np.pi * clamp((taper - 1) / a.scope_taper))
            if alpha.max() <= 0.001:
                layer.skips.append(fi)
                layer.motion.reset()
                continue
            if not layer.full:
                # A moving crop may touch the *frame* edge. Only internal ROI boundaries count.
                sides = [
                    (x > 0, np.s_[:, :5]),
                    (x + w < W, np.s_[:, -5:]),
                    (y > 0, np.s_[:5, :]),
                    (y + h < H, np.s_[-5:, :]),
                ]
                for internal, edge in sides:
                    if internal and np.mean(np.max(np.abs(g[edge] - s[edge]), axis=2) > 0.09) > 0.13:
                        layer.clipped.append(fi)
                        break
            band = (alpha > 0.04) & (alpha < 0.96)
            if locked:
                measured = boundary_report(s, g, alpha, permit, protect, a.seam_limit)
                record["edge"] = measured
                layer.rings.append(max(measured["edge"], measured["fade"]))
                if measured["bad"] or measured["outside"]:
                    borders.append(fi)
            elif band.any():
                val = float(np.percentile(np.abs(g[band] - s[band]).max(axis=1), 95) * 255)
                layer.rings.append(val)
                if val > a.seam_limit:
                    borders.append(fi)
            layer.peak = max(layer.peak, float(alpha.mean()))
            if protect is not None and not locked:
                alpha *= 1 - protect
                alpha[protect >= 0.98] = 0
            alpha[alpha <= 0.001] = 0
            alpha[alpha >= 0.999] = 1
            active = alpha > 0
            if not active.any():
                layer.skips.append(fi)
                continue
            if reserved is not None:
                if np.any(reserved[sl] & active):
                    raise ValueError(
                        "Overlapping candidate layers: use an approved lossless first pass and replan the dependent edit"
                    )
                reserved[sl] |= active
            changed = decode(g, cs.trc)
            original = decode(s, cs.trc)
            if anchor is not None:
                # Do not bring back the old object when the last accepted turn changed it.
                anc = decode(cs.rgb(crop(anchor, r)), cs.trc)
                quiet = np.max(np.abs(anc - original), axis=2) < 0.016
                prior = blur(anc - original, 2.5)
                original = clamp(original + prior * (quiet * alpha * (1 - alpha))[..., None])
            if locked:
                # The candidate already contains the source plate at partial edges.
                # Suppress unauthorized residuals *before* any resampling. A pyramid
                # on untrusted pixels would mix color from the other side of a hand.
                z = mix(original, changed, alpha)
                z[~active] = original[~active]
            elif mode == "smart-seam":
                lx, ly, rw, rh = cv.boundingRect(active.astype("uint8"))
                rx = max(0, lx - 48)
                ry = max(0, ly - 48)
                roi = np.s_[ry : min(h, ly + rh + 48), rx : min(w, lx + rw + 48)]
                z = original.copy()
                z[roi] = pyramid(original[roi], changed[roi], alpha[roi])
            else:
                z = mix(original, changed, alpha)
            # YUV420 sample locks include every 2x2 cell touched by a protected pixel.
            planes = cs.planes(encode(z, cs.trc), q, s, active, strict=True)
            if result is orig:
                result = tuple(t.copy() for t in orig)
            dst = crop(result, r)
            for j, (zq, sq) in enumerate(zip(planes, q)):
                if reserved is None:
                    dst[j][:] = zq
                else:
                    use = zq != sq
                    dst[j][use] = zq[use]
        if any(np.any(v != u) for u, v in zip(orig, result)):
            hits.append(fi)
        yield result
    for layer in layers:
        layer.it.close()
    focuses.close()
    if not hits:
        stats["warnings"].append("EMPTY_EDIT")
    if problems:
        stats["warnings"].append("GEOMETRY_OUTSIDE_INTENT")
        stats["geometry_spans"] = spans(sorted(set(problems)))
    if any(len(l.no_reg) > (0 if a.strict else 0.2 * len(l.idx)) for l in layers):
        stats["warnings"].append("UNVERIFIED_REGISTRATION")
    if glyph_review:
        stats["caption_inspection"] = spans(glyph_review)
        stats["warnings"].append("CHECK_GLYPHS_OR_USE_EXPLICIT_OVERLAY")
    if a.preserve_text and not stats["caption_frames"]:
        stats["warnings"].append("NO_GLYPHS_DETECTED")
    if any(l.clipped for l in layers):
        stats["warnings"].append("CROP_BOUNDARY_CHANGE")
    if mode == "smart-seam" and any(l.fully_changed for l in layers):
        stats["warnings"].append("WIDESPREAD_CHANGE")
    if borders:
        stats["warnings"].append("SEAM_DISAGREEMENT")
    stats.update(
        changed_spans=spans(hits), seam_risk=spans(borders), layers=[ly.diagnostics() for ly in layers]
    )


def write_delivery(a, m, seq, stats):
    from .handoff import enforce

    stats.update(enforce(a, m))
    if a.ticket:
        from .media import frame_hash

        stats["source_yuv_sha256"] = frame_hash(a.source, m)
    root = Path(a.out_dir)
    root.mkdir(parents=True, exist_ok=True)
    cs = Color.of(m)
    require(
        not a.strict or (a.archival and a.scope_mask),
        "Strict lock requires --archival and an independently approved --scope-mask",
    )
    if a.strict:
        from .integrity import fingerprints

        stats["approved_input_hashes"] = fingerprints(a, m)
    ids(a.hard_frames, m["count"])
    web = root / "delivery_web.mp4"
    arch = root / "delivery_lossless.mp4"
    stats["assumed_color_fields"] = m["missing_color_tags"]
    inputs = [
        getattr(a, k, None)
        for k in (
            "source",
            "candidate",
            "mask",
            "new_bg",
            "old_bg",
            "scope_mask",
            "protect_mask",
            "effect_mask",
            "need_mask",
            "anchor",
            "amodal_plate",
            "recipe",
            "ticket",
            "focus_mask",
            "witness_mask",
            "candidate_record",
            "roi_meta",
        )
    ]
    for p in (web, arch):
        ensure_output(p, *inputs)
        require(
            not p.exists() or a.overwrite,
            "Use a new out-dir for each take; --overwrite only for disposable test results",
        )
    with ExitStack() as stack:
        writers = []
        for path, lossless in [(web, False), (arch, True)] if a.archival else [(web, False)]:
            write, receipt = stack.enter_context(
                export(path, m, cs, original=a.source, audio=a.audio, lossless=lossless, crf=a.crf)
            )
            writers.append(write)
            stats["archival" if lossless else "web"] = receipt
        for i, frame in enumerate(seq):
            for write in writers:
                write(frame)
            if (i + 1) % 100 == 0:
                print(f"Rendered {i + 1}/{m['count']}", file=__import__("sys").stderr, flush=True)
    if a.strict:
        require(stats["approved_input_hashes"] == fingerprints(a, m), "Mask changed during render")
    selected = arch if a.strict else web
    witness = getattr(a, "witness_mask", None)
    require(
        not (witness and a.protect_mask),
        "Choose --protect-mask or --witness-mask, or merge their review areas",
    )
    rep = audit(
        a.source,
        selected,
        root,
        hard=a.hard_frames,
        protect=witness or a.protect_mask,
        allow=a.scope_mask,
        local=stats.get("mode") == "direct" and not stats.get("global_restyle"),
        need=a.need_mask,
        effect=a.effect_mask,
        audio=a.audio,
        exact=a.strict,
        flow_audit=not a.quick,
        max_drift=a.max_drift,
        min_change=a.min_change,
    )
    if a.ticket:
        # Recheck after processing: no mid-render replacement of a mask, recipe or binding.
        second = enforce(a, m)
        require(second["approved_contract"] == stats["approved_contract"], "Plan changed during render")
    rep["render"] = stats
    rep["verified_target"] = "master" if a.strict else "viewing derivative"
    if a.strict:
        rep["master_status"] = "HOLD" if stats.get("warnings") else rep["status"]
    if stats.get("warnings"):
        rep["status"] = "HOLD"
    reasons = set(stats.get("warnings", [])) | set(rep["issues"])
    if (
        "RGB_FOOTPRINT_LEAK" in reasons
        or "LOCK_LEAK" in reasons
        or "PROTECTED_DRIFT" in reasons
        or "BROAD_DRIFT" in reasons
    ):
        next_action = (
            "check color signaling, motion alignment and coverage; do not pay to regenerate yet"
        )
    elif reasons & {"SEAM_DISAGREEMENT", "CROP_BOUNDARY_CHANGE", "UNVERIFIED_REGISTRATION"}:
        next_action = "review the disputed frames; repair crop or supply effect and focus regions; never reduce the threshold to pass"
    elif reasons & {"EMPTY_EDIT", "NO_MEASURABLE_CHANGE", "MISSING_REQUIRED", "MISSING_INDIRECT"}:
        next_action = "compare raw take to master and check witnesses first; if the raw take failed, change the guide or engine after approval"
    elif reasons:
        next_action = "inspect flagged frames and matching full-speed playback; no automatic acceptance"
    else:
        next_action = "human review: subject, motion, occlusions, entry and exit, sound"
    rep["diagnosis"] = {"next": next_action, "auto_submit": False}
    if stats.get("seam_risk"):
        rep["issues"]["SEAM_DISAGREEMENT"] = stats["seam_risk"]
    if stats.get("caption_inspection"):
        rep["issues"]["CAPTION_REVIEW"] = stats["caption_inspection"]
    rep.update(
        delivery_web=str(web),
        delivery_lossless=str(arch) if a.archival else None,
        examined=str(selected),
        manual_review="Inspect both outputs when a web derivative and archival master are requested.",
    )
    if a.strict:
        # A lossless pass cannot vouch for its lossy viewing copy.
        sibling = audit(
            a.source,
            web,
            root / "web-qc",
            hard=a.hard_frames,
            protect=witness or a.protect_mask,
            allow=a.scope_mask,
            need=a.need_mask,
            effect=a.effect_mask,
            audio=a.audio,
            flow_audit=False,
            max_drift=a.max_drift,
            min_change=a.min_change,
        )
        rep["web_qc"] = dict(
            status=sibling["status"],
            protected_worst=sibling["protected_worst"],
            issues=sibling["issues"],
        )
        if sibling["status"] == "HOLD":
            rep["status"] = "HOLD"
            rep["issues"]["WEB_DERIVATIVE_REVIEW"] = [
                span for group in sibling["issues"].values() for span in group
            ]
            rep["diagnosis"]["web"] = (
                "Inspect the web derivative separately. A preview cannot certify or invalidate native sample equality."
            )
        save(root / "audit.json", rep)
    if a.compare:
        from .review import make_proxy

        make_proxy(a.source, web, root / "compare.mp4", 720)
        rep["compare"] = str(root / "compare.mp4")
    save(root / "audit.json", rep)
    return {
        k: rep[k]
        for k in (
            "status",
            "frames",
            "fps",
            "delivery_web",
            "delivery_lossless",
            "exact_audio_match",
            "issues",
            "protected_worst",
        )
    } | dict(audit=str(root / "audit.json"), warnings=stats.get("warnings", []))


def finish(a):
    m = ready(inspect_media(a.source, hash_file=True))
    layers = [Candidate(a.candidate, a.roi_meta, a, m, 0)]
    for item in a.extra or []:
        parts = item.rsplit(":", 1)
        require(len(parts) == 2, "Extra layer format clip.mp4:roi.json")
        layers.append(Candidate(*parts, a, m, len(layers)))
    mode = (
        "smart-seam"
        if a.cmd == "smart-seam"
        else ("direct" if a.global_restyle else a.mode or ("direct" if layers[0].full else "window"))
    )
    require(
        not a.global_restyle
        or (mode == "direct" and not a.match_grade and not a.retinex_detail and not a.mode == "window"),
        "Global restyle bypasses detail, grade and masking",
    )
    require(
        mode == "direct" or not (a.retinex_detail or a.match_grade),
        "Detail/grade switches are for direct mode",
    )
    require(not (a.cmd == "smart-seam" and a.mode), "Use finish for direct or window mode")
    require(not (a.witness_mask and a.protect_mask), "Combine protection witnesses explicitly")
    if mode == "direct":
        require(
            layers[0].full and len(layers) == 1,
            "A cropped candidate cannot become a full frame by stretching it",
        )
        require(
            not (a.strict or a.protect_mask or a.scope_mask or a.preserve_text or a.anchor),
            "Direct has no masks: use smart-seam for strict locks, audit for measurement",
        )
    if mode == "window":
        require(not layers[0].full and len(layers) == 1, "Window mode needs a native crop")
    if mode != "smart-seam":
        require(
            not a.extra and not a.anchor and not a.focus_mask and not a.localize,
            "Only smart-seam supports additional layers, localizing seeds or an anchor",
        )
    if a.strict:
        require(mode == "smart-seam" or not a.ticket, "Production strict mode requires smart-seam")
    if a.strict and mode == "smart-seam":
        require(not a.scope_taper or a.scope_taper >= 1, "Scope taper is measured in native pixels")
        require(
            a.focus_mask or a.need_mask,
            "A locked edit needs independent focus or a target witness. Never infer intent from generation differences.",
        )
        require(0 < a.seam_limit <= 18, "Do not loosen a strict seam to clear QC")
        require(
            not a.anchor, "Use approved lossless parent as source; no old-pixel blend in strict mode"
        )
        require(not a.allow_resize, "No enlarging a smaller candidate in locked mode")
    require(not a.retinex_detail or not m["is_hdr"], "Use matching SDR for cross-image detail transfer")
    stats = dict(mode=mode, global_restyle=a.global_restyle, strict=a.strict)
    return write_delivery(a, m, _paste(a, layers, mode, m, stats), stats)
