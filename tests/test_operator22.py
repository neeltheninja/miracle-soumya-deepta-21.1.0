"""End-to-end operator mode, not a stub of the host approval UI."""

import os
import unittest as ut
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cv2 as cv
import numpy as np

from miraclekit.checked import bind_candidate
from miraclekit.cli import parser
from miraclekit.common import Refuse, load, png, save, sha
from miraclekit.grade import boundary_hue
from miraclekit.media import Color, export, frames, inspect_media
from miraclekit.regions import paint


def call(*argv):
    a = parser().parse_args([str(t) for t in argv])
    return a.func(a)


class Guard(ut.TestCase):
    @classmethod
    def setUpClass(cls):
        t = TemporaryDirectory()
        cls.addClassCleanup(t.cleanup)
        d = cls.d = Path(t.name)
        n = 20
        w, h = 192, 108
        cls.src = d / "original.mp4"
        cs = Color()
        m = dict(width=w, height=h, rate="24", fps=24, count=n, duration=n / 24, has_audio=False)
        with export(cls.src, m, cs, lossless=True) as (write, receipt):
            for i in range(n):
                z = np.full((h, w, 3), 0.28, "f")
                z[:, :30] = 0.18 + 0.005 * i
                z[30:78, 60:120] = [0.69, 0.18, 0.13]
                write(cs.planes(z))
        q = np.zeros((h, w), np.uint8)
        q[30:78, 60:120] = 255
        png(d / "base.png", q)
        q[20:90, 40:138] = 255
        png(d / "permission.png", q)
        save(
            d / "recipe.json",
            {
                "version": 1,
                "layers": [
                    {"name": "neutral fill", "mask": "base.png", "ops": [{"op": "exposure", "ev": 0.6}]}
                ],
            },
        )
        save(
            d / "brief.json",
            dict(
                target="panel",
                change="fill",
                preserve="room",
                operation="layers",
                preservation="pixel_locked",
                generation="code_only",
                reviewed_scope=True,
            ),
        )
        cls.settings = [
            "--recipe",
            d / "recipe.json",
            "--scope-mask",
            d / "permission.png",
            "--need-mask",
            d / "base.png",
        ]

    def setUp(self):
        ctl = patch.dict(os.environ, {"MIRACLE_OPERATOR": "1"})
        ctl.start()
        self.addCleanup(ctl.stop)

    def render(self, d, src, preview=False):
        d.mkdir()
        plan = ["plan", "--source", src, "--brief", self.d / "brief.json", *self.settings]
        offer = call(*plan, "--phase", "offer", *(["--preview-dir", d / "frames"] if preview else []))
        sig = offer["decision_sha256"]
        save(d / "consent.json", dict(gate1="approved", gate2="approved", decision_sha256=sig))
        t = call(
            *plan,
            "--phase",
            "dispatch",
            "--consent",
            d / "consent.json",
            "--out-json",
            d / "ticket.json",
        )
        self.assertTrue(t["can_dispatch"])
        result = call(
            "local-fx",
            "--mode",
            "layers",
            "--source",
            src,
            *self.settings,
            "--archival",
            "--strict",
            "--out-dir",
            d / "out",
            "--ticket",
            d / "ticket.json",
        )
        self.assertEqual(result["status"], "REVIEW", result)
        if preview:
            look = offer["preview"]["items"][0]
            c = Color()
            m = inspect_media(result["delivery_lossless"])
            f = next(frames(result["delivery_lossless"], m))
            self.assertTrue(
                np.array_equal(
                    cv.imread(look["look"])[:, :, ::-1], np.rint(c.rgb(f) * 255).astype("uint8")
                )
            )
        return result

    def test_operator_must_not_skip_approvals(self):
        with self.assertRaises(Refuse):
            call(
                "local-fx",
                "--mode",
                "layers",
                "--source",
                self.src,
                *self.settings,
                "--archival",
                "--strict",
                "--out-dir",
                self.d / "no",
            )
        with self.assertRaises(Refuse):
            call(
                "lock-kf",
                "--base",
                self.d / "base.png",
                "--edited",
                self.d / "permission.png",
                "--output",
                self.d / "no.png",
            )

    def test_preview_review_and_splice(self):
        d = self.d / "local"
        r = self.render(d, self.src, True)
        call("probe", self.src, "--out-json", d / "meta.json", "--cuts", "none")
        a = [
            "splice",
            "--source",
            self.src,
            "--meta",
            d / "meta.json",
            "--edits",
            "1=" + r["delivery_lossless"],
            "--output",
            d / "z.mp4",
            "--archival",
        ]
        with self.assertRaises(Refuse):
            call(*a)
        result = call(*a, "--shot-audits", "1=" + r["audit"], "--save-manifest", d / "v1.json")
        self.assertEqual(result["status"], "REVIEW")
        self.assertEqual(result["shot_audits"]["1"]["preservation"], "pixel_locked")
        report = load(r["audit"])
        report["status"] = "HOLD"
        save(d / "held.json", report)
        with self.assertRaises(Refuse):
            call(*a, "--shot-audits", "1=" + str(d / "held.json"))

    def test_verified_overlap(self):
        d = self.d / "long"
        win = call(
            "cut-windows", "--source", self.src, "--window-frames", 12, "--overlap", 3, "--out-dir", d
        )
        results = [self.render(d / str(i), d / w["video"]) for i, w in enumerate(win["windows"])]
        c = call(
            "stitch-windows",
            "--source",
            self.src,
            "--windows-json",
            d / "windows.json",
            "--clips",
            *[r["delivery_lossless"] for r in results],
            "--window-audits",
            *[r["audit"] for r in results],
            "--archival",
            "--report",
            d / "summary.json",
            "--scope-mask",
            self.d / "permission.png",
            "--need-mask",
            self.d / "base.png",
            "--output",
            d / "joined.mp4",
        )
        self.assertEqual(c["status"], "REVIEW")
        self.assertEqual(c["frames"], 20)
        self.assertEqual(c["protected_worst"], 0)
        self.assertEqual(len(c["joins"]), 1)

    def test_operator_candidate_binding_rejects_different_file(self):
        from types import SimpleNamespace

        d = self.d
        r = d / "cand.json"
        proof = {
            "decision_sha256": "aaaa",
            "contract": {
                "model": "seedance_2_5",
                "packed": "bbbb",
                "ordered_guides": [{"sha256": "ccc"}],
            },
        }
        a = SimpleNamespace(candidate_record=r, cmd="finish", candidate=self.src)
        save(
            r,
            dict(
                decision_sha256="aaaa",
                packed_sha256="bbbb",
                candidate_sha256=sha(self.src),
                model="seedance_2_5",
                guide_sha256=["ccc"],
                take="take-1",
            ),
        )
        bind_candidate(a, proof)
        a.candidate = d / "base.png"
        with self.assertRaises(Refuse):
            bind_candidate(a, proof)

    def test_ink_scoped_only(self):
        g = cv.imread(str(self.d / "base.png"), 0) / 255.0
        v = np.full((*g.shape, 3), 0.25, "f")
        v[g > 0] = [0.65, 0.1, 0.2]
        scope = cv.imread(str(self.d / "permission.png"), 0) > 0
        y, x, d, w = boundary_hue(v, g.astype("f"), scope, None, 4, 110, 0.9)
        self.assertTrue(scope[y, x].all() and np.isfinite(d).all() and np.any(w > 0.01))

    def test_cubic_hole(self):
        keys = {
            0: np.array(
                [[0.1, 0.5], [0.1, 0.05], [0.9, 0.05], [0.9, 0.5], [0.9, 0.95], [0.1, 0.95], [0.1, 0.5]]
            )
        }
        z = paint({"kind": "bezier"}, (120, 200), keys, 0)
        self.assertEqual(z[60, 100], 1)
        self.assertEqual(z[0, 100], 0)

    def test_cannot_waive_mixed_flags(self):
        d = self.d / "hold"
        d.mkdir()
        r = d / "report.json"
        p = d / "decision.json"
        save(p, {})
        save(
            r,
            dict(
                status="HOLD",
                master_status="HOLD",
                web_qc={"status": "REVIEW"},
                render={"strict": True},
                issues={"LOCK_LEAK": [[1, 4]]},
                protected_worst=0,
                exact_decoder_rgb_max_255=0,
            ),
        )
        with self.assertRaises(Refuse):
            call(
                "audit",
                "--source",
                self.src,
                "--candidate",
                self.src,
                "--transition-report",
                r,
                "--decisions",
                p,
                "--out-dir",
                d / "denied",
            )
