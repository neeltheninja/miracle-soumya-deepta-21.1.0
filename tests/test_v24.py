"""Tests for Miracle Edit 24.0.0: turbo orchestrators, dual Normal+Locked delivery, and Muse V2V."""

from __future__ import annotations

import unittest as ut
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np

from miraclekit.cli import parser
from miraclekit.common import Refuse, load, png, save
from miraclekit.media import Color, export
from miraclekit.routing import plan


def call(*argv):
    a = parser().parse_args([str(x) for x in argv])
    return a.func(a)


class TurboAndMuse(ut.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        d = cls.d = Path(cls.tmp.name)
        cls.w, cls.h, cls.n = 224, 126, 24
        m = dict(
            width=cls.w,
            height=cls.h,
            count=cls.n,
            rate="24",
            fps=24,
            duration=cls.n / 24,
            has_audio=False,
        )
        rng = np.random.default_rng(24)
        bg1 = cv.GaussianBlur(rng.uniform(0.30, 0.42, (cls.h, cls.w, 3)).astype("f"), (5, 5), 1.0)
        bg2 = cv.GaussianBlur(rng.uniform(0.15, 0.25, (cls.h, cls.w, 3)).astype("f"), (5, 5), 1.0)
        cls.src = d / "raw.mp4"
        cls.cand1 = d / "cand1.mp4"
        cls.tgt1 = np.zeros((12, cls.h, cls.w), bool)
        cls.tgt1[:, 40:86, 68:152] = True
        cls.guard1 = np.zeros((12, cls.h, cls.w), bool)
        cls.guard1[4:7, 34:92, 58:162] = True
        np.save(d / "tgt1.npy", cls.tgt1)
        np.save(d / "guard1.npy", cls.guard1)
        ref_im = np.full((80, 80, 3), 245, dtype=np.uint8)
        ref_im[20:60, 20:60] = [40, 120, 210]
        png(d / "ref.png", ref_im)

        cs = Color()
        with export(cls.src, m, cs, lossless=True) as (ws, _):
            for i in range(cls.n):
                if i < 12:
                    f = bg1.copy()
                    f[cls.tgt1[i]] = [0.09, 0.09, 0.11]
                    f[cls.guard1[i]] = [0.76, 0.54, 0.45]
                else:
                    f = bg2.copy()
                ws(cs.planes(f))

        m1 = dict(
            width=cls.w, height=cls.h, count=12, rate="24", fps=24, duration=12 / 24, has_audio=False
        )
        with export(cls.cand1, m1, cs, lossless=True) as (wc, _):
            for i in range(12):
                f = bg1.copy()
                f[30:96, 54:166] = np.clip(f[30:96, 54:166] + 0.06, 0, 1)
                # Red tint glitch on frame 9 -> should be auto-healed in 0 video credits!
                f[cls.tgt1[i]] = [0.86, 0.18, 0.16] if i == 9 else [0.80, 0.88, 0.94]
                f[cls.guard1[i]] = [0.76, 0.54, 0.45]
                wc(cs.planes(f))

    def test_1_muse_v2v_and_reconstruction_routing(self):
        m = dict(width=1280, height=720, count=120, fps=24, duration=5.0)
        # V2V mode when muse_v2v=true
        b_v2v = dict(
            target="laptop",
            operation="swap",
            change="glass laptop",
            preserve="desk and actor",
            model="muse_video_2",
            named_model="muse_video_2",
            muse_v2v=True,
            image_count=4,
            strict=True,
        )
        res = plan(b_v2v, m)
        self.assertEqual(res["model"], "muse_video_2")
        self.assertEqual(res["finish"], "smart-seam")
        self.assertTrue(res["source_clip"])
        self.assertEqual(res["schema_preflight"], "CHECK_LIVE_TOOL_SCHEMA_FOR_MUSE_V2V")
        # Unflagged V2V still refused clearly
        with self.assertRaises(Refuse):
            plan({k: v for k, v in b_v2v.items() if k != "muse_v2v"}, m)
        # Reconstruction mode still works
        b_rec = dict(
            target="hero",
            operation="rebuild",
            change="new performance",
            preserve="identity",
            model="muse_video_2",
            accept_new_motion=True,
            image_count=2,
            aspect="16:9",
            seconds=6,
        )
        rec = plan(b_rec, m)
        self.assertEqual(rec["scope"], "reconstruction")

    def test_2_full_turbo_pipeline_intake_prep_dual_assemble_catalog(self):
        d = self.d / "pipe"
        # 1. One-command intake
        inc = call("intake", "--input", self.src, "--cut-ms", "500", "--out-dir", d / "intake")
        self.assertEqual(inc["status"], "READY")
        self.assertEqual(len(inc["shots"]), 2)
        self.assertTrue(Path(inc["scouts_grid"]).is_file())
        self.assertTrue(Path(inc["cuts_contact_sheet"]).is_file())
        self.assertTrue(Path(inc["gate1_csv"]).is_file())

        # 2. One-command batch prep
        pb = call(
            "prep-batch",
            "--source",
            inc["master"],
            "--meta",
            inc["meta"],
            "--shots",
            "1",
            "--masks",
            f"1={self.d / 'tgt1.npy'}",
            "--protects",
            f"1={self.d / 'guard1.npy'}",
            "--refs",
            self.d / "ref.png",
            "--n-anchors",
            "3",
            "--margin-px",
            "20",
            "--out-dir",
            d / "prep",
        )
        self.assertEqual(pb["status"], "READY")
        s1 = pb["shots"]["1"]
        self.assertTrue(Path(s1["masks"]["scope"]).is_file())
        self.assertTrue(s1["projected"]["scope"]["frames"])
        self.assertTrue(Path(pb["isolated_refs"]["1"]["output"]).is_file())

        # 3. One-command dual-finish (Normal + Pixel-Locked + auto 0-credit heal!)
        dual = call(
            "dual-finish",
            "--source",
            s1["roi"]["shot_video"],
            "--candidate",
            self.cand1,
            "--roi-meta",
            s1["roi"]["roi_meta"],
            "--scope-mask",
            s1["masks"]["scope"],
            "--need-mask",
            s1["masks"]["need"],
            "--focus-mask",
            s1["masks"]["focus"],
            "--protect-mask",
            self.d / "guard1.npy",
            "--id",
            "s01",
            "--label",
            "Shot 1",
            "--revision",
            "v1",
            "--out-dir",
            d / "dual1",
        )
        self.assertEqual(dual["normal"]["status"], "REVIEW")
        self.assertEqual(dual["locked"]["status"], "REVIEW", dual["locked"])
        self.assertTrue(dual["locked"]["auto_healed"])
        self.assertEqual(dual["locked"]["protected_worst"], 0)
        self.assertEqual(dual["locked"]["exact_decoder_rgb_max_255"], 0)
        self.assertTrue(Path(dual["dual_triage"]).is_file())

        # 4. One-command assemble-both + paired Artifact catalog
        shots_json = d / "shots.json"
        save(shots_json, {"1": str(d / "dual1" / "dual_report.json")})
        asm = call(
            "assemble-both",
            "--source",
            inc["master"],
            "--meta",
            inc["meta"],
            "--shots-json",
            shots_json,
            "--revision",
            "v1",
            "--label",
            "Glass Cut",
            "--out-dir",
            d / "final",
        )
        self.assertEqual(asm["status"], "REVIEW")
        self.assertTrue(Path(asm["normal"]["delivery_web"]).is_file())
        self.assertTrue(Path(asm["locked"]["delivery_lossless"]).is_file())
        self.assertTrue(Path(asm["artifact_clips_json"]).is_file())

        # Verify M catalog preserves variant, pair, and metrics cleanly
        proxies = load(asm["artifact_proxies_json"])
        urls = {k: {"url": f"https://example.invalid/{k}.mp4"} for k in proxies}
        save(d / "urls.json", urls)
        cat = call(
            "catalog",
            "--clips",
            asm["artifact_clips_json"],
            "--urls",
            d / "urls.json",
            "--heading",
            "Dual Comparison",
            "--output",
            d / "artifact" / "data.json",
        )
        data = load(cat["data"])
        self.assertEqual(len(data["clips"]), 4)
        self.assertEqual({c.get("variant") for c in data["clips"]}, {"normal", "pixel_locked"})
        self.assertEqual(data["clips"][0]["pair"], data["clips"][1]["pair"])
