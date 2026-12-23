"""Regression tests for Miracle Edit 26.0.0 codebase upgrades."""

from __future__ import annotations

import unittest as ut
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np

from miraclekit.cli import parser
from miraclekit.common import load, png, save
from miraclekit.corridor import boundary_report, guarded_pyramid
from miraclekit.grade import Stack
from miraclekit.media import Color, export


def call(*argv):
    a = parser().parse_args([str(x) for x in argv])
    return a.func(a)


class Upgrade26(ut.TestCase):
    def test_1_cdl_temperature_bloom_code_only_layers(self):
        with TemporaryDirectory() as td:
            d = Path(td)
            h, w = 96, 128
            m = dict(
                height=h,
                width=w,
                count=1,
                fps=24,
                rate="24",
                duration=1 / 24,
                depth=8,
                video={"color_space": "bt709"},
                sha256="t26",
            )
            mask = np.zeros((h, w), "f")
            mask[16:80, 20:108] = 1.0
            np.save(d / "m.npy", mask)
            x = np.full((h, w, 3), 0.30, "f")
            x[40:56, 56:72] = 0.96  # bright lamp filament for bloom
            L = np.full((h, w), 120, np.uint8)
            rec = d / "grade.json"
            save(
                rec,
                dict(
                    version=1,
                    layers=[
                        dict(
                            name="CDL + Warmth + Bloom",
                            mask="m.npy",
                            ops=[
                                dict(
                                    op="lift_gamma_gain",
                                    lift=[0.02, 0.0, 0.0],
                                    gamma=[1.0, 1.0, 1.0],
                                    gain=[1.1, 1.0, 0.95],
                                ),
                                dict(op="temperature", warmth=0.4, tint=-0.1),
                                dict(
                                    op="bloom",
                                    threshold=0.70,
                                    radius=12.0,
                                    intensity=0.8,
                                    color="#FFE8B0",
                                ),
                            ],
                        )
                    ],
                ),
            )
            out, active = Stack(rec, m, strict=False).run(0, x, L)
            np.testing.assert_array_equal(out[mask == 0], x[mask == 0])
            # Warmth + CDL increased red over blue inside mask
            self.assertGreater(float(out[24, 30, 0]), float(out[24, 30, 2]) + 0.05)
            # Bloom lifted halo around bright filament inside mask
            self.assertGreater(float(out[38, 64, 0]), float(out[24, 30, 0]) + 0.02)

    def test_2_micro_glint_severity_and_fg_edge_decontamination(self):
        h, w = 80, 100
        orig = np.full((h, w, 3), 0.4, "f")
        cand = orig.copy()
        scope = np.zeros((h, w), "f")
        scope[16:64, 20:80] = 1.0
        alpha = scope.copy()
        # Tiny 2x3 specular sparkle (6 px) at edge -> should NOT trigger bad=True
        cand[16:18, 45:48] = 0.7
        rep = boundary_report(orig, cand, alpha, scope, None, limit=18.0)
        self.assertFalse(rep["bad"], rep)
        self.assertEqual(rep["severity"], "OK")
        # Soft foreground edge decontamination keeps foreground crisp
        prot = np.zeros((h, w), "f")
        prot[:, 48:52] = 0.5
        out = guarded_pyramid(orig, np.ones_like(orig), alpha * (1.0 - prot), prot)
        # Half coverage in front of a background that rose by 0.6 rises by 0.3, not less: attenuating
        # it a second time (v26) left the old object's colour in hair and motion blur.
        self.assertAlmostEqual(float(out[40, 50, 0]), 0.70, delta=0.012)

    def test_3_auto_scope_pre_shade_stops_global_exposure_drift(self):
        with TemporaryDirectory() as td:
            d = Path(td)
            rng = np.random.default_rng(26)
            base = rng.integers(50, 170, (140, 210, 3), dtype=np.uint8)
            # Simulate realistic NB3 output: +4/255 global exposure shift + clean target edit
            edit = np.clip(base.astype("i") + 4, 0, 255).astype("uint8")
            edit[45:95, 70:140] = [210, 225, 240]
            png(d / "base.png", base)
            png(d / "edit.png", edit)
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
            self.assertNotIn("WIDESPREAD_DRIFT", rep["issues"])
            self.assertEqual(rep["outside_max_diff"], 0)

    def test_4_intake_compat_one_mask_dual_finish_and_heal_from_audit(self):
        with TemporaryDirectory() as td:
            d = Path(td)
            w, h, n = 224, 126, 12
            m = dict(width=w, height=h, count=n, rate="24", fps=24, duration=n / 24, has_audio=False)
            rng = np.random.default_rng(126)
            bg = cv.GaussianBlur(rng.uniform(0.30, 0.42, (h, w, 3)).astype("f"), (5, 5), 1.0)
            tgt = np.zeros((n, h, w), bool)
            tgt[:, 40:86, 68:152] = True
            np.save(d / "tgt.npy", tgt)
            cs = Color()
            with (
                export(d / "src.mp4", m, cs, lossless=True) as (ws, _),
                export(d / "cand.mp4", m, cs, lossless=True) as (wc, _),
            ):
                for i in range(n):
                    s = bg.copy()
                    s[tgt[i]] = [0.09, 0.09, 0.11]
                    c = bg.copy()
                    c[tgt[i]] = [0.88, 0.16, 0.14] if i == 6 else [0.80, 0.88, 0.94]
                    ws(cs.planes(s))
                    wc(cs.planes(c))
            inc = call("intake", "--input", d / "src.mp4", "--cuts", "none", "--out-dir", d / "in")
            self.assertIn("1", inc["engine_compatibility"])
            self.assertEqual(inc["engine_compatibility"]["1"]["ltx_2_5_shot_edit"], "ready")
            # One-command dual-finish using ONLY --target-mask (no manual scope/need/focus!)
            dual = call(
                "dual-finish",
                "--source",
                d / "src.mp4",
                "--candidate",
                d / "cand.mp4",
                "--target-mask",
                d / "tgt.npy",
                "--margin-px",
                "18",
                "--id",
                "s01",
                "--label",
                "Shot 1",
                "--out-dir",
                d / "dual",
            )
            self.assertEqual(dual["normal"]["status"], "REVIEW")
            self.assertEqual(dual["locked"]["status"], "REVIEW", dual["locked"])
            self.assertTrue(dual["locked"]["auto_healed"])
            self.assertEqual(dual["locked"]["protected_worst"], 0)
            self.assertEqual(dual["locked"]["healed_spans"], [[6, 7]])
            # The classic two-pass route stays available, with its standalone audit-driven repair.
            dual = call(
                "dual-finish",
                "--classic",
                "--source",
                d / "src.mp4",
                "--candidate",
                d / "cand.mp4",
                "--target-mask",
                d / "tgt.npy",
                "--margin-px",
                "18",
                "--out-dir",
                d / "dual_classic",
            )
            self.assertTrue(dual["locked"]["auto_healed"])
            # Also verify standalone heal-frames --from-audit directly on raw held locked audit
            healed = call(
                "heal-frames",
                "--source",
                d / "src.mp4",
                "--candidate",
                d / "dual_classic" / "locked" / "delivery_lossless.mp4",
                "--from-audit",
                dual["locked"]["raw_locked_audit"],
                "--scope-mask",
                d / "dual_classic" / "auto_masks" / "scope.npy",
                "--need-mask",
                d / "dual_classic" / "auto_masks" / "need.npy",
                "--strict",
                "--archival",
                "--out-dir",
                d / "healed_direct",
            )
            self.assertEqual(load(healed["audit"])["status"], "REVIEW")
