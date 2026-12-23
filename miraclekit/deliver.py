"""Hosted mattes in, two certified deliverables out.

A finding blocks delivery only when the file itself is wrong: a changed locked sample, an edit that
never arrived, a wrong clock or wrong sound. Everything else is a pointer to a frame worth looking at.
"""

from __future__ import annotations

import os
import re
import subprocess as sp
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw

from . import fuse
from .common import atomic, ensure_output, ff, ids, load, require, resize, save, sha, spans, u8
from .fields import STILLS, as_float, matte_image
from .integrity import check_scope, native_file
from .media import export, frame_hash, inspect_media, raw_pipe, read_exact, ready
from .transfer import Color


def clock_index(info, m, role="matte"):
    """Master frame -> matte frame, by time. Hosts change size, rate and count without telling anyone."""
    n = m["count"]
    if info["count"] == n:
        return np.arange(n)
    gap = abs(info["duration"] - m["duration"])
    require(
        gap <= max(3.2 / m["fps"], 0.06 * m["duration"]),
        f"{role} covers {info['duration']:.2f}s of a {m['duration']:.2f}s shot. Extract it from this exact shot file.",
    )
    from fractions import Fraction

    t = (np.asarray(info["pts_ticks"], float) - info["pts_ticks"][0]) * float(Fraction(info["time_base"]))
    want = np.arange(n) / m["fps"]
    i = np.searchsorted(t, want)
    lo, hi = np.clip(i - 1, 0, len(t) - 1), np.clip(i, 0, len(t) - 1)
    return np.where(np.abs(want - t[lo]) <= np.abs(t[hi] - want), lo, hi)


def _levels(v, soft):
    if not soft:
        return np.where(v >= 128, 255, 0).astype("uint8")
    v = v.copy()
    v[v < 12] = 0
    v[v > 243] = 255
    return v


def conform_matte(path, m, dest, *, role="target", soft=False):
    """Any hosted or authored matte to native uint8 (N,)H,W on the master's clock. Returns (path, note)."""
    p = Path(path)
    require(p.is_file(), f"Missing {role} matte: {path}")
    W, H, n = m["width"], m["height"], m["count"]
    dest = ensure_output(dest, path)

    def shape_ok(w, h):
        require(abs(w * H / (h * W) - 1) <= 0.03, f"{role} matte is {w}x{h} but the shot is {W}x{H}. Use the matte of this framing.")

    if p.suffix.lower() == ".npy":
        x = np.load(p, mmap_mode="r", allow_pickle=False)
        require(x.ndim in (2, 3), f"{role}: expected H,W or N,H,W")
        h, w = x.shape[-2:]
        shape_ok(w, h)
        if (h, w) == (H, W) and (x.ndim == 2 or len(x) == n):
            return str(p), dict(role=role, native=True)
        count = 1 if x.ndim == 2 else len(x)
        require(x.ndim == 2 or abs(count - n) <= max(3, 0.06 * n), f"{role} has {count} frames for a {n}-frame shot")
        index = np.zeros(1, int) if x.ndim == 2 else np.rint(np.linspace(0, count - 1, n)).astype(int)
        with atomic(dest) as t:
            out = np.lib.format.open_memmap(t, mode="w+", dtype="uint8", shape=(len(index), H, W) if x.ndim == 3 else (1, H, W))
            for i, j in enumerate(index):
                out[i] = _levels(u8(resize(as_float(np.asarray(x[j] if x.ndim == 3 else x)), W, H, matte=True, allow=True)), soft)
            out.flush()
            del out
        if x.ndim == 2:
            np.save(dest, np.load(dest)[0])
        return str(dest), dict(role=role, native=False, was=[w, h, count])
    if p.suffix.lower() in STILLS:
        with Image.open(p) as im:
            shape_ok(*im.size)
        np.save(dest, _levels(u8(matte_image(p, W, H)), soft))
        return str(dest), dict(role=role, native=False, was="still")
    info = inspect_media(p)
    w, h = info["width"], info["height"]
    shape_ok(w, h)
    index = clock_index(info, m, role)
    embedded = info["pixel_format"].startswith(("yuva", "rgba", "argb", "bgra", "abgr", "gbrap", "ya"))
    base = ["-threads", "4", "-i", p.resolve(), "-map", f"0:{info['video']['index']}", "-an", "-vf"]
    if not embedded:
        with raw_pipe([*base, "scale=96:54:out_range=pc,format=rgb24", "-frames:v", min(240, info["count"]), "-pix_fmt", "rgb24"]) as pipe:
            look = np.stack([np.frombuffer(read_exact(pipe, 96 * 54 * 3), "uint8") for _ in range(min(240, info["count"]))])
        look = look.reshape(-1, 3).astype(int)
        lit = look.max(1) > 40
        tinted = (look.max(1) - look.min(1))[lit]
        require(
            not lit.any() or np.mean(tinted > 24) < 0.25,
            f"The {role} file is a colour cutout, not a matte. Request segmentation with output=matte.",
        )
    vf = ("alphaextract," if embedded else "") + f"scale={W}:{H}:flags=bilinear:out_range=pc,format=gray"
    with atomic(dest) as t:
        out = np.lib.format.open_memmap(t, mode="w+", dtype="uint8", shape=(n, H, W))
        k, fill_ = 0, 0
        with raw_pipe([*base, vf, "-pix_fmt", "gray"]) as pipe:
            for j in range(info["count"]):
                v = None
                while k < n and index[k] == j:
                    if v is None:
                        v = _levels(np.frombuffer(data, "uint8").reshape(H, W), soft) if (data := read_exact(pipe, W * H)) else None
                    out[k] = v
                    fill_ += 1
                    k += 1
                if v is None:
                    read_exact(pipe, W * H)
        require(fill_ == n, f"{role}: matte clock could not be matched")
        out.flush()
        del out
    return str(dest), dict(role=role, native=False, was=[w, h, info["count"], round(info["fps"], 3)])


def _psnr(web, master):
    """How far the compressed viewing copy sits from its own master."""
    r = sp.run(
        ff("-i", web, "-i", master, "-lavfi", "psnr=stats_file=-", "-f", "null", "-"),
        capture_output=True,
        text=True,
    )
    v = [min(float(x), 99.0) for x in re.findall(r"psnr_y:([0-9.]+|inf)", r.stdout)]
    return dict(worst_db=round(min(v), 2), mean_db=round(float(np.mean(v)), 2)) if v else {}


def _closeups(k, clips, rows, dest, count=5):
    """Native crops of the edit at the frames most likely to show a flaw."""
    live = [r for r in rows if "edge" in r]
    if not live:
        return None
    n = k.m["count"]
    order = [max(live, key=lambda r: r["edge"]), live[0], live[-1], max(live, key=lambda r: r.get("area", 0)), live[len(live) // 2]]
    order += [dict(i=(a + b) // 2) for a, b in k.report.get("flicker_runs", [])[:2]]
    pick = sorted({min(n - 1, r["i"]) for r in order})[: count + 1]
    panels = []
    for i in pick:
        j = i - k.lo
        f = k.fence[j]
        x, y, w, h = cv.boundingRect(f) if f.any() else (0, 0, f.shape[1], f.shape[0])
        s = k.size[0] / f.shape[1]
        ox, oy = k.path[j][:2]
        x0, y0 = max(0, int(ox + x * s) - 24), max(0, int(oy + y * s) - 24)
        x1, y1 = min(k.m["width"], int(ox + (x + w) * s) + 24), min(k.m["height"], int(oy + (y + h) * s) + 24)
        cells = []
        z = min(560 / (x1 - x0), 460 / (y1 - y0), 2.0)
        for name, path in clips:
            md = inspect_media(path) if name not in k.seen else k.seen[name]
            k.seen[name] = md
            q = next(fuse.span_frames(path, md, i, i + 1))
            im = u8(Color.of(md).rgb(q))[y0:y1, x0:x1]
            im = cv.resize(im, None, fx=z, fy=z, interpolation=cv.INTER_AREA if z < 1 else cv.INTER_CUBIC)
            tile = Image.new("RGB", (im.shape[1], im.shape[0] + 20), "#11171c")
            tile.paste(Image.fromarray(im), (0, 20))
            ImageDraw.Draw(tile).text((6, 4), f"{name}  f{i}", fill="#eef3f7")
            cells.append(np.asarray(tile))
        panels.append(np.hstack(cells))
    wide = max(p.shape[1] for p in panels)
    panels = [np.pad(p, ((0, 0), (0, wide - p.shape[1]), (0, 0))) for p in panels]
    Image.fromarray(np.vstack(panels)).save(dest, quality=92)
    return str(dest)


def _verdict(kind, k, rows):
    n = k.m["count"]
    broken, look = {}, {}
    if k.report.get("colour_jumps"):
        look["LOOK_AT_COLOUR_JUMP"] = k.report["colour_jumps"]
    if kind == "locked":
        leak = [r["i"] for r in rows if r.get("leak")]
        if leak:
            broken["LOCK_LEAK"] = spans(leak)
        weak = [r["i"] for r in rows if r.get("applied", 1) < 0.5]
        if weak:
            broken["EDIT_NOT_APPLIED"] = spans(weak)
        if not any("area" in r for r in rows):
            broken["NO_MEASURABLE_CHANGE"] = [[0, n]]
        seam = [r["i"] for r in rows if r.get("edge", 0) > 18]
        if seam:
            look["LOOK_AT_SEAM"] = spans(seam)
        if k.report.get("reaches_limit"):
            look["LOOK_AT_EDIT_LIMIT"] = k.report["reaches_limit"]
    return broken, look


def _audit(kind, k, a, root, rows, receipts, extra):
    broken, look = _verdict(kind, k, rows)
    lossless, web = receipts
    sound = lossless["audio"]
    locked = kind == "locked"
    status = "HOLD" if broken else "REVIEW"
    edges = [r["edge"] for r in rows if "edge" in r]
    rep = dict(
        status=status,
        master_status=status,
        frames=k.m["count"],
        dimensions=[k.m["width"], k.m["height"]],
        fps=k.m["fps"],
        duration=lossless["duration"],
        artifact_sha256=lossless["file_sha256"],
        source_sha256=k.m["sha256"],
        audio=sound,
        exact_audio_match=sound["exact"],
        issues=broken | look,
        blocking=sorted(broken),
        advisory=sorted(look),
        interval_convention="zero based, stop exclusive",
        protected_worst=max([r.get("leak", 0) for r in rows], default=0) if locked else None,
        exact_decoder_rgb_max_255=(1.0 if any(r.get("leak") for r in rows) else 0.0) if locked else None,
        protected_metric="all native Y samples and every shared UV sample outside the measured edit" if locked else "not locked",
        semantic_approval=False,
        analysis=k.report,
        seam=dict(median=round(float(np.median(edges)), 2), worst=round(max(edges), 2)) if locked and edges else None,
        edit_carried=round(float(np.mean([r["applied"] for r in rows if "applied" in r] or [0])), 3) if locked else None,
        delivery_web=str(root / "delivery_web.mp4"),
        delivery_lossless=str(root / "delivery_lossless.mp4"),
        examined=str(root / "delivery_lossless.mp4"),
        web_qc=_psnr(root / "delivery_web.mp4", root / "delivery_lossless.mp4"),
        render=dict(
            mode="fuse:" + kind,
            strict=locked,
            warnings=[],
            archival=lossless,
            web=web,
            healed_spans=k.report.get("flicker_runs", []),
            healed_count=k.report.get("mended_frames", 0),
            generation_calls=0,
            **extra,
        ),
        diagnosis=dict(
            next="The file is wrong: " + ", ".join(sorted(broken)) + ". Check the matte and that this is the edited take."
            if broken
            else ("Look at the listed frames, then play both at full speed" if look else "Play both at full speed"),
            auto_submit=False,
        ),
    )
    save(root / "frames.json", {str(r["i"]): {x: y for x, y in r.items() if x != "i"} for r in rows})
    save(root / "audit.json", rep)
    return rep


def dual_finish(a):
    """Normal and Pixel-Locked from one take. One analysis, one parallel render, no second generation."""
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    m = ready(inspect_media(a.source, hash_file=True))
    if os.environ.get("MIRACLE_OPERATOR") == "1":
        require(a.ticket and a.candidate_record, "Operator mode requires --ticket and --candidate-record")
        from .checked import bind_candidate
        from .handoff import digest

        obj = load(a.ticket)
        c = obj["contract"]
        require(
            obj.get("status") == "CHECKED_HANDOFF"
            and obj.get("can_dispatch") is True
            and c["schema"] == "miracle-22"
            and digest(c) == obj["decision_sha256"],
            "Invalid dispatch ticket",
        )
        bind_candidate(a, obj)
        require(c["master"] == m["sha256"], "Source changed after approval")
    model = contract = None
    if a.ticket:
        tk = load(a.ticket)
        model, contract = tk["contract"].get("model"), tk["decision_sha256"]
    elif a.candidate_record:
        model = load(a.candidate_record).get("model")
    model = getattr(a, "model", None) or model

    mattes = []

    def native(path, role, soft):
        if not path:
            return None
        p, note = conform_matte(path, m, out / "mattes" / f"{role}.npy", role=role, soft=soft)
        mattes.append(note)
        return p

    target = native(a.target_mask or a.focus_mask or a.need_mask, "target", False)
    protect = native(a.protect_mask, "protect", True)
    effect = native(a.effect_mask, "effect", True)
    scope = a.scope_mask
    if scope:
        native_file(scope, m, "scope")
        check_scope(as_float(np.asarray(np.load(scope, mmap_mode="r")[0] if np.load(scope, mmap_mode="r").ndim == 3 else np.load(scope))) if str(scope).endswith(".npy") else matte_image(scope, m["width"], m["height"]))
    k = fuse.analyse(a, m, target=target, protect=protect, effect=effect, scope=scope)
    k.guard, k.seen = protect, {}
    k.text, k.band = bool(getattr(a, "preserve_text", False)), getattr(a, "caption_band", (0.62, 0.96))
    unused = [
        x
        for x, usual in dict(
            feather=56, push=18, reach=32, taper=20, scope_taper=0, seam_limit=18.0, minimum=28, anchor_mix=0.0,
            no_harmonize=False, retinex_detail=False, match_grade=False, albedo_mode=False,
        ).items()
        if getattr(a, x, usual) != usual
    ]
    if unused:
        k.report["only_with_classic"] = unused
    if mattes:
        k.report["mattes"] = {x.pop("role"): x for x in mattes}
    if min(k.cm["width"] / k.size[0], k.cm["height"] / k.size[1]) < 0.97:
        k.report["enlarged_from"] = [k.cm["width"], k.cm["height"]]

    cs = Color.of(m)
    kinds = ("normal", "locked")
    roots = {x: out / x for x in kinds}
    receipts = {}
    rows = []
    with ThreadPoolExecutor(1) as side:
        source_hash = None
        with ExitStack() as stack:
            pens = {}
            for kind in kinds:
                roots[kind].mkdir(parents=True, exist_ok=True)
                for name, lossless in (("delivery_lossless", True), ("delivery_web", False)):
                    path = ensure_output(roots[kind] / f"{name}.mp4", a.source, a.candidate, target, protect, effect, scope)
                    require(not path.exists() or a.overwrite, "Use a new out-dir for each take; --overwrite only for disposable tests")
                    pens[kind, name], receipts[kind, name] = stack.enter_context(
                        export(path, m, cs, original=a.source, audio=a.audio, lossless=lossless, crf=a.crf)
                    )
            for normal, locked, row in fuse.render(k, kinds, getattr(a, "workers", 0)):
                for kind, q in (("normal", normal), ("locked", locked)):
                    pens[kind, "delivery_lossless"](q)
                    pens[kind, "delivery_web"](q)
                rows.append(row)
                # Started only now: worker processes fork first, while this process has one thread.
                source_hash = source_hash or side.submit(frame_hash, a.source, m)
        extra = dict(
            candidate_model=model,
            approved_contract=contract or "dual-local",
            source_yuv_sha256=source_hash.result(),
            candidate_sha256=k.cm["sha256"],
        )
    reps = {
        kind: _audit(
            kind,
            k,
            a,
            roots[kind],
            rows,
            (receipts[kind, "delivery_lossless"], receipts[kind, "delivery_web"]),
            extra | dict(preservation="normal" if kind == "normal" else "pixel_locked"),
        )
        for kind in kinds
    }
    from .review import build

    def panel(kind):
        held = reps[kind]["status"] == "HOLD"
        return build(
            SimpleNamespace(
                source=a.source,
                candidate=str(roots[kind] / "delivery_web.mp4"),
                out_dir=str(out / f"review_{kind}"),
                side=960,
                webm=False,
                label=f"{a.label} · {'Normal' if kind == 'normal' else 'Pixel-Locked'}",
                id=f"{a.id}_{kind}",
                revision=a.revision,
                variant="normal" if kind == "normal" else ("diagnostic" if held else "pixel_locked"),
                pair=a.id,
                hard_frames=",".join(map(str, sorted(set(ids(a.hard_frames, m["count"])) | {s for v in reps[kind]["issues"].values() for s, _ in v[:6]}))),
                master_audit=str(roots[kind] / "audit.json"),
                meta=None,
                audit=None,
            )
        )

    with ThreadPoolExecutor(2) as pool:
        review = dict(zip(kinds, pool.map(panel, kinds)))
    # Ready for `catalog`: the same two files that assemble-both writes for a full cut.
    save(out / "clips.json", {f"{a.id}_{x}": f"review_{x}/clip.json" for x in kinds})
    save(out / "proxies.json", {f"{a.id}_{x}": str(Path(review[x]["proxy"]).resolve()) for x in kinds})
    trio = [("ORIGINAL", a.source), ("NORMAL", roots["normal"] / "delivery_lossless.mp4"), ("PIXEL-LOCKED", roots["locked"] / "delivery_lossless.mp4")]
    close = _closeups(k, trio, rows, out / "closeups.jpg")
    from .turbo import _dual_triage

    n = m["count"]
    seen = sorted({0, n // 2, n - 1} | set(ids(a.hard_frames, n)))[:6]
    triage = _dual_triage(a.source, trio[1][1], trio[2][1], out / "dual_triage.jpg", seen)

    def part(kind):
        r = reps[kind]
        return dict(
            status=r["status"],
            blocking=r["blocking"],
            look_at={x: r["issues"][x] for x in r["advisory"]},
            delivery_web=r["delivery_web"],
            delivery_lossless=r["delivery_lossless"],
            audit=str(roots[kind] / "audit.json"),
            review=review[kind],
            exact_audio_match=r["exact_audio_match"],
        )

    good = all(r["status"] == "REVIEW" for r in reps.values())
    return save(
        out / "dual_report.json",
        dict(
            status="REVIEW" if good else "PARTIAL_HOLD",
            id=a.id,
            label=a.label,
            revision=a.revision,
            source=a.source,
            source_sha256=m["sha256"],
            normal=part("normal"),
            locked=part("locked")
            | dict(
                protected_worst=reps["locked"]["protected_worst"],
                exact_decoder_rgb_max_255=reps["locked"]["exact_decoder_rgb_max_255"],
                seam=reps["locked"]["seam"],
                edit_carried=reps["locked"]["edit_carried"],
                auto_healed=bool(k.report.get("mended_frames")),
                healed_spans=k.report.get("flicker_runs", []),
                raw_locked_audit=str(roots["locked"] / "audit.json"),
            ),
            analysis=k.report,
            dual_triage=triage,
            closeups=close,
            next="Open closeups.jpg and play both proxies. Deliver what looks right; a listed frame is a hint, not a veto.",
            master_disclosure="Exact 0/255 outside the measured edit holds on locked/delivery_lossless.mp4; delivery_web.mp4 is a compressed viewing copy.",
        ),
    )
