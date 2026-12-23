"""Independent decoded-file checks. A technical check cannot approve creative intent."""

from __future__ import annotations

import json
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw

from .common import gray, ids, require, save, spans, u8
from .fields import field, remap
from .integrity import check_scope, island_check, native_file
from .media import frames, inspect_media, ready, same_clock, verify_audio
from .motion import flow
from .transfer import Color, cells


def _plane_max(src, dst, support):
    uv = cells(support).any(axis=(1, 3))
    amount = 0
    for a, b, m in zip(src, dst, (support, uv, uv)):
        if m.any():
            amount = max(amount, int(cv.absdiff(a, b)[m].max()))
    return amount


def _pair_view(a, b, i, out):
    # A true native crop around a strong change plus complete fit-to-tile overview.
    d = cv.absdiff(a, b)
    energy = cv.blur(d.max(axis=2), (15, 15))
    y, x = np.unravel_index(np.argmax(energy), energy.shape)
    h, w = energy.shape
    r = 224
    l = max(0, min(w - 2 * r, x - r))
    t = max(0, min(h - 2 * r, y - r))
    sl = np.s_[t : t + 2 * r, l : l + 2 * r]
    pair = np.hstack((a[sl], b[sl], np.minimum(d[sl].astype("i") * 6, 255).astype("uint8")))
    Image.fromarray(pair).save(out / f"frame_{i:06d}.png", compress_level=2)

    def tile(arr):
        s = min(278 / w, 190 / h)
        thumb = cv.resize(arr, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv.INTER_AREA)
        canvas = np.zeros((196, 284, 3), "uint8")
        p, q = thumb.shape[:2]
        canvas[(196 - p) // 2 : (196 - p) // 2 + p, (284 - q) // 2 : (284 - q) // 2 + q] = thumb
        return canvas

    strip = Image.fromarray(
        np.hstack([tile(a), tile(b), tile(np.minimum(d.astype("i") * 6, 255).astype("uint8"))])
    )
    bar = Image.new("RGB", (strip.width, 218), "#151920")
    bar.paste(strip, (0, 22))
    d = ImageDraw.Draw(bar)
    d.text((6, 4), f"SOURCE  /  f{i}", fill="#eeeeec")
    d.text((291, 4), "EXPORT", fill="#baf892")
    d.text((575, 4), "ABS RGB  x6", fill="#f7cb88")
    return bar


def audit(
    source,
    video,
    output,
    *,
    hard=None,
    protect=None,
    allow=None,
    need=None,
    effect=None,
    audio="copy",
    exact=False,
    flow_audit=True,
    min_change=3.0,
    max_drift=12.0,
    extra_frames=(),
    local=False,
):
    s = ready(inspect_media(source, hash_file=True))
    v = ready(inspect_media(video, hash_file=True))
    same_clock(s, v)
    cs, cvd = Color.of(s), Color.of(v)
    if exact:
        require(allow is not None, "Exact verification requires independently approved native scope")
        for name, f in [("scope", allow), ("protect", protect), ("need", need), ("effect", effect)]:
            native_file(f, s, name)
        require(cs == cvd, "Strict audit requires identical source and output color descriptors")
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    n = s["count"]
    sound = verify_audio(source, s, video, v, audio)
    moments = (
        set(ids(hard, n))
        | set(int(i) for i in extra_frames if 0 <= int(i) < n)
        | set(np.linspace(0, n - 1, min(8, n), dtype=int).tolist())
    )
    moments.update([0, min(1, n - 1), max(0, n - 2), n - 1])
    moments = sorted(moments)
    # Keep little resident even if a long hard interval was requested.
    thumbs = []
    rows = []
    issues = {}
    prev = None

    def flag(k, i):
        issues.setdefault(k, []).append(i)

    witnessed = 0
    mx = 0
    changed_frames = 0
    required_frames = 0
    protect_frames = 0
    effects_frames = 0
    max_flicker = 0
    rgb_peak = 0.0
    source_iter = frames(source, s)
    video_iter = frames(video, v)
    for i, (qa, qb, guard, fence, goal, secondary) in enumerate(
        zip(
            source_iter,
            video_iter,
            field(protect, s),
            field(allow, s),
            field(need, s),
            field(effect, s),
            strict=True,
        )
    ):
        if exact:
            check_scope(fence)
        A = cs.rgb(qa)
        B = cs.convert(cvd.rgb(qb), cvd)
        delta = np.max(np.abs(B - A), axis=2) * 255
        pix = int(np.count_nonzero(delta > min_change))
        changed_frames += int(pix >= 2)
        row = {"i": i, "max": round(float(delta.max()), 3), "changed_px": pix}
        row["broad_fraction"] = float(np.mean(delta[::3, ::3] > 12))
        if local and row["broad_fraction"] > 0.48:
            flag("BROAD_DRIFT", i)
        fixed = np.zeros_like(delta, bool)
        if guard is not None:
            fixed |= guard >= 0.98
            protect_frames += int((guard >= 0.98).any())
        if fence is not None:
            fixed |= fence <= 0.001
        if fixed.any():
            witnessed += 1
            if exact:
                d = _plane_max(qa, qb, fixed)
                mx = max(mx, d)
                row["protected_max_native"] = d
                rgb = float(delta[fixed].max())
                rgb_peak = max(rgb, rgb_peak)
                row["protected_rgb_max_255"] = rgb
                if rgb > 0:
                    flag("RGB_FOOTPRINT_LEAK", i)
                if d:
                    flag("LOCK_LEAK", i)
            else:
                change = delta[fixed]
                d = float(np.percentile(change, 99.5))
                row["protected_p995"] = round(d, 3)
                mx = max(mx, d)
                if d > max_drift:
                    flag("PROTECTED_DRIFT", i)
        for key, witness in [("required", goal), ("indirect", secondary)]:
            if witness is None:
                continue
            region = (witness > 0.1) & ~fixed
            if (
                exact
                and (
                    (witness > 0.1)
                    & (fence == 0)
                    & ~(guard >= 0.98 if guard is not None else np.zeros_like(fixed))
                ).any()
            ):
                flag("WITNESS_OUTSIDE_SCOPE", i)
            if (
                region.sum() < 16
                and (witness > 0.1).any()
                and guard is not None
                and ((witness > 0.1) & (guard >= 0.98)).any()
            ):
                row[key + "_occluded"] = True
            elif region.any():
                if exact:
                    report = island_check(region, delta, min_change, guard)
                    row[key + "_clusters"] = report
                    if report["missed"]:
                        flag("MISSING_" + key.upper() + "_ISLAND", i)
                if key == "required":
                    required_frames += 1
                else:
                    effects_frames += 1
                diff = delta[region]
                row[key + "_p90"] = round(float(np.percentile(diff, 90)), 3)
                if row[key + "_p90"] < min_change:
                    flag("MISSING_" + key.upper(), i)
        if flow_audit:
            size = (
                min(384, s["width"]),
                max(16, round(min(384, s["width"]) * s["height"] / s["width"])),
            )
            ga = cv.resize(u8(gray(A)), size, interpolation=cv.INTER_AREA)
            gb = cv.resize(u8(gray(B)), size, interpolation=cv.INTER_AREA)
            signal = cv.resize((B - A) * 255, size, interpolation=cv.INTER_AREA)
            current_a = cv.resize(A * 255, size, interpolation=cv.INTER_AREA)
            current_b = current_a + signal
            small_fixed = cv.resize(fixed.astype("uint8"), size, interpolation=cv.INTER_NEAREST) > 0
            if prev is not None:
                pa, pb, res, prev_a, prev_b, prev_fixed = prev
                motion = float(cv.absdiff(ga, pa).mean())
                new_motion = float(cv.absdiff(gb, pb).mean())
                if motion > 2.0 and new_motion < 0.12:
                    flag("POSSIBLE_FREEZE", i)
                if motion > 36:
                    row["cut_or_flash"] = True
                elif min(ga.shape) > 12:
                    rev, confidence = flow(pa, ga)
                    past = remap(res, rev, black=True)
                    warped_fixed = remap(prev_fixed.astype("f"), rev, black=True) > 0.2
                    occ_edge = (
                        cv.dilate(
                            (small_fixed ^ prev_fixed | (small_fixed ^ warped_fixed)).astype("uint8"),
                            np.ones((7, 7), "uint8"),
                        )
                        > 0
                    )
                    gx_f = cv.Sobel(rev[..., 0], cv.CV_32F, 1, 0)
                    gy_f = cv.Sobel(rev[..., 1], cv.CV_32F, 0, 1)
                    smooth_flow = np.hypot(gx_f, gy_f) < 1.8
                    photo_ok = cv.absdiff(ga, remap(pa, rev, black=True)) < 16
                    active = (
                        (confidence > 0.80)
                        & (~occ_edge)
                        & smooth_flow
                        & photo_ok
                        & (np.maximum(np.abs(signal).max(axis=2), np.abs(past).max(axis=2)) > 3)
                    )
                    if occ_edge.any():
                        row["occlusion_transition_px"] = int(occ_edge.sum())
                    if active.sum() >= 10:
                        val = float(np.percentile(np.abs(signal - past).max(axis=2)[active], 90))
                        max_flicker = max(max_flicker, val)
                        row["motion_compensated_p90"] = round(val, 3)
                        if val > 34:
                            sa = np.abs(current_a - remap(prev_a, rev, black=True)).max(axis=2)[active]
                            sb = np.abs(current_b - remap(prev_b, rev, black=True)).max(axis=2)[active]
                            row["temporal_challenge"] = {
                                key: round(float(np.percentile(v, 90)), 3)
                                for key, v in [
                                    ("source_p90", sa),
                                    ("output_p90", sb),
                                    ("excess_p90", np.maximum(0, sb - sa)),
                                ]
                            }
                            flag("INSPECT_TEMPORAL_SPIKE", i)
            prev = (ga, gb, signal, current_a, current_b, small_fixed)
        if i in moments:
            tile = _pair_view(u8(A), u8(B), i, out)
            if len(thumbs) < 12:
                thumbs.append(tile)
        rows.append(row)
    if not changed_frames:
        flag("NO_MEASURABLE_CHANGE", 0)
    if allow and not witnessed:
        flag("EMPTY_OUTSIDE_CONTROL", 0)
    if need and not required_frames:
        flag("EMPTY_REQUIRED_MASK", 0)
    if effect and not effects_frames:
        flag("EMPTY_EFFECT_MASK", 0)
    if protect and not protect_frames:
        flag("NO_OPAQUE_HOLDOUT", 0)
    tri = Image.new("RGB", (852, len(thumbs) * 218), "black")
    for i, t in enumerate(thumbs):
        tri.paste(t, (0, i * 218))
    tri.save(out / "qa_triage.jpg", quality=96)
    (out / "frames.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    from .common import sha

    measure_hash = sha(out / "frames.jsonl")
    groups = {k: spans(v) for k, v in issues.items()}
    hold = bool(issues) if exact else any(k != "INSPECT_TEMPORAL_SPIKE" for k in issues)
    report = dict(
        status="HOLD" if hold else "REVIEW",
        frames=n,
        dimensions=[s["width"], s["height"]],
        fps=s["fps"],
        duration=v["duration"],
        artifact_sha256=v["sha256"],
        source_sha256=s["sha256"],
        audio=sound,
        exact_audio_match=sound["exact"],
        issues=groups,
        interval_convention="zero based, stop exclusive",
        measurements="frames.jsonl",
        measurements_sha256=measure_hash,
        samples=moments,
        changed_frames=changed_frames,
        required_frames=required_frames,
        indirect_frames=effects_frames,
        exact_decoder_rgb_max_255=rgb_peak if exact else None,
        decoder="miracle linear-interpolated chroma reconstruction, not arbitrary playback filters",
        protected_metric=(
            "all native Y and shared UV samples"
            if exact
            else "99.5 percentile peak RGB channel, /255 code units"
        )
        if (protect or allow)
        else "not independently measured",
        protected_worst=round(mx, 4) if (protect or allow) else None,
        motion_compensated_worst_p90=round(max_flicker, 3) if flow_audit else None,
        semantic_approval=False,
    )
    return save(out / "audit.json", report)


def audit_command(a):
    if a.transition_report or a.decisions:
        from .checkpoints import challenge

        require(
            a.transition_report and a.decisions,
            "Supply both the actual report and an explicit user decision",
        )
        return challenge(a)
    return audit(
        a.source,
        a.candidate,
        a.out_dir,
        hard=a.hard_frames,
        protect=a.protect_mask,
        allow=a.scope_mask,
        need=a.need_mask,
        effect=a.effect_mask,
        audio=a.audio,
        exact=a.exact,
        flow_audit=not a.quick,
        min_change=a.min_change,
        max_drift=a.max_drift,
        local=a.local,
    )
