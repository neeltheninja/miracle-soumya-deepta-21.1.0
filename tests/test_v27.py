"""Miracle Edit 27: known-truth trials of the fusion core. Each one failed or was refused before."""

from __future__ import annotations

import subprocess as sp
import unittest as ut
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np

from miraclekit.cli import parser
from miraclekit.common import Refuse, load, png, save, sha
from miraclekit.corridor import corridor
from miraclekit.media import Color, export, frames, inspect_media

W, H = 384, 216
OLD, NEW, SKIN = (0.10, 0.10, 0.12), (0.74, 0.84, 0.90), np.float32([0.80, 0.52, 0.42])


def call(*argv):
    a = parser().parse_args([str(x) for x in argv])
    return a.func(a)


def write(path, seq, fps=24, color=None):
    h, w = seq[0].shape[:2]
    c = color or Color()
    m = dict(width=w, height=h, count=len(seq), rate=str(fps), fps=fps, duration=len(seq) / fps, has_audio=False)
    with export(path, m, c, lossless=True) as (put, _):
        for x in seq:
            put(c.planes(np.clip(x, 0, 1).astype("f")))


def host(src, dst, size=None, count=None):
    """What a hosted model does to a file: another size, another count, lossy 8-bit."""
    vf = (f"scale={size[0]}:{size[1]}," if size else "") + "format=yuv420p"
    tags = "-colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv".split()
    cut = ["-frames:v", str(count)] if count else []
    args = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vf", vf, *cut]
    sp.run([*args, "-c:v", "libx264", "-crf", "17", "-preset", "veryfast", *tags, str(dst)], check=True)


def read(path):
    m = inspect_media(path)
    c = Color.of(m)
    return [c.rgb(q) for q in frames(path, m)]


def inner(m, k=9):
    return cv.erode(m.astype("uint8"), np.ones((k, k), "uint8")) > 0


class Fusion(ut.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = TemporaryDirectory()
        cls.d = Path(cls.td.name)
        rng = np.random.default_rng(27)
        bg = 0.42 + 2.2 * (cv.GaussianBlur(rng.uniform(0, 1, (H, W, 3)).astype("f"), (0, 0), 2.2) - 0.5)
        cls.bg = np.clip(bg * (0.85 + 0.3 * np.linspace(0, 1, W, dtype="f")[None, :, None]), 0.08, 0.9)
        cls.yy, cls.xx = np.mgrid[0:H, 0:W].astype("f")
        cls.n = 30
        cls.shots = [cls.scene(t, OLD) for t in range(cls.n)]
        write(cls.d / "hand.mp4", [s[0] for s in cls.shots])
        np.save(cls.d / "t.npy", np.stack([s[1] for s in cls.shots]))
        np.save(cls.d / "p.npy", np.stack([s[2] for s in cls.shots]))
        cls.truth = [cls.scene(t, NEW)[0] for t in range(cls.n)]
        write(cls.d / "g0.mp4", cls.truth)
        host(cls.d / "g0.mp4", cls.d / "g.mp4")

    @classmethod
    def tearDownClass(cls):
        cls.td.cleanup()

    @classmethod
    def scene(cls, t, colour, hand=True, tint=0.0):
        x = int(round(110 + 1.2 * t))
        m = np.zeros((H, W), bool)
        m[76:148, x : x + 124] = True
        weave = (0.9 + 0.1 * np.sign(np.sin((np.arange(W) - x) / 4.0)))[None, :, None]
        f = np.where(m[..., None], np.float32(colour) * weave + np.float32(tint), cls.bg).astype("f")
        p = np.zeros((H, W), "f")
        if hand:
            blob = (np.hypot(cls.xx - (-40 + 14.0 * t), (cls.yy - 110) * 0.8) < 36).astype("f")
            p = cv.GaussianBlur(blob, (0, 0), 2.6)
        return f * (1 - p[..., None]) + SKIN * p[..., None], m, p

    def dual(self, name, src, cand, *extra):
        out = self.d / name
        r = call("dual-finish", "--source", src, "--candidate", cand, "--id", "s1", "--out-dir", out, *extra)
        self.assertEqual(r["normal"]["status"], "REVIEW", r["normal"])
        self.assertEqual(r["locked"]["status"], "REVIEW", r["locked"])
        self.assertEqual(r["locked"]["protected_worst"], 0)
        self.assertGreater(r["locked"]["edit_carried"], 0.94)
        return r

    def errors(self, r, truth, masks, hands):
        out = {}
        for kind in ("normal", "locked"):
            got = read(r[kind]["delivery_lossless"])
            self.assertEqual(len(got), len(truth))
            solid, soft = [], []
            for g, t, m, p in zip(got, truth, masks, hands):
                e = np.abs(g - t).mean(2) * 255
                area = inner(m) & (p < 0.02)
                if area.any():
                    solid.append(e[area].mean())
                edge = inner(m) & (p > 0.05) & (p < 0.95)
                if edge.sum() > 40:
                    soft.append(e[edge].mean())
            out[kind] = float(np.mean(solid)), float(np.mean(soft)) if soft else 0.0
        return out

    def test_01_whole_flicker_run_is_repaired_in_both_results(self):
        s = [self.scene(t, OLD, False) for t in range(self.n)]
        clean = [self.scene(t, NEW, False)[0] for t in range(self.n)]
        write(self.d / "f.mp4", [x[0] for x in s])
        np.save(self.d / "f.npy", np.stack([x[1] for x in s]))
        for tag, tint in (("mild", (0.2, -0.05, -0.08)), ("strong", (0.2, -0.45, -0.5))):
            bad = [self.scene(t, NEW, False, tint if 10 <= t < 19 else 0.0)[0] for t in range(self.n)]
            write(self.d / "x.mp4", bad)
            host(self.d / "x.mp4", self.d / f"{tag}.mp4")
            r = self.dual(tag, self.d / "f.mp4", self.d / f"{tag}.mp4", "--target-mask", self.d / "f.npy")
            self.assertIn([10, 19], r["analysis"]["flicker_runs"])
            for kind in ("normal", "locked"):
                got = read(r[kind]["delivery_lossless"])
                worst = max(np.abs(got[t] - clean[t])[inner(s[t][1])].mean() * 255 for t in range(9, 20))
                self.assertLess(worst, 5.5, (tag, kind))
        # The same range named by hand gives the same repair with the detector switched off.
        r = self.dual(
            "named", self.d / "f.mp4", self.d / "strong.mp4", "--target-mask", self.d / "f.npy",
            "--no-auto-heal", "--mend", "10-18",
        )  # fmt: skip
        got = read(r["locked"]["delivery_lossless"])
        self.assertLess(max(np.abs(got[t] - clean[t])[inner(s[t][1])].mean() * 255 for t in range(9, 20)), 6.0)

    def test_02_a_clean_take_is_never_repaired(self):
        r = self.dual("clean", self.d / "hand.mp4", self.d / "g.mp4", "--target-mask", self.d / "t.npy")
        self.assertEqual(r["analysis"]["flicker_runs"], [])
        self.assertEqual(r["locked"]["blocking"], [])

    def test_03_soft_and_hard_foreground_mattes_give_the_same_clean_edge(self):
        masks, hands = [s[1] for s in self.shots], [s[2] for s in self.shots]
        np.save(self.d / "hard.npy", np.stack([h > 0.5 for h in hands]))
        for tag in ("p", "hard"):
            r = self.dual(
                "edge_" + tag, self.d / "hand.mp4", self.d / "g.mp4",
                "--target-mask", self.d / "t.npy", "--protect-mask", self.d / f"{tag}.npy",
            )  # fmt: skip
            e = self.errors(r, self.truth, masks, hands)
            self.assertLess(e["locked"][0], 3.5, (tag, e))
            self.assertLess(e["locked"][1], 9.0, (tag, e))

    def test_04_other_length_and_other_rate(self):
        masks, hands = [s[1] for s in self.shots], [s[2] for s in self.shots]
        for tag, k in (("longer", 34), ("shorter", 27)):
            write(self.d / "x.mp4", [self.scene(j * (self.n - 1) / (k - 1), NEW)[0] for j in range(k)])
            host(self.d / "x.mp4", self.d / f"{tag}.mp4")
            r = self.dual(
                tag, self.d / "hand.mp4", self.d / f"{tag}.mp4",
                "--target-mask", self.d / "t.npy", "--protect-mask", self.d / "p.npy",
            )  # fmt: skip
            e = self.errors(r, self.truth, masks, hands)
            self.assertLess(max(e["normal"][0], e["locked"][0]), 5.0, (tag, e))
        n = 35
        s = [self.scene(j * 0.8, OLD) for j in range(n)]
        write(self.d / "r30.mp4", [x[0] for x in s], 30)
        np.save(self.d / "r30.npy", np.stack([x[1] for x in s]))
        write(self.d / "x.mp4", [self.scene(j, NEW)[0] for j in range(28)], 24)
        r = self.dual("rate", self.d / "r30.mp4", self.d / "x.mp4", "--target-mask", self.d / "r30.npy")
        e = self.errors(r, [self.scene(j * 0.8, NEW)[0] for j in range(n)], [x[1] for x in s], [x[2] for x in s])
        self.assertLess(e["locked"][0], 5.5, e)

    def test_05_smaller_take_and_hosted_matte_of_another_size_and_count(self):
        masks, hands = [s[1] for s in self.shots], [s[2] for s in self.shots]
        host(self.d / "g0.mp4", self.d / "small.mp4", (320, 180))
        write(self.d / "x.mp4", [np.repeat(m[..., None].astype("f"), 3, 2) for m in masks])
        host(self.d / "x.mp4", self.d / "sam.mp4", (256, 144), self.n - 1)
        r = self.dual("small", self.d / "hand.mp4", self.d / "small.mp4", "--target-mask", self.d / "sam.mp4")
        self.assertEqual(r["analysis"]["mattes"]["target"]["was"][:3], [256, 144, self.n - 1])
        self.assertEqual(r["analysis"]["enlarged_from"], [320, 180])
        self.assertLess(self.errors(r, self.truth, masks, hands)["locked"][0], 6.0)
        got = call(
            "regions", "--source", self.d / "hand.mp4", "--from-target", self.d / "sam.mp4",
            "--output", self.d / "derived", "--report", self.d / "derived.json",
        )  # fmt: skip
        self.assertEqual(np.load(got["scope"], mmap_mode="r").shape, (self.n, H, W))

    def test_06_no_matte_at_all(self):
        r = self.dual("bare", self.d / "hand.mp4", self.d / "g.mp4")
        self.assertEqual(r["analysis"]["target"], "measured_from_change")
        e = self.errors(r, self.truth, [s[1] for s in self.shots], [s[2] for s in self.shots])
        self.assertLess(e["locked"][0], 3.5, e)
        with self.assertRaises(Refuse):
            call(
                "dual-finish", "--source", self.d / "hand.mp4", "--candidate", self.d / "hand.mp4",
                "--out-dir", self.d / "same",
            )  # fmt: skip

    def test_07_wrong_or_lost_tracker_masks_never_bring_the_old_object_back(self):
        masks, hands = [s[1] for s in self.shots], [s[2] for s in self.shots]
        t = np.stack(masks)
        t[12:15] = False
        t[20, :, : 110 + 24 + 62] = False
        np.save(self.d / "lost.npy", t)
        wrong = np.stack([h > 0.5 for h in hands])
        wrong[:, 80:110, 150:190] = True
        np.save(self.d / "wrong.npy", wrong)
        r = self.dual(
            "lost", self.d / "hand.mp4", self.d / "g.mp4",
            "--target-mask", self.d / "lost.npy", "--protect-mask", self.d / "wrong.npy",
        )  # fmt: skip
        self.assertTrue(r["analysis"]["protect_overruled"])
        got = read(r["locked"]["delivery_lossless"])
        for i in range(self.n):
            area = inner(masks[i], 15) & (hands[i] < 0.01)
            if area.any():
                self.assertLess(np.abs(got[i] - self.truth[i])[area].mean() * 255, 9.0, i)

    def test_08_colour_cutout_is_refused_with_the_fix(self):
        host(self.d / "g0.mp4", self.d / "cut.mp4")
        with self.assertRaisesRegex(Refuse, "output=matte"):
            call(
                "dual-finish", "--source", self.d / "hand.mp4", "--candidate", self.d / "g.mp4",
                "--target-mask", self.d / "cut.mp4", "--out-dir", self.d / "cutout",
            )  # fmt: skip

    def test_09_drifted_still_locks_exactly(self):
        base = np.rint(self.shots[0][0] * 255).astype("uint8")
        edit = np.roll(self.truth[0], (1, 1), (0, 1)) * 1.02 + 0.012
        png(self.d / "base.png", base)
        png(self.d / "edit.png", np.rint(np.clip(edit, 0, 1) * 255).astype("uint8"))
        o = self.d / "still"
        r = call(
            "lock-kf", "--precision", "--auto-scope", "--original", self.d / "base.png", "--base", self.d / "base.png",
            "--edited", self.d / "edit.png", "--mask-out", o / "m.png", "--zoom", o / "z.jpg", "--heatmap", o / "h.png",
            "--output", o / "out.png", "--report", o / "r.json",
        )  # fmt: skip
        self.assertEqual((r["status"], r["outside_max_diff"]), ("REVIEW", 0), r["issues"])
        out = cv.cvtColor(cv.imread(str(o / "out.png")), cv.COLOR_BGR2RGB) / 255.0
        area = inner(self.shots[0][1], 15) & (self.shots[0][2] < 0.01)
        self.assertLess(np.abs(out - self.truth[0])[area].mean() * 255, 8.0)

    def test_10_feather_has_no_step_at_any_margin(self):
        a = np.full((240, 360, 3), (0.45, 0.36, 0.28), "f")
        t = np.zeros((240, 360), "f")
        t[60:180, 90:270] = 1
        b = a.copy()
        b[t > 0] = NEW
        for margin in (28, 40, 72):
            scope = cv.dilate(t, np.ones((2 * margin + 1,) * 2, "uint8"))
            alpha, _ = corridor(a, b, scope, t, None, None, reach=32, feather=20)
            self.assertLess(np.abs(np.diff(alpha[120, 90 - margin : 91])).max(), 0.13, margin)

    def test_11_ten_bit_master(self):
        write(self.d / "ten.mp4", [s[0] for s in self.shots], color=Color(depth=10))
        r = self.dual("ten", self.d / "ten.mp4", self.d / "g.mp4", "--target-mask", self.d / "t.npy")
        self.assertEqual(inspect_media(r["locked"]["delivery_lossless"])["depth"], 10)

    def test_12_damaged_captions_return_when_asked(self):
        def letters(f):
            ink = np.zeros((H, W), "uint8")
            cv.putText(ink, "KEEP THIS LINE", (96, 146), cv.FONT_HERSHEY_SIMPLEX, 0.62, 255, 2, cv.LINE_8)
            return np.where(ink[..., None] > 0, 1.0, f).astype("f")

        s = [self.scene(0, OLD, False) for _ in range(8)]
        new = self.scene(0, (0.16, 0.42, 0.20), False)[0]
        write(self.d / "cap.mp4", [letters(x[0]) for x in s])
        write(self.d / "nocap.mp4", [new] * 8)
        ink = (letters(np.zeros((H, W, 3), "f")).max(2) > 0.9) & s[0][1]
        core = cv.erode(ink.astype("uint8"), np.ones((2, 2), "uint8")) > 0
        means = []
        for flag in ([], ["--preserve-text"]):
            r = self.dual("cap%d" % len(flag), self.d / "cap.mp4", self.d / "nocap.mp4", *flag)
            means.append(float(read(r["locked"]["delivery_lossless"])[4][core].mean()))
        self.assertLess(means[0], 0.45)
        self.assertGreater(means[1], 0.8)

    def test_13_locked_windows_join_without_extra_masks(self):
        w = call(
            "cut-windows", "--source", self.d / "hand.mp4", "--window-frames", 20, "--overlap", 6,
            "--out-dir", self.d / "win",
        )  # fmt: skip
        spec = load(self.d / "win" / "windows.json") if (self.d / "win" / "windows.json").is_file() else w
        rows = spec["windows"]
        clips, audits = [], []
        for i, x in enumerate(rows):
            part = self.d / f"part{i}.mp4"
            sp.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(self.d / "g.mp4"), "-vf",
                 f"trim=start_frame={x['start']}:end_frame={x['stop']},setpts=PTS-STARTPTS", "-c:v", "libx264", "-crf", "12", str(part)],
                check=True,
            )  # fmt: skip
            src = next(v for k, v in x.items() if isinstance(v, str) and v.endswith(".mp4"))
            src = Path(src) if Path(src).is_file() else self.d / "win" / Path(src).name
            r = self.dual(f"w{i}", src, part)
            clips.append(r["locked"]["delivery_lossless"])
            audits.append(r["locked"]["audit"])
        manifest = self.d / "win" / "windows.json"
        if not manifest.is_file():
            save(manifest, spec)
        rep = call(
            "stitch-windows", "--source", self.d / "hand.mp4", "--windows-json", manifest, "--clips", *clips,
            "--window-audits", *audits, "--archival", "--output", self.d / "joined.mp4", "--report", self.d / "joined.json",
        )  # fmt: skip
        self.assertEqual(rep["protected_worst"], 0)
        self.assertEqual(rep["frames"], self.n)
        self.assertEqual(rep["artifact_sha256"], sha(self.d / "joined.mp4"))


if __name__ == "__main__":
    ut.main()
