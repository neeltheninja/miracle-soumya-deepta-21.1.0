"""Regression tests for every live-run failure fixed in Miracle Edit 23.0.0."""

from __future__ import annotations

import unittest as ut
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np

from miraclekit.cli import parser
from miraclekit.common import Refuse, load, png, save
from miraclekit.corridor import boundary_report, corridor, guarded_pyramid, harmonize_boundary
from miraclekit.media import Color, export, frame_hash, inspect_media


def call(*argv):
    a = parser().parse_args([str(x) for x in argv])
    return a.func(a)


class PostMortemFixes(ut.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        d = cls.d = Path(cls.tmp.name)
        cls.w, cls.h, cls.n = 224, 126, 20
        m = dict(
            width=cls.w,
            height=cls.h,
            count=cls.n,
            rate="24",
            fps=24,
            duration=cls.n / 24,
            has_audio=False,
        )
        rng = np.random.default_rng(23)
        bg = cv.GaussianBlur(rng.uniform(0.32, 0.44, (cls.h, cls.w, 3)).astype("f"), (5, 5), 1.1)
        cls.src = d / "src.mp4"
        cls.cand = d / "cand.mp4"
        cls.target = np.zeros((cls.n, cls.h, cls.w), bool)
        cls.guard = np.zeros((cls.n, cls.h, cls.w), bool)
        cls.target[:, 44:86, 70:150] = True
        for i in range(cls.n):
            if 6 <= i <= 11:
                x0 = 40 + (i - 6) * 22
                cls.guard[i, 36:96, x0 : min(cls.w, x0 + 96)] = True
        np.save(d / "target.npy", cls.target)
        np.save(d / "guard.npy", cls.guard)
        cs = Color()
        with (
            export(cls.src, m, cs, lossless=True) as (ws, _),
            export(cls.cand, m, cs, lossless=True) as (wc, _),
        ):
            for i in range(cls.n):
                s = bg.copy()
                s[cls.target[i]] = [0.08, 0.08, 0.10]
                s[cls.guard[i]] = [0.76, 0.56, 0.48]
                c = bg.copy()
                c[32:98, 56:164] = np.clip(c[32:98, 56:164] + 0.055, 0, 1)
                c[cls.target[i]] = [0.85, 0.20, 0.18] if i == 15 else [0.78, 0.88, 0.94]
                c[cls.guard[i]] = [0.76, 0.56, 0.48]
                ws(cs.planes(s))
                wc(cs.planes(c))

    def test_1_harmonize_and_geodesic_kill_table_bounce_seam(self):
        h, w = 160, 240
        orig = np.full((h, w, 3), 0.40, "f")
        orig[55:105, 80:160] = [0.08, 0.08, 0.10]
        cand = orig.copy()
        cand[36:124, 60:180] = np.clip(cand[36:124, 60:180] + 0.09, 0, 1)
        cand[55:105, 80:160] = [0.80, 0.88, 0.93]
        scope = np.zeros((h, w), "f")
        scope[32:128, 56:184] = 1.0
        focus = np.zeros((h, w), "f")
        focus[55:105, 80:160] = 1.0
        matched, shift = harmonize_boundary(orig, cand, scope, focus > 0.01)
        self.assertGreater(shift, 0.0)
        alpha, info = corridor(orig, matched, scope, focus, reach=24, feather=18, still=True)
        self.assertEqual(info["status"], "MEASURED")
        rep = boundary_report(orig, matched, alpha, scope, None)
        self.assertFalse(rep["bad"], rep)
        out = guarded_pyramid(orig, matched, alpha)
        np.testing.assert_array_equal(out[scope == 0], orig[scope == 0])

    def test_2_scope_too_tight_diagnosis(self):
        h, w = 120, 180
        orig = np.full((h, w, 3), 0.35, "f")
        cand = orig.copy()
        cand[40:80, 60:120] = [0.85, 0.90, 0.95]
        scope = np.zeros((h, w), "f")
        scope[25:95, 45:100] = 1.0
        rep = boundary_report(orig, cand, scope, scope, None)
        self.assertTrue(rep["bad"])
        self.assertIn("SCOPE_TOO_TIGHT", rep["diagnosis"])
        self.assertIn("right", rep.get("expand_scope_px", {}))

    def test_3_zero_box_auto_scope_and_always_write_debug_on_hold(self):
        d = self.d / "zb"
        d.mkdir()
        b = np.random.default_rng(7).integers(40, 180, (140, 210, 3), dtype=np.uint8)
        e = b.copy()
        e[45:95, 70:140] = [210, 225, 238]
        png(d / "base.png", b)
        png(d / "edit.png", e)
        rep = call(
            "lock-kf",
            "--precision",
            "--auto-scope",
            "--original",
            d / "base.png",
            "--base",
            d / "base.png",
            "--edited",
            d / "edit.png",
            "--mask-out",
            d / "m.png",
            "--zoom",
            d / "z.jpg",
            "--heatmap",
            d / "h.png",
            "--output",
            d / "out.png",
            "--report",
            d / "r.json",
        )
        self.assertEqual(rep["status"], "REVIEW", rep)
        self.assertTrue(rep["auto_scope"])
        self.assertEqual(rep["outside_max_diff"], 0)
        self.assertTrue((d / "z.jpg").is_file() and (d / "h.png").is_file())
        shifted = np.roll(b, 35, axis=0)
        png(d / "bad.png", shifted)
        rep2 = call(
            "lock-kf",
            "--precision",
            "--auto-scope",
            "--original",
            d / "base.png",
            "--base",
            d / "base.png",
            "--edited",
            d / "bad.png",
            "--mask-out",
            d / "m2.png",
            "--zoom",
            d / "z2.jpg",
            "--heatmap",
            d / "h2.png",
            "--output",
            d / "out2.png",
            "--report",
            d / "r2.json",
        )
        self.assertEqual(rep2["status"], "HOLD")
        self.assertTrue((d / "z2.jpg").is_file() and (d / "h2.png").is_file())

    def test_4_from_target_and_occlusion_safe_strict_and_heal_frames(self):
        d = self.d / "occ"
        derived = call(
            "regions",
            "--source",
            self.src,
            "--from-target",
            self.d / "target.npy",
            "--protect-mask",
            self.d / "guard.npy",
            "--margin-px",
            22,
            "--output",
            d / "masks",
            "--report",
            d / "derived.json",
        )
        self.assertIn(7, derived["occluded_frames"])
        res = call(
            "smart-seam",
            "--source",
            self.src,
            "--candidate",
            self.cand,
            "--scope-mask",
            derived["scope"],
            "--protect-mask",
            self.d / "guard.npy",
            "--need-mask",
            derived["need"],
            "--focus-mask",
            derived["focus"],
            "--strict",
            "--archival",
            "--out-dir",
            d / "render",
        )
        rep = load(res["audit"])
        self.assertEqual(rep["protected_worst"], 0)
        self.assertEqual(rep["exact_decoder_rgb_max_255"], 0)
        self.assertNotIn("MISSING_REQUIRED", rep["issues"])
        spikes = {i for s, e in rep["issues"].get("INSPECT_TEMPORAL_SPIKE", []) for i in range(s, e)}
        self.assertNotIn(10, spikes)
        self.assertIn(15, spikes)

        healed = call(
            "heal-frames",
            "--source",
            self.src,
            "--candidate",
            res["delivery_lossless"],
            "--frames",
            "15",
            "--mode",
            "chroma",
            "--scope-mask",
            derived["scope"],
            "--protect-mask",
            self.d / "guard.npy",
            "--need-mask",
            derived["need"],
            "--strict",
            "--archival",
            "--out-dir",
            d / "healed",
        )
        hrep = load(healed["audit"])
        self.assertEqual(hrep["protected_worst"], 0)
        self.assertEqual(hrep["exact_decoder_rgb_max_255"], 0)
        self.assertEqual(hrep["status"], "REVIEW", hrep["issues"])

    def test_5_probe_cut_ms_and_contact_sheet(self):
        d = self.d / "cuts"
        d.mkdir()
        out = call(
            "probe",
            self.src,
            "--cut-ms",
            "250,500",
            "--contact-sheet",
            d / "cuts.jpg",
            "--out-json",
            d / "meta.json",
        )
        self.assertEqual(len(out["shots"]), 3)
        self.assertEqual(out["cuts"], [6, 12])
        self.assertTrue((d / "cuts.jpg").is_file())

    def test_6_diagnostic_splice_and_mixed_engine_lock(self):
        d = self.d / "diag"
        d.mkdir()
        call("probe", self.src, "--cuts", "10", "--out-json", d / "meta.json")
        call(
            "auto-roi",
            "--source",
            self.src,
            "--meta",
            d / "meta.json",
            "--shots",
            "1,2",
            "--scout-only",
            "--out-dir",
            d / "s",
        )
        for k, model, status in [(1, "happywan_prime", "REVIEW"), (2, "happywan_preview", "HOLD")]:
            sp_path = d / "s" / f"s{k}.mp4"
            m = inspect_media(sp_path, hash_file=True)
            save(
                d / f"a{k}.json",
                dict(
                    status=status,
                    master_status=status,
                    frames=m["count"],
                    source_sha256=m["sha256"],
                    artifact_sha256=m["sha256"],
                    protected_worst=0,
                    exact_decoder_rgb_max_255=0,
                    render=dict(
                        strict=False,
                        preservation="normal",
                        approved_contract="c" * 64,
                        candidate_model=model,
                        source_yuv_sha256=frame_hash(sp_path, m),
                        archival=dict(lossless=True, file_sha256=m["sha256"]),
                    ),
                ),
            )
        with self.assertRaises(Refuse):
            call(
                "splice",
                "--source",
                self.src,
                "--meta",
                d / "meta.json",
                "--edits",
                f"1={d / 's' / 's1.mp4'}",
                f"2={d / 's' / 's2.mp4'}",
                "--shot-audits",
                f"1={d / 'a1.json'}",
                f"2={d / 'a2.json'}",
                "--archival",
                "--output",
                d / "fail.mp4",
            )
        diag = call(
            "splice",
            "--source",
            self.src,
            "--meta",
            d / "meta.json",
            "--edits",
            f"1={d / 's' / 's1.mp4'}",
            f"2={d / 's' / 's2.mp4'}",
            "--shot-audits",
            f"1={d / 'a1.json'}",
            f"2={d / 'a2.json'}",
            "--diagnostic",
            "--output",
            d / "diag.mp4",
        )
        self.assertEqual(diag["status"], "DIAGNOSTIC_HOLD")
        self.assertFalse(diag["delivery_eligible"])
        self.assertEqual(diag["held_shots"], [2])
        a2 = load(d / "a2.json")
        a2["status"] = a2["master_status"] = "REVIEW"
        save(d / "a2.json", a2)
        with self.assertRaises(Refuse):
            call(
                "splice",
                "--source",
                self.src,
                "--meta",
                d / "meta.json",
                "--edits",
                f"1={d / 's' / 's1.mp4'}",
                f"2={d / 's' / 's2.mp4'}",
                "--shot-audits",
                f"1={d / 'a1.json'}",
                f"2={d / 'a2.json'}",
                "--archival",
                "--output",
                d / "mixed.mp4",
            )
        ok = call(
            "splice",
            "--source",
            self.src,
            "--meta",
            d / "meta.json",
            "--edits",
            f"1={d / 's' / 's1.mp4'}",
            f"2={d / 's' / 's2.mp4'}",
            "--shot-audits",
            f"1={d / 'a1.json'}",
            f"2={d / 'a2.json'}",
            "--archival",
            "--allow-mixed-engines",
            "--output",
            d / "mixed_ok.mp4",
        )
        self.assertEqual(ok["status"], "REVIEW")
