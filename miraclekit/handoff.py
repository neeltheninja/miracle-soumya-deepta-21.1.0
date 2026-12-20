"""Review-first plan and signed-off handoff. Local checks do NOT grant a cloud call or prove consent.

Use digests for reproducibility, not authentication. Never assume approval from a file's existence.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import routing as r
from .common import aspect_ok, ids, load, require, save, sha
from .fields import field
from .grade import Stack, stamps
from .integrity import check_scope, native_file
from .media import frames, inspect_media, ready
from .precision import read_guide
from .prep import frame_png
from .transfer import Color

PIX = "pixel_locked"
NORMAL = "normal"
MASKS = ("scope_mask", "protect_mask", "need_mask", "focus_mask", "effect_mask", "mask", "witness_mask")
NAMED = {r.LTX, r.COMPOSITE, r.FLASH, "seedance_2_6", r.MUSE, "happywan_prime", *r.SPECIAL.values()} - {
    "lipsync"
}
PHYSICAL = {"water", "mirror", "transmission", "reflection", "glass", "chrome", "shadow", "spill"}
OCCLUDED = {"overlap", "subtitle", "caption", "hand", "face", "occlusion", "hair", "strap"}
CAPS = {
    r.SEED: 30,
    "seedance_2_6": 30,
    r.FLASH: 10,
    r.LTX: 10,
    r.HW: 50,
    "happywan_prime": 50,
    r.WAN: 10,
    "wan_3_0_prime": 10,
    r.OMNI: 6,
    "seedance_2_0": 9,
    "seedance_2_0_fast": 9,
    "seedance_2_0_mini": 9,
    r.MUSE: 20,
}


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, allow_nan=False, separators=(",", ":"), sort_keys=True).encode()
    ).hexdigest()


def advise(b, m):
    op = b["operation"]
    risks = set(b.get("risks", []))
    d = m["duration"]
    fps = m["fps"]
    shape = (
        op
        in {"remake", "wardrobe", "swap", "insert", "move", "background", "previs", "restyle", "rebuild"}
        or "topology" in risks
    )
    can_grade = op in {"recolor", "relight", "layers", "tint", "gain", "shadow"} and not shape
    global_only = b.get("global") or op in {"rebuild", "restyle", "previs", *r.SPECIAL}
    locally = op in r.LOCAL or can_grade
    locked = not global_only and (
        locally or bool(risks & {"caption", "logo", "fixed", "witness", "text"})
    )
    steps = []
    if can_grade:
        steps.append(
            "Try named color and light groups on the measured matte first. No synthesized geometry."
        )
    elif op in r.LOCAL:
        steps.append(
            "Check explicit plates, tracks and control geometry. Refuse missing inputs instead of hallucinating them."
        )
    elif op in {"text", "remove"}:
        steps.append(
            "Try measured planar artwork or registered clean-plate evidence first; curved or disoccluded detail needs more evidence."
        )
    if "tiny" in risks:
        steps.append(
            "Inspect at 1:1; use native windows only if motion, receivers and the quiet margin fit."
        )
    if risks & PHYSICAL:
        steps.append(
            "Independent receiver witness per mirror/shadow; register under-glass plates. Never flip a silhouette."
        )
    if risks & OCCLUDED:
        steps.append("Front-only holdouts; break propagation and re-key on crossing or re-entry.")
    if shape:
        steps.append(
            "Envelope must cover both the old and new extents. Avoid silhouette cutouts. Normal often looks better when topology changes."
        )
    if m.get("is_hdr") or m.get("depth", 8) > 8:
        steps.append("Ask color decision separately. No SDR candidate on an HDR master by relabeling.")
    if d > 30:
        steps.append(
            "Split at measured cuts. Overlaps need the identical absolute frame and approved lead in every window."
        )
    modes = {
        NORMAL: "Keep coherent motion, blur and reflections; subjects and background may drift. No per-pixel guarantee.",
        PIX: "Verify untouched samples outside a separate approved scope on a lossless master. Requires accurate moving masks, may clip spill or retain a fringe; never certifies a lossy preview.",
    }
    if global_only:
        modes[PIX] = (
            "Not compatible with this whole-shot/timeline change. Narrow the job first or use Normal."
        )
    return dict(
        recommended_preservation=PIX if locked else NORMAL,
        preservation_options=modes,
        recommended_generation="code_only" if locally else "generate",
        generation_options={
            "code_only": "Local computation with existing or authored inputs only; no model jobs. Processing time still costs.",
            "no_video": "Allow approved stills, plates or matte extraction, no generated video or video upscale.",
            "generate": "Approve a specific editor after the brief and guides. An extra take requires approval.",
        },
        decision_notes=steps,
        source_facts={
            "fps": fps,
            "frames": m["count"],
            "duration": d,
            "dims": [m["width"], m["height"]],
        },
        editor_constraints=dict(
            small_window="tiny" in risks,
            needs_holdout=bool(risks & OCCLUDED),
            needs_receiver=bool(risks & PHYSICAL),
            global_only=bool(global_only),
            can_grade=can_grade,
        ),
    )


def decisions(b, required):
    b = dict(b)
    mode = b.get("preservation")
    gen = b.get("generation")
    if b.get("upscale"):
        require(
            b["upscale"]
            in (
                "topaz_proteus_video_upscale",
                "topaz_video_upscale",
                "seedvr2_video_upscale",
                "topaz_astra_2_video_upscale",
            ),
            "Unsupported or excluded upscaler",
        )
    if required or mode is not None:
        require(
            mode in (NORMAL, PIX),
            "Ask Normal or Pixel locked separately; do not infer it from the model",
        )
    if required or gen is not None:
        require(gen in ("code_only", "no_video", "generate"), "Ask the permitted generation level")
    for k in (
        "global",
        "recurring",
        "whole",
        "prompt_only_approved",
        "chroma_margin",
        "generate_audio",
        "reviewed_scope",
        "accept_new_motion",
        "muse_v2v",
    ):
        if k in b:
            require(type(b[k]) is bool, k + " is a true/false field")
    if b.get("timing"):
        require(
            b["timing"] in ("auto", "exact", "content", "uniform"), "Never stretch a ticketed candidate"
        )
    if mode:
        require("strict" not in b or b["strict"] == (mode == PIX), "Conflicting lock choices")
        b["strict"] = mode == PIX
    if b.get("strict"):
        require(
            not b.get("global") and b["operation"] not in r.SPECIAL,
            "Strict scope incompatible with full replacement or timeline change",
        )
    if gen in ("code_only", "no_video"):
        require(
            not b.get("model")
            and not b.get("video_inputs")
            and not b.get("upscale")
            and not b.get("generate_audio"),
            "No video/model route is permitted",
        )
        if gen == "code_only":
            require(
                not any(
                    b.get(k)
                    for k in ("image_model", "extraction", "image_count", "audio_inputs", "paid_tools")
                ),
                "Code-only forbids model work",
            )
        if b["operation"] in ("recolor", "relight") and "topology" not in b.get("risks", []):
            b["operation"] = "layers"
        require(
            b["operation"] in r.LOCAL,
            "Need a measured local operator and inputs, or user permission for generation",
        )
    return b


def check_guides(paths, lead_path, res, b, info, roi, clip):
    """Always verify the real packed frame, even for generic V2V guidance."""
    require(
        roi and res.get("model") in CAPS,
        "Timed guides need a packed source edit, not a reconstruction or local render",
    )
    count = len(paths)
    require(
        1 <= count <= CAPS[res["model"]] and b.get("image_count", count) == count,
        "Actual image count exceeds cap or differs from declared count",
    )
    times = b.get("anchor_times", roi["keyframe_times"])
    require(
        len(times) == count and times == sorted(set(times)),
        "Specify exactly one increasing keyed time per guide",
    )
    records = [read_guide(p) for p in paths]
    heroes = {v["keyframe_time"]: v for v in roi["heroes"].values()}
    lead = read_guide(lead_path) if lead_path else None
    if count > 1 or b.get("recurring") or any(x.get("lead_sha256") for x in records):
        require(lead is not None, "Provide the reviewed root --lead; never chain raw edits")
    if lead:
        require(not lead.get("lead_sha256"), "Use a single canonical lead")
    wanted = {}
    for rec, t, p in zip(records, times, paths, strict=True):
        hero = heroes.get(t)
        require(
            hero
            and rec["frame"] == hero["roi_frame"]
            and rec["shot_frame"] == hero["shot_frame"]
            and rec["keyframe_time"] == t,
            "Wrong frame, shot-local timestamp or guide order",
        )
        require(
            rec["original_sha256"] == hero["sha256"]
            and rec["packed_sha256"] == info["sha256"]
            and rec["shot_sha256"] == roi["shot_sha256"],
            "Guide belongs to a different base, clock or crop",
        )
        require(
            rec["dimensions"] == [info["width"], info["height"]]
            and (Path(p).parent / rec["file"]).stat().st_size <= 14_500_000,
            "Guide dimensions or byte cap",
        )
        if res.get("finish") == "smart-seam":
            require(
                rec["mode"] != "global" and not rec.get("auto_scope"),
                "Strict smart-seam requires explicitly scoped precision guides (not global or auto-scope)",
            )
        if lead:
            require(
                (sha(p) == sha(lead_path) or rec.get("lead_sha256") == lead["sha256"]),
                "Guide does not reference the accepted canonical lead",
            )
        i = rec["frame"]
        require(
            0 <= i < roi["active_frames"] and i not in wanted and abs(i / info["fps"] - t) < 1e-5,
            "Duplicate, padded or mistimed guide",
        )
        if roi.get("visibility_areas"):
            area = roi["visibility_areas"]
            require(
                area[i] >= 0.12 * max(area) and area[i] > 0, "Guide precedes reveal or lacks coverage"
            )
        wanted[i] = rec["original_sha256"]
    spec = Color.of(info)
    with TemporaryDirectory() as tmp:
        dest = Path(tmp) / "test.png"
        for i, q in enumerate(frames(clip, info, stop=max(wanted) + 1)):
            if i in wanted:
                frame_png(q, spec, dest)
                require(sha(dest) == wanted.pop(i), "Actual packed pixels disagree with anchor root")
        require(not wanted, "Missing packed anchor frames")
    return dict(
        ordered_guides=[
            dict(frame=x["frame"], at=t, sha256=x["sha256"], report_sha256=sha(f))
            for x, t, f in zip(records, times, paths, strict=True)
        ],
        lead_sha256=lead["sha256"] if lead else records[0]["sha256"],
    )


def _masks(a, m):
    checks = {}
    for k in MASKS:
        p = getattr(a, k, None)
        if p:
            native_file(p, m, k.removesuffix("_mask"))
            checks[k] = sha(p)
    return checks


def validate_masks(a, m, strict, local, risks):
    hashes = _masks(a, m)
    if not strict:
        require(
            not a.scope_mask and not a.focus_mask,
            "For Normal use a witness or a local matte, not a promise to hold a scope",
        )
        if local:
            require(not a.witness_mask and not a.focus_mask, "Use protect on local operations")
        if not local and risks & OCCLUDED:
            require(a.witness_mask, "Normal: use a witness for named protected details")
        if not local and risks & PHYSICAL:
            require(a.effect_mask, "Record the optical change separately")
        require(local or not a.protect_mask, "Use --witness-mask to measure direct drift")
    else:
        require(
            a.scope_mask and a.need_mask and not a.witness_mask,
            "Pixel lock requires approved scope and visible need (not a drift witness)",
        )
        require(local or a.focus_mask, "Locking a generated edit requires a separate focus seed")
        if risks & OCCLUDED:
            require(a.protect_mask, "Missing actual foreground protection")
        if risks & PHYSICAL:
            require(a.effect_mask, "Identify the visible optical change area or revise the brief")
        any_need = any_focus = any_prot = any_fx = False
        for i, (scope, need, foc, prot, fx) in enumerate(
            zip(
                *(
                    field(x, m)
                    for x in (a.scope_mask, a.need_mask, a.focus_mask, a.protect_mask, a.effect_mask)
                ),
                strict=True,
            )
        ):
            check_scope(scope)
            clear = prot < 0.98 if prot is not None else np.ones_like(scope, bool)
            if not local and foc is not None and ((need > 0.1) & clear).sum() >= 16:
                require(((foc > 0.01) & clear).any(), f"No focus on visible frame {i}")
            for v in (need, foc, fx):
                if v is not None:
                    require(
                        not np.any((v > 0.01) & clear & (scope == 0)),
                        f"Intent exceeds approved scope at {i}",
                    )
            any_need |= bool(((need > 0.1) & clear).any())
            any_focus |= foc is not None and bool(((foc > 0.01) & clear).any())
            any_prot |= prot is not None and bool((~clear).any())
            any_fx |= fx is not None and bool(((fx > 0.1) & clear).any())
        require(
            any_need
            and (local or any_focus)
            and (not a.protect_mask or any_prot)
            and (not a.effect_mask or any_fx),
            "Empty control, fully blocked target or missing receiver",
        )
    return hashes


def proposal(a):
    """Legacy CLI remains a survey. A survey can never serve as a render ticket."""
    info = ready(inspect_media(a.source, hash_file=True))
    raw = load(a.brief)
    r.validate_brief(raw)
    required = a.phase != "survey"
    b = decisions(raw, required)
    roi = load(a.roi_meta) if a.roi_meta else None
    if roi:
        require(info["sha256"] == roi["packed_sha256"], "Incorrect packed clip")
    if a.guides:
        b.setdefault("image_count", len(a.guides))
    res = r.plan(b, info, roi)
    res.update(advise(raw, info))
    res.update(
        phase=a.phase,
        can_dispatch=False,
        source_sha256=info["sha256"],
        auto_submit=False,
        missing_answers=[k for k in ("preservation", "generation") if not b.get(k)],
    )
    if a.board:
        require(res["scope"] == "reconstruction", "Still board is Muse-only")
        temp = r.board_info(a, res)
        res.update(temp)
    if a.guides:
        res.update(check_guides(a.guides, a.lead, res, b, info, roi, a.source))
    require(not a.preview_frames or a.preview_dir, "Specify --preview-dir with --preview-frames")
    require(not a.preview_dir or a.phase == "offer", "Previews belong to the offer step")
    if not required or res["status"] == "HOLD":
        return save(a.out_json, res)
    local = res["scope"] == "deterministic"
    special = res["scope"] == "dedicated"
    rebuild = res["scope"] == "reconstruction"
    locked = b["preservation"] == PIX
    if not local:
        require(b["generation"] == "generate", "Remote video needs explicit generation choice")
        require(not b.get("local_args"), "No local treatment override on a hosted handoff")
        require(special or b.get("model"), "Never execute a model inferred by a survey")
        if res.get("model") in NAMED:
            require(
                b.get("named_model") == res["model"],
                "This route requires an explicit user/model-picker choice by name",
            )
    else:
        require(
            not a.guides and not a.board and not roi and b["generation"] != "generate",
            "Use no_video or code_only and the actual master for local operators",
        )
    if rebuild:
        require(a.board, "A Muse take needs the real ordered still board")
    if not local and locked and res.get("model") not in CAPS:
        require(False, "This operation has no locked guide handoff")
    if res.get("model") == r.LTX or (
        res.get("model") in CAPS and (locked or b.get("image_count") or b.get("recurring"))
    ):
        require(a.guides, "No precision guide receipts")
    if a.guides:
        require(b.get("image_count") == len(a.guides), "Check image_count")
    elif not rebuild:
        require(
            not b.get("image_count") and not b.get("anchor_times") and not a.lead,
            "Missing locked guide binding",
        )
    if not local:
        require(not a.mask, "Coverage mask belongs to a local operation")
    if special or rebuild:
        require(not roi, "Dedicated operations change media contracts; no edit pack")
    if res.get("model") in CAPS and not b.get("global") and not a.guides:
        require(
            b.get("prompt_only_approved") is True,
            "Confirm the specific unanchored normal edit or use precision anchors",
        )
    if not local and not (special or rebuild):
        require(
            roi or res["scope"] == "integrate_existing_rough" or not locked,
            "Need matching shot geometry",
        )
        require(
            not (
                b.get("video_inputs", 1) != 1
                or b.get("audio_inputs")
                or b.get("first_frame")
                or b.get("last_frame")
            ),
            "Production plan covers one video input only. Replan extra guidance before execution.",
        )
        require(b.get("generate_audio") is False, "Visual source edits use original sound")
        if res.get("model") in (r.LTX, r.COMPOSITE):
            require(
                not any(k in b for k in ("resolution", "aspect", "seconds")),
                "Do not override inherited shot geometry, length or resolution",
            )
        else:
            require(b.get("seconds") == res.get("seconds"), "Specify confirmed integer duration")
            if res.get("model") in (r.HW, "happywan_prime", r.OMNI):
                require(not b.get("aspect"), "V2V inherits shape for this model")
            else:
                ar = b.get("aspect")
                require(
                    ar in ("16:9", "9:16", "4:3", "3:4", "21:9", "1:1")
                    and aspect_ok((info["width"], info["height"]), tuple(map(int, ar.split(":")))),
                    "Unsupported aspect or aspect contradicts source",
                )
    require(not locked or local or roi, "Bind a locked candidate to a prepared shot")
    master = info
    if roi:
        require(a.master, "Pair the packed input with the native shot via --master")
        master = ready(inspect_media(a.master, hash_file=True))
        require(
            master["sha256"] == roi["shot_sha256"]
            and master["count"] == roi["shot_frames"]
            and [master["width"], master["height"]] == roi["orig_dims"],
            "Mismatched native shot",
        )
    else:
        require(not a.master, "Do not substitute a different master without prep")
    mask_hash = validate_masks(a, master, locked, local, set(b.get("risks", [])))
    if local and b["operation"] == "layers":
        require(
            not (a.focus_mask or a.mask or b.get("local_args")),
            "Use the layer masks in the recipe, not an unbound focus or coverage argument",
        )
    if b["operation"] == "layers" and locked and set(b.get("risks", [])) & PHYSICAL:
        require(a.effect_mask, "Visible secondary effect requires a witness")
    resources = {}
    if required:
        require(
            all(
                type(i) is int and 0 <= i < master["count"]
                for i in b.get("shot_hard_frames", b.get("hard_frames", []))
            ),
            "Native risk frames must be inside the shot",
        )
        if roi and not rebuild and not special:
            dims = roi["roi"][2:]
            if res["model"] in (r.LTX, r.COMPOSITE):
                require(
                    roi["packed_dims"] == dims or b.get("upscale"),
                    "Packed raster undersamples the original; choose a native crop or an approved detail route",
                )
            elif min(dims) > int(res["resolution"][:-1]):
                require(
                    b.get("upscale"), "Native source is larger; do not enlarge a weak candidate silently"
                )
    if a.recipe:
        require(b["operation"] == "layers", "Recipe does not match this operation")
        stack = Stack(a.recipe, master, locked, b.get("whole", False))
        resources = stack.hashes
    else:
        require(b["operation"] != "layers", "Provide the complete grade recipe including its masks")
    if (
        local
        and b["operation"] not in ("layers", "decal", "relight-gloss")
        and not (b["operation"] == "gain" and b.get("whole"))
    ):
        require(a.mask, "Missing coverage")
    if locked:
        require(not b.get("whole") and not b.get("global"), "Locked edits require real protected pixels")
    if local and b["operation"] != "layers":
        require(
            isinstance(b.get("local_args"), dict),
            "Bind local treatment settings including plate or artwork paths in local_args",
        )
    require(
        not b.get("chroma_margin") or (locked and b["operation"] == "layers"),
        "Margin is only for governed layers",
    )
    opts = local_specs(b.get("local_args", {}))
    if b.get("unresolved"):
        require(False, "Resolve the open questions before approval")
    require(b.get("reviewed_scope") is True, "Inspect masks and risk frames before a handoff")
    require(b.get("audio", "copy") in ("copy", "none", "aac"), "Unknown audio choice")
    contract = dict(
        schema="miracle-22",
        brief=b,
        model=res.get("model"),
        finish=res["finish"],
        master=master["sha256"],
        packed=info["sha256"],
        roi=sha(a.roi_meta) if roi else None,
        controls=mask_hash,
        assets=resources,
        options=opts,
        ordered_guides=res.get("ordered_guides", []),
        lead=res.get("lead_sha256"),
        board=res.get("board", []),
    )
    key = digest(contract)
    res.update(contract=contract, decision_sha256=key, status="AWAIT_APPROVAL")
    if a.preview_dir:
        from .checkpoints import layer_preview

        res["preview"] = layer_preview(a, master, b, key)
    if a.phase == "dispatch":
        require(a.consent, "Need the recorded gate decisions; never fabricate consent")
        ct = load(a.consent)
        require(
            ct.get("decision_sha256") == key
            and ct.get("gate1") == "approved"
            and ct.get("gate2") == "approved",
            "Approval missing, stale or for a different render",
        )
        res.update(status="CHECKED_HANDOFF", can_dispatch=True, consent_sha256=sha(a.consent))
    return save(a.out_json, res)


LOCAL_FILES = {
    "candidate",
    "new_bg",
    "old_bg",
    "amodal_plate",
    "decal_png",
    "mesh",
    "quad_track",
    "refraction",
    "transmission_map",
}
LOCAL_ARGS = LOCAL_FILES | {
    "ev",
    "hex_color",
    "flat_glass",
    "transmission",
    "strength",
    "glass_only",
    "hidden",
    "whole",
    "quad",
    "source_quad",
    "preserve_steam",
    "static_plate",
    "track_quad",
    "shading",
    "straight",
    "reference_l",
    "opacity",
    "softness",
    "roughness",
    "wrap",
    "decontam",
    "temporal",
    "refine",
    "restore_detail",
    "albedo_mode",
}


def local_specs(options):
    require(
        isinstance(options, dict) and not set(options) - LOCAL_ARGS, "Unexpected local treatment key"
    )
    return {k: (sha(v) if k in LOCAL_FILES and v else v) for k, v in options.items()}


def enforce(a, m):
    """Reject an accidental fallback to another route, clock, mask, settings or asset."""
    from .checked import bind_candidate, freeze_controls, governed

    if not a.ticket:
        require(not governed(), "Missing --ticket; survey or proposal cannot authorize a render")
        return {}
    obj = load(a.ticket)
    c = obj["contract"]
    b = c["brief"]
    require(
        obj.get("status") == "CHECKED_HANDOFF"
        and obj.get("can_dispatch") is True
        and c["schema"] == "miracle-22"
        and digest(c) == obj["decision_sha256"],
        "Not a valid dispatch receipt",
    )
    bind_candidate(a, obj)
    freeze_controls(a)
    require(c["master"] == m["sha256"], "Source changed after approval")
    require(_masks(a, m) == c["controls"], "Missing/substituted matte or witness")
    require(
        a.strict == (b["preservation"] == PIX) and a.archival and a.audio == b.get("audio", "copy"),
        "Lock, archive or audio choice changed",
    )
    require(
        not a.quick and not a.overwrite and a.min_change == 3 and a.max_drift == 12,
        "Production handoff cannot skip or relax checks",
    )
    require(
        ids(a.hard_frames, m["count"])
        == sorted(set(b.get("shot_hard_frames", b.get("hard_frames", [])))),
        "Different hard-frame inspection list",
    )
    if c["finish"] == "local-fx":
        require(
            a.cmd == "local-fx" and a.mode == b["operation"] and a.whole == b.get("whole", False),
            "Execute the approved local method only",
        )
        require(a.chroma_margin == b.get("chroma_margin", False), "Unapproved chroma margin")
        if a.mode == "layers":
            require(
                a.recipe and stamps(a.recipe) == c["assets"] and not a.hidden,
                "Different layers, source, time or masks",
            )
        else:
            from .cli import parser

            default = parser().parse_args(
                ["local-fx", "--source", str(a.source), "--out-dir", str(a.out_dir), "--mode", a.mode]
            )
            settings = {
                k: getattr(a, k)
                for k in LOCAL_ARGS
                if k in c["options"] or getattr(a, k) != getattr(default, k)
            }
            require(local_specs(settings) == c["options"], "Local treatment differs from ticket")
    else:
        require(
            a.timing == b.get("timing", "auto") and a.timing != "stretch",
            "Timing method was not approved",
        )
        actual = (
            "smart-seam" if a.cmd == "smart-seam" else "global-restyle" if a.global_restyle else a.mode
        )
        require(
            a.cmd in ("smart-seam", "finish") and actual == c["finish"],
            "Do not substitute a different finisher",
        )
        require(
            c["roi"] == (sha(a.roi_meta) if a.roi_meta else None)
            and not any(
                [
                    a.extra,
                    a.anchor,
                    a.roi,
                    a.active_span,
                    a.no_ecc,
                    a.allow_resize,
                    a.candidate_as_source,
                ]
            ),
            "Unapproved framing, execution override, additional take or resize",
        )
    return {
        "approved_contract": obj["decision_sha256"],
        "generation_policy": b["generation"],
        "preservation": b["preservation"],
        "candidate_model": c.get("model"),
    }
