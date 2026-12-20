"""Creative route contracts, not API clients. A plan never starts a paid operation."""

from __future__ import annotations

import math

from PIL import Image

from .common import aspect_ok, require, sha
from .prep import window_bounds

MUSE = "muse_video_2"
LTX = "ltx_2_5_shot_edit"
FLASH = "seedance_2_5_flash"
SEED = "seedance_2_5"
WAN = "wan_3_0"
HW = "happywan_preview"
COMPOSITE = "ltx_2_5_compositing"
OMNI = "gemini-omni-1.2-flash"
LOCAL = {
    "layers",
    "tint",
    "gain",
    "bg",
    "cleanplate",
    "decal",
    "relight-gloss",
    "glass",
    "reflection",
    "garment",
    "shadow",
}
SOURCE = {
    "swap",
    "wardrobe",
    "remake",
    "remove",
    "insert",
    "move",
    "relight",
    "restyle",
    "text",
    "background",
    "recolor",
    "repair",
    "previs",
}
SPECIAL = {
    "speech": "lipsync",
    "retake": "ltx_2_3_retake",
    "extend": "ltx_2_3_extend",
    "reframe": "ltx_2_5_reframe",
}


def validate_brief(b):
    require(isinstance(b, dict), "Brief must be a JSON object")
    for k in ("operation", "target", "change", "preserve"):
        require(b.get(k) and str(b[k]).strip(), f"Missing {k}")
    op = b["operation"]
    require(op in (LOCAL | SOURCE | set(SPECIAL) | {"rebuild"}), "Unknown edit operation")
    tags = []
    for key, member in b.get("cast", {}).items():
        tag = member.get("tag", "").strip().casefold()
        require(tag and tag not in tags, "Give every cast member a different visible tag")
        tags.append(tag)
    if "strict" in b:
        require(type(b["strict"]) is bool, "Use an explicit boolean for strict")
    if b.get("strict"):
        require(
            op not in ("previs", "restyle", "rebuild"),
            "Global/recreated work cannot guarantee untouched regions",
        )
    if b.get("model") == MUSE and not b.get("muse_v2v"):
        require(
            op == "rebuild" and b.get("accept_new_motion") is True,
            "muse_video_2 does not support video-to-video or locked edits (still-guided reconstruction only). Use seedance_2_5, happywan_preview, wan_3_0, or ltx_2_5_shot_edit for source edits, or approve operation=rebuild.",
        )
        require(
            not b.get("strict") and not b.get("preserve_performance"),
            "Use an actual source edit when timing or performance must match",
        )
    elif op == "rebuild":
        require(False, "Select Muse explicitly to enable this reconstruction route")


def plan(b, m, roi=None):
    validate_brief(b)
    op = b["operation"]
    require(
        isinstance(b.get("risks", []), list) and all(type(t) is str for t in b.get("risks", [])),
        "Use a list of risk codes",
    )
    risk = set(b.get("risks", []))
    model = b.get("model")
    n = m["count"]
    fps = m["fps"]
    w, h = m["width"], m["height"]
    dur = m["duration"]
    require(
        all(isinstance(f, int) and 0 <= f < n for f in b.get("hard_frames", [])),
        "Hard frames are local to this prepared shot",
    )
    if roi:
        require(
            roi["out_frames"] == n
            and roi["packed_dims"] == [w, h]
            and abs(roi["packed_fps"] - fps) < 0.005,
            "Packed clip and prep record disagree",
        )
    problems = []
    assist = []
    result = dict(
        operation=op,
        target=b["target"],
        change=b["change"],
        preserve=b["preserve"],
        hard_frames=b.get("hard_frames", []),
        needs=assist,
        issues=problems,
        auto_submit=False,
        scope="shot",
        cast=b.get("cast", {}),
        must_review=[
            "first and last visible samples",
            "all occlusions and re-entries",
            "indirect optical effects",
            "protected details",
            "timeline and sound",
        ],
    )
    if op in LOCAL:
        require(not model, "Local operations do not accept a generation model")
        needed = {
            "layers": ["native named masks, chronological linear-light recipe and occluder controls"],
            "glass": [
                "coverage",
                "registered old and new backplates",
                "transmission",
                "displacement if refractive",
            ],
            "garment": ["tracked grid or quad", "garment visibility", "design", "foreground holdout"],
            "reflection": ["old and new reflected patch", "receiver matte", "projected corners"],
            "bg": ["soft foreground alpha", "new plate"],
            "cleanplate": ["removal coverage", "revealed background or supplied clean plate"],
            "decal": ["RGBA artwork", "projected corners"],
            "relight-gloss": ["same-motion relit footage"],
            "tint": ["matte", "color"],
            "gain": ["matte or explicit whole frame", "exposure"],
            "shadow": ["receiver coverage", "exposure"],
        }
        assist.extend(needed[op])
        result.update(scope="deterministic", finish="local-fx", mode=op, status="PLAN")
        return result
    if op in SPECIAL:
        require(not model or model == SPECIAL[op], "Wrong action or speech route")
        return dict(
            result,
            scope="dedicated",
            model=SPECIAL[op],
            status="CONFIRM_SEPARATELY",
            finish="do not force new duration or framing through a fixed-length splice",
        )
    # Moving topology and glass need a coherent whole, not the original silhouette.
    mode = "global-restyle" if op in ("previs", "restyle") or b.get("global") else "direct"
    if b.get("strict"):
        mode = "smart-seam"
        assist.append("independent allowed and protected regions, lossless archive")
    elif (roi and not roi["full_frame"]) or (not roi and "tiny" in risk):
        mode = "window"
        assist.append("safe native crop, including motion and all receivers")
    if "tiny" in risk and not roi:
        problems.append("PREPARE_NATIVE_WINDOW")
    if risk.intersection({"glass", "mirror", "water", "chrome", "shadow", "transmission"}):
        assist.append("track each secondary receiver, including detached reflections")
    if "occlusion" in risk or op == "wardrobe":
        assist.append("front-only soft protection and turn/re-entry guides")
    if op == "remake" and len(b.get("cast", {})) > 1:
        assist.append("approve cast tags and paint interlocking people in depth order")
    if "caption" in risk:
        assist.append(
            "validate the actual glyph layer at each appearance; a white detector is not a text lock"
        )
    if "strict" in risk:
        problems.append("SET_STRICT_AS_A_BOOLEAN")
    if op in ("restyle", "previs") and mode == "window":
        problems.append("GLOBAL_NEEDS_FULL_FRAME")
    if not model:
        model = (
            SEED
            if 4 <= dur <= 30 or dur > 45
            else (HW if dur > 30 and 24 <= fps <= 60 else ("seedance_2_0" if 2 <= dur < 4 else WAN))
        )
        result["selection"] = "proposed source-edit route; confirm access, cost and intent before use"
    require(
        model
        in (
            SEED,
            "seedance_2_6",
            "seedance_2_0",
            "seedance_2_0_fast",
            "seedance_2_0_mini",
            FLASH,
            HW,
            WAN,
            "wan_3_0_prime",
            "happywan_prime",
            LTX,
            COMPOSITE,
            OMNI,
            MUSE,
        ),
        "Select a source editor, not a reference-only video generator",
    )
    result.update(
        model=model, finish=mode, source_clip=True, replace_returned_audio=True, requires_approval=True
    )
    require("seconds" not in b or type(b["seconds"]) is int, "Use whole output seconds")
    seconds = int(b.get("seconds", math.floor(dur + 0.5)))
    require(type(b.get("image_count", 0)) is int, "image_count must be an integer")
    refs = int(b.get("image_count", 0))
    require(refs >= 0, "Negative reference count")
    maxframes = n
    minimum = 0
    limit = 30
    ref_limit = 30
    if model == MUSE and not b.get("muse_v2v"):
        seconds = int(b.get("seconds", max(4, seconds)))
        require(not b.get("first_frame") or not b.get("aspect"), "Opening still supplies its own shape")
        require(4 <= seconds <= 30, "Choose a Muse take between 4 and 30 seconds")
        require(
            not (
                b.get("video_inputs")
                or b.get("audio_inputs")
                or b.get("last_frame")
                or b.get("anchor_times")
            ),
            "No guide clip, audio reference, closing lock or timed edit anchors on the Muse route",
        )
        start = b.get("first_frame", False)
        require(
            isinstance(start, bool) and not (start and refs) and refs <= 20,
            "Choose a single start OR a still board for Muse",
        )
        require(start or refs > 0, "For a reconstruction, supply an opening still or an ordered board")
        if not start:
            require(
                b.get("aspect") in ("16:9", "9:16", "21:9", "4:3", "3:4", "1:1"),
                "Set the intended reconstruction aspect",
            )
        require(not roi, "Do not send a source edit pack to the reconstruction branch")
        result.update(
            status="CONFIRM_NEW_TAKE",
            source_clip=False,
            scope="reconstruction",
            seconds=seconds,
            finish="separate_take",
            visual_input="one_start" if start else "ordered_stills",
            image_count=1 if start else refs,
            resolution="720p",
            native_sound=True,
            performance_lock=False,
            splice=False,
            aspect=None if start else b["aspect"],
        )
        assist.extend(
            [
                "approved character and wardrobe references",
                "direction of movement, contact beats and reveal order",
                "review sync before any sound replacement",
            ]
        )
        return result
    if model == MUSE and b.get("muse_v2v"):
        result["schema_preflight"] = "CHECK_LIVE_TOOL_SCHEMA_FOR_MUSE_V2V"
        result.setdefault("warnings", []).append("VERIFY_MUSE_V2V_LIVE_IN_SESSION_SCHEMA")
    resolution = b.get("resolution", "720p")
    if model not in (LTX, COMPOSITE):
        caps = {
            SEED: {"480p", "720p", "1080p", "2160p"},
            "seedance_2_6": {"720p", "1080p", "2160p"},
            "seedance_2_0": {"480p", "720p", "1080p", "2160p"},
            "seedance_2_0_fast": {"720p"},
            "seedance_2_0_mini": {"720p"},
            FLASH: {"480p", "720p"},
            MUSE: {"720p", "1080p"},
            OMNI: {"720p", "1080p", "2160p"},
        }
        if resolution not in caps.get(model, {"480p", "720p", "1080p"}):
            problems.append("UNSUPPORTED_RESOLUTION")
        result["resolution"] = resolution
        if b.get("strict") and min(w, h) > int(resolution[:-1]) and not b.get("upscale"):
            problems.append("NEED_NATIVE_SOURCE_DETAIL_OR_APPROVED_UPSCALE")
    if m.get("is_hdr"):
        problems.append("PREPARE_APPROVED_SDR_PROXY")
    if model == LTX:
        maxframes = 241
        ref_limit = 10
        if not 20 <= fps <= 30:
            problems.append("UNSUPPORTED_SHOT_RATE")
        if max(w, h) > 1920 or min(w, h) > 1080:
            problems.append("PREPARE_1080_OR_SMALLER")
        times = b.get("anchor_times", roi.get("keyframe_times", []) if roi else [])
        if times:
            require(
                len(times) <= ref_limit
                and len(times) == len(set(times))
                and times == sorted(times)
                and all(0 <= t < dur for t in times),
                "Check order, range and uniqueness of guide times",
            )
            if len(times) == 1 and times[0] != 0:
                problems.append("SINGLE_GUIDE_MUST_BE_AT_START_OR_ADD_ANOTHER")
            if refs and len(times) != refs:
                problems.append("TIMES_AND_STILLS_DISAGREE")
            result["guide_times"] = times
        elif not refs or refs != 1:
            problems.append("NEED_ORDERED_GUIDES")
        result["render_clock"] = "inherited"
    elif model == COMPOSITE:
        maxframes = math.floor(20 * fps)
        ref_limit = 0
        if not b.get("rough_composite"):
            problems.append("ROUGH_COMPOSITE_REQUIRED")
        if not (20 <= fps <= 60 and 448 <= max(w, h) <= 1280 and 256 <= min(w, h) <= 720):
            problems.append("CHECK_ROUGH_COMPOSITE_GEOMETRY")
        result["render_clock"] = "inherited"
        result["scope"] = "integrate_existing_rough"
    else:
        minimum = 4
        min_in = 4
        if model in ("seedance_2_0", "seedance_2_0_fast", "seedance_2_0_mini"):
            min_in = 1.8
            limit = 15
            ref_limit = 9
            if b.get("aspect") not in (None, "16:9", "9:16", "1:1"):
                problems.append("CHECK_ASPECT")
        if model == MUSE:
            min_in = 2
            limit = 30
            ref_limit = 20
        if model in (WAN, "wan_3_0_prime"):
            minimum = 2
            min_in = 1
            limit = 15
            ref_limit = 10
        if model in (HW, "happywan_prime"):
            minimum = 2
            min_in = 2
            limit = 45
            ref_limit = 50
            if not 24 <= fps <= 60:
                problems.append("CONFORM_WORKING_RATE_TO_24_60")
        if model == OMNI:
            minimum = 3
            min_in = 0
            limit = 15
            ref_limit = 6
            if not (
                op in ("relight", "restyle", "previs")
                and b.get("global")
                and any(aspect_ok((w, h), s) for s in [(16, 9), (9, 16)])
            ):
                problems.append("GLOBAL_WIDE_OR_VERTICAL_ONLY")
        if model == FLASH:
            ref_limit = 10
        if dur < min_in - 1e-5:
            problems.append("INPUT_TOO_SHORT_USE_OTHER_ROUTE_OR_APPROVE_TAIL_HOLD")
        if seconds < minimum and "seconds" not in b:
            seconds = minimum
        if not minimum <= seconds <= limit:
            problems.append("REPLAN_DURATION")
        if model in (WAN, "wan_3_0_prime") and dur + seconds > 30.00001:
            problems.append("COMBINED_DURATION_LIMIT")
        maxframes = math.floor(limit * fps + 0.0001)
        result["seconds"] = seconds

    if refs > ref_limit:
        problems.append("TOO_MANY_GUIDES")
    if n > maxframes:
        problems.append("SPLIT_AT_CUTS_OR_WINDOW")
        if maxframes >= 12:
            result["windows"] = window_bounds(n, maxframes, min(12, maxframes // 6))
    result["status"] = "HOLD" if problems else "CONFIRM_EDIT"
    return result


def board_info(a, result):
    if a.board:
        require(
            result["scope"] == "reconstruction" and len(a.board) == result["image_count"],
            "Use ordered stills only for the requested reconstruction and match their count",
        )
        result["board"] = []
        for i, file in enumerate(a.board):
            with Image.open(file) as im:
                require(im.size[0] > 0 and im.size[1] > 0, "Empty guide")
                im.verify()
                dims = im.size
            item = {"order": i + 1, "sha256": sha(file), "size": dims}
            if result["visual_input"] == "ordered_stills":
                item["role"] = f"@Image{i + 1}"
            else:
                item["role"] = "opening"
            result["board"].append(item)
    return {"board": result["board"]}


def handoff(a):
    from .handoff import proposal

    return proposal(a)
