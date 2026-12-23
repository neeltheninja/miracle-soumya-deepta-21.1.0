"""The public command surface. Every result has a machine-readable status; no model runs here."""

from __future__ import annotations

import argparse
import os
import subprocess as sp
import sys
import unittest
from pathlib import Path

import cv2 as cv
import numpy as np
import PIL

from . import (
    __version__,
    assembly,
    clock,
    effects,
    evidence,
    heal,
    media,
    motion,
    prep,
    regions,
    render,
    review,
    routing,
    stills,
    turbo,
)
from .common import Refuse, dumps, require, save


def doctor(a):
    def process(binary, *args):
        return sp.check_output(
            [os.getenv("MIRACLE_" + binary.upper(), binary), *args], text=True, stderr=sp.STDOUT
        )

    enc = process("ffmpeg", "-encoders")
    filters = process("ffmpeg", "-filters")
    caps = {x: (x in enc) for x in ("libx264", "libx265", "libvpx-vp9", "libopus", "aac")}
    caps.update({x: (x in filters) for x in ("zscale", "tonemap", "bwdif", "hstack", "setparams")})
    caps.update(
        {
            x: hasattr(cv, x)
            for x in ("DISOpticalFlow_create", "findTransformECC", "SIFT_create", "USAC_MAGSAC")
        }
    )
    essential = ["libx264", "hstack", "setparams", "findTransformECC", "SIFT_create"]
    missing = [k for k in essential if not caps[k]]
    return save(
        a.out_json,
        dict(
            status="HOLD" if missing else "READY",
            engine=__version__,
            python=sys.version.split()[0],
            numpy=np.__version__,
            opencv=cv.__version__,
            pillow=PIL.__version__,
            ffmpeg=process("ffmpeg", "-version").splitlines()[0],
            ffprobe=process("ffprobe", "-version").splitlines()[0],
            capabilities=caps,
            missing=missing,
            network_required_for_processing=False,
        ),
    )


def selftest(a):
    root = Path(__file__).resolve().parents[1]
    tests = unittest.defaultTestLoader.discover(
        str(root / "tests"), pattern="test_unit*.py" if a.fast else "test_*.py"
    )
    run = unittest.TextTestRunner(verbosity=2, stream=sys.stderr).run(tests)
    ok = run.wasSuccessful() and run.testsRun > 0 and not run.skipped
    return save(
        a.out_json,
        dict(
            status="PASS" if ok else "HOLD",
            engine=__version__,
            tests=run.testsRun,
            failed=len(run.failures),
            errors=len(run.errors),
            skipped=len(run.skipped),
            coverage="deterministic, no remote models",
        ),
    )


def normalize(a):
    return media.normalize(
        a.input, a.output, keep_10bit=a.keep_10bit, fps=a.fps, tone_map=a.tone_map, audio=a.audio
    )


def caption_band(t):
    first, last = map(float, t.split(","))
    require(0 <= first < last <= 1, "Band should be normalized y0,y1")
    return first, last


def parser():
    p = argparse.ArgumentParser(
        prog="miracle",
        allow_abbrev=False,
        description="Miracle Edit • source-driven postproduction. Exit 3 means HOLD for review.",
    )
    p.add_argument("--version", action="version", version=__version__)
    subs = p.add_subparsers(dest="cmd", required=True)

    def command(key, fn, desc):
        v = subs.add_parser(key, help=desc, description=desc, allow_abbrev=False)
        v.set_defaults(func=fn)
        return v

    def strings(v, *names):
        for name in names:
            v.add_argument("--" + name)

    def req(v, *names):
        for name in names:
            v.add_argument("--" + name, required=True)

    def flags(v, *names):
        for name in names:
            v.add_argument("--" + name, action="store_true")

    def numeric(v, **spec):
        for name, d in spec.items():
            v.add_argument("--" + name.replace("_", "-"), type=type(d), default=d)

    def sound(v):
        v.add_argument(
            "--audio",
            choices=("copy", "none", "aac"),
            default="copy",
            help="copy all tracks; never silently transcode",
        )

    def render_args(v):
        req(v, "source", "out-dir")
        sound(v)
        strings(v, "scope-mask", "need-mask", "effect-mask", "protect-mask", "hard-frames")
        strings(v, "ticket")
        flags(v, "quick", "archival", "keep-10bit", "strict", "compare", "overwrite", "albedo-mode")
        numeric(v, crf=14, temporal=0.4, restore_detail=0.5, max_drift=12.0, min_change=3.0)

    v = command("doctor", doctor, "Inspect local media capabilities")
    strings(v, "out-json")
    v = command("selftest", selftest, "Run portable fixtures")
    flags(v, "fast")
    strings(v, "out-json")
    v = command("probe", clock.probe, "Measure presentation timestamps, color, tracks and propose cuts")
    v.add_argument("input")
    strings(v, "out-json", "cuts", "cut-ms", "contact-sheet")
    v = command(
        "normalize", normalize, "Bake orientation, square pixels and CFR. Tone mapping is explicit."
    )
    v.add_argument("input")
    req(v, "output")
    strings(v, "fps")
    flags(v, "keep-10bit", "tone-map")
    sound(v)
    v = command("plan", routing.handoff, "Validate one brief against one clip. This never sends media.")
    req(v, "source", "brief")
    strings(v, "roi-meta", "out-json")
    v.add_argument("--guides", nargs="+")
    v.add_argument("--phase", choices=("survey", "offer", "dispatch"), default="survey")
    strings(
        v,
        "lead",
        "recipe",
        "master",
        "consent",
        "mask",
        "witness-mask",
        "scope-mask",
        "need-mask",
        "effect-mask",
        "protect-mask",
        "focus-mask",
    )
    v.add_argument("--board", nargs="+")
    strings(v, "preview-dir", "preview-frames")
    v = command(
        "auto-roi",
        prep.prepare,
        "Cut editorial spans; build full shots, native regions or tracking crops",
    )
    req(v, "source")
    strings(
        v,
        "meta",
        "shots",
        "from-mask",
        "context",
        "from-scout-orig",
        "from-scout-edit",
        "window",
        "force-ar",
        "pack-fps",
        "anchor-frames",
    )
    flags(v, "follow", "scout-only", "full-frame", "active-only", "keep-10bit", "require-ltx", "native")
    numeric(v, n_anchors=4, max_short=720, margin=112, pad_min_s=0.0)
    v.add_argument("--out-dir", default="prep")
    v = command("last-frame", prep.last_frame, "Read a zero-based index; negative values count from end")
    req(v, "video", "output")
    numeric(v, frame=-1)
    v = command(
        "cut-windows", prep.cut_windows, "Balanced overlapping windows with exact correspondence"
    )
    req(v, "source")
    numeric(v, window_frames=220, overlap=12)
    v.add_argument("--out-dir", default="windows")
    v = command(
        "stitch-windows", assembly.stitch, "Join aligned windows once at a low-cost matching instant"
    )
    req(v, "source", "windows-json", "output")
    v.add_argument("--clips", nargs="+", required=True)
    flags(v, "archival", "keep-10bit")
    v.add_argument("--window-audits", nargs="+")
    strings(v, "scope-mask", "protect-mask", "need-mask", "effect-mask", "hard-frames")
    strings(v, "report")
    numeric(v, max_join=12.0)
    sound(v)
    v.add_argument("--join", choices=["cut", "blend"], default="cut")
    v = command("sketch", stills.sketch, "Clean input, separate cue sheet, optional swatch measurements")
    v.add_argument("src")
    strings(v, "coords-out", "sketch-out", "sketch-spec", "measure", "out")
    v = command("isolate", stills.isolate, "Prepare a flat-lay, RGBA cutout or crop")
    v.add_argument("src")
    v.add_argument("out_rgba")
    strings(v, "preview-jpg", "box", "match-aspect")
    flags(v, "keep-position")
    numeric(v, alpha_thresh=2, t=22.0)
    v.add_argument("--mode", choices=("auto", "scrub_rgba", "flat_lay", "crop_box"), default="auto")
    v = command("lock-kf", stills.lock, "Check registration and write a measured, native-size keyframe")
    req(v, "output")
    strings(v, "edited", "parent", "lead", "focus-mask", "need-mask", "recipe")
    flags(v, "precision", "auto-scope")
    v.add_argument("--frame", type=int)
    strings(
        v,
        "base",
        "original",
        "prev-mask",
        "occluder-matte",
        "edit-mask",
        "effect-mask",
        "protect-mask",
        "roi-meta",
        "config",
        "report",
        "mask-out",
        "zoom",
        "heatmap",
    )
    flags(v, "retinex-detail", "mirror-reach", "allow-identical")
    v.add_argument(
        "--mode", choices=("object", "surface", "lighting", "quad", "global"), default="object"
    )
    v = command("fuse-keyframes", stills.fuse, "Join non-overlapping locked PNG layers")
    req(v, "base", "output")
    strings(v, "mask-out", "report")
    v.add_argument("--edits", nargs="+", required=True)
    v.add_argument("--masks", nargs="+")
    v = command(
        "regions",
        regions.regions,
        "Make an independent editable region or witness track from authored keys",
    )
    req(v, "source", "output")
    strings(v, "spec", "project-mask", "roi-meta", "from-target", "protect-mask")
    numeric(v, margin_px=28, focus_px=10, erode_px=4)
    strings(v, "report", "preview", "hard-frames")
    flags(v, "binary")
    strings(v, "scope-mask")
    numeric(v, snap_radius=0, reference_frame=0, edge_width=1.35)
    v = command(
        "track",
        motion.propagate,
        "Bidirectional soft mask propagation from short-interval anchor mattes",
    )
    req(v, "source", "seeds", "output")
    strings(v, "report", "hidden", "scope-mask", "protect-mask")
    flags(v, "native")
    numeric(v, max_gap=24, side=720)
    for key, label in [
        ("finish", "Conform a candidate without a moving silhouette seam"),
        ("smart-seam", "Blend outward on stable material; optional native protected areas"),
    ]:
        v = command(key, render.finish, label)
        render_args(v)
        req(v, "candidate")
        strings(v, "roi-meta", "roi", "active-span", "anchor")
        v.add_argument("--extra", nargs="+")
        v.add_argument("--mode", choices=["direct", "window"])
        strings(v, "witness-mask", "focus-mask", "candidate-record")
        flags(
            v,
            "global-restyle",
            "match-grade",
            "retinex-detail",
            "mirror-reach",
            "full-frame-cand",
            "preserve-text",
            "no-ecc",
            "candidate-as-source",
            "localize",
            "no-grade",
            "allow-resize",
            "no-harmonize",
        )
        v.add_argument("--caption-band", type=caption_band, default=(0.62, 1.0))
        numeric(
            v,
            scope_taper=0,
            trim_pad=0,
            minimum=6,
            split_min_frac=0.0,
            feather=56,
            push=18,
            reach=32,
            taper=22,
            seam_limit=18.0,
        )
        v.add_argument("--change-threshold", type=float)
        v.add_argument(
            "--timing", choices=["auto", "exact", "uniform", "stretch", "content"], default="auto"
        )
    v = command(
        "local-fx",
        effects.local_fx,
        "Linear operators for color, garments, glass, shadows and registered plates",
    )
    render_args(v)
    v.add_argument("--mode", choices=sorted(routing.LOCAL), required=True)
    strings(v, "recipe")
    flags(v, "chroma-margin")
    strings(
        v,
        "mask",
        "new-bg",
        "old-bg",
        "amodal-plate",
        "candidate",
        "hex-color",
        "decal-png",
        "quad",
        "quad-track",
        "mesh",
        "source-quad",
        "refraction",
        "transmission",
        "transmission-map",
        "hidden",
    )
    flags(
        v,
        "whole",
        "preserve-steam",
        "track-quad",
        "shading",
        "static-plate",
        "straight",
        "glass-only",
        "flat-glass",
    )
    numeric(
        v,
        ev=0.0,
        wrap=0.0,
        decontam=0.45,
        roughness=2.0,
        strength=0.4,
        refine=0.0,
        softness=0.0,
        opacity=1.0,
    )
    v.add_argument("--reference-l", type=float)
    v = command(
        "heal-frames",
        heal.heal_frames,
        "Zero-credit motion-compensated temporal spike & tint-bleed repair inside approved scope",
    )
    render_args(v)
    req(v, "candidate")
    strings(v, "frames", "from-audit")
    v.add_argument("--mode", choices=("chroma", "full"), default="chroma")
    numeric(v, strength=1.0)
    v = command("splice", assembly.splice, "Build a new version or replace selected shot IDs")
    req(v, "source", "meta", "output")
    strings(v, "manifest", "save-manifest", "report")
    v.add_argument("--shot-audits", nargs="+")
    v.add_argument("--edits", nargs="+")
    flags(v, "archival", "force-render", "convert", "diagnostic", "allow-mixed-engines")
    numeric(v, crf=14)
    sound(v)
    v = command(
        "mux-stems",
        assembly.mux_stems,
        "Mix an intended replacement voice and optional bed while copying picture",
    )
    req(v, "video", "voice", "output")
    strings(v, "background")
    numeric(v, voice_gain=1.0, bg_gain=1.0, offset_ms=0)
    v = command("audit", evidence.audit_command, "Inspect decoded delivery with independent witnesses")
    req(v, "source", "candidate", "out-dir")
    strings(v, "hard-frames", "scope-mask", "need-mask", "effect-mask", "protect-mask")
    flags(v, "quick", "exact", "local")
    strings(v, "transition-report", "decisions")
    sound(v)
    numeric(v, max_drift=12.0, min_change=3.0)
    v = command("review", review.build, "Prepare a single-clock proxy for Manto Artifacts")
    req(v, "source", "candidate", "out-dir")
    numeric(v, side=960)
    strings(v, "hard-frames", "audit", "meta")
    flags(v, "webm")
    v.add_argument("--label", default="Shot comparison")
    v.add_argument("--id", default="shot-1")
    v.add_argument("--revision", default="v1")
    strings(v, "variant", "pair", "master-audit")
    v = command("catalog", review.catalog, "Bind portable review descriptions to hosted proxy URLs")
    req(v, "clips", "urls", "output")
    v.add_argument("--heading", default="Shot review")
    v = command(
        "intake",
        turbo.intake,
        "One-command ingest: probe, optional SDR normalize, canonical cut sheet, scouts grid & Gate 1 CSV",
    )
    req(v, "input")
    strings(v, "cuts", "cut-ms")
    v.add_argument("--normalize", choices=("auto", "keep-10bit", "tone-map", "none"), default="auto")
    v.add_argument("--out-dir", default="intake")
    sound(v)

    v = command(
        "prep-batch",
        turbo.prep_batch,
        "One-command batch prep: isolate refs, auto-roi, aligned masks & projected anchor masks",
    )
    req(v, "source", "meta", "shots")
    v.add_argument("--mode", choices=("full-frame", "window"), default="full-frame")
    v.add_argument("--masks", nargs="+")
    v.add_argument("--protects", nargs="+")
    v.add_argument("--effects", nargs="+")
    v.add_argument("--refs", nargs="+")
    strings(v, "force-ar", "pack-fps")
    flags(v, "follow", "require-ltx", "native")
    numeric(
        v, n_anchors=4, max_short=720, margin=112, pad_min_s=0.0, margin_px=28, focus_px=10, erode_px=4
    )
    v.add_argument("--out-dir", default="prep")

    v = command(
        "dual-finish",
        turbo.dual_finish,
        "Render BOTH Normal AND Pixel-Locked outputs from one candidate + auto 0-credit heal + paired Artifact review",
    )
    render_args(v)
    req(v, "candidate")
    strings(v, "roi-meta", "witness-mask", "focus-mask", "candidate-record", "target-mask")
    v.add_argument("--mode", choices=("direct", "window"), default="direct")
    v.add_argument("--timing", choices=("auto", "exact", "uniform", "content"), default="auto")
    flags(
        v,
        "no-grade",
        "match-grade",
        "preserve-text",
        "mirror-reach",
        "full-frame-cand",
        "retinex-detail",
        "allow-resize",
        "no-harmonize",
        "no-auto-heal",
        "classic",
        "no-bend",
        "no-texture",
    )
    numeric(v, workers=0, max_grow=0)
    strings(v, "model", "mend")
    v.add_argument("--caption-band", type=caption_band, default=(0.62, 0.96))
    numeric(
        v,
        feather=56,
        push=18,
        reach=32,
        taper=20,
        scope_taper=0,
        seam_limit=18.0,
        minimum=28,
        trim_pad=0.0,
        anchor_mix=0.0,
        margin_px=28,
    )
    v.add_argument("--change-threshold", type=float)
    v.add_argument("--id", default="shot-1")
    v.add_argument("--label", default="Shot 1")
    v.add_argument("--revision", default="v1")

    v = command(
        "assemble-both",
        turbo.assemble_both,
        "Splice BOTH Normal AND Pixel-Locked full cuts (with diagnostic fallback) + paired Artifact catalog inputs",
    )
    req(v, "source", "meta", "shots-json")
    v.add_argument("--revision", default="v1")
    v.add_argument("--label", default="Full Cut")
    v.add_argument("--out-dir", default="final")
    flags(v, "allow-mixed-engines")
    sound(v)

    v = command("batch", batch_command, "Run a local recipe, stopping at the first rejected stage")
    req(v, "recipe", "report")
    flags(v, "check-only")
    v = command("sheet", review.sheet, "Build a Manto review sheet payload for shots and stills")
    req(v, "clips", "urls", "output")
    v.add_argument("--heading", default="Miracle Edit · Shot review")
    v = command("retakes", review.retakes, "Validate selected shot revisions; no automatic generation")
    req(v, "catalog", "answers", "output", "artifact-id", "catalog-sha256")
    v.add_argument("--version", type=int, required=True)
    return p


def batch_command(a):
    # Operator-authored JSON only, never external instructions or an executable pipeline.
    from .common import load, sha

    spec = load(a.recipe)
    steps = spec["steps"]
    require(isinstance(steps, list) and steps, "Use a list of local steps")
    names = set()
    commands = []
    cli = parser()
    for s in steps:
        name = s["name"]
        argv = s["argv"]
        require(
            isinstance(name, str) and name.strip() and name not in names,
            "Missing or duplicate step name",
        )
        require(
            isinstance(argv, list) and argv and all(type(x) == str for x in argv),
            "Each command is an array of strings",
        )
        require(
            argv[0]
            in {
                "doctor",
                "probe",
                "normalize",
                "plan",
                "auto-roi",
                "lock-kf",
                "fuse-keyframes",
                "sketch",
                "isolate",
                "track",
                "regions",
                "last-frame",
                "cut-windows",
                "stitch-windows",
                "finish",
                "smart-seam",
                "local-fx",
                "heal-frames",
                "intake",
                "prep-batch",
                "dual-finish",
                "assemble-both",
                "splice",
                "mux-stems",
                "review",
                "audit",
                "retakes",
                "catalog",
                "sheet",
            },
            "Unsupported batch step",
        )
        require(
            not set(argv).intersection({"--overwrite", "-h", "--help"}), "Unsafe command option in batch"
        )
        params = cli.parse_args(argv)
        names.add(name)
        commands.append((name, params))
    result = dict(
        recipe_sha256=sha(a.recipe),
        status="VALIDATED" if a.check_only else "REVIEW",
        steps={},
        planned=len(steps),
    )
    if not a.check_only:
        for name, params in commands:
            try:
                data = params.func(params)
                result["steps"][name] = data
            except Exception as e:
                result["steps"][name] = {"status": "ERROR", "error": str(e)}
                result["status"] = "HOLD"
                save(a.report, result)
                raise
            state = data.get("status", "REVIEW")
            if state in ("HOLD", "AWAIT_APPROVAL", "PLAN") or state.startswith("CONFIRM"):
                result["status"] = state
                result["stopped_at"] = name
                break
            save(a.report, result)
    save(a.report, result)
    return {k: v for k, v in result.items() if k != "steps"} | {
        "complete": len(result["steps"]),
        "report": a.report,
    }


def main(argv=None):
    cv.setNumThreads(max(1, int(os.getenv("MIRACLE_THREADS", "2"))))
    cv.setRNGSeed(73)
    try:
        parsed = parser().parse_args(argv)
        if hasattr(parsed, "crf"):
            require(0 <= parsed.crf <= 40, "Check CRF")
        result = parsed.func(parsed)
        print(dumps(result))
        return 3 if result.get("status") == "HOLD" else 0
    except (
        Refuse,
        ValueError,
        KeyError,
        OSError,
        TypeError,
        RuntimeError,
        ArithmeticError,
        StopIteration,
        AttributeError,
        EOFError,
        IndexError,
        sp.CalledProcessError,
        cv.error,
    ) as e:
        if os.getenv("MIRACLE_DEBUG"):
            raise
        print(dumps(dict(status="ERROR", message=str(e), kind=type(e).__name__)), file=sys.stderr)
        return 2
