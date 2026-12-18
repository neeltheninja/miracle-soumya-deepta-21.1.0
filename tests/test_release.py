"""Integration gates for the repository edition. Local generated test signals only."""

import unittest as ut
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from miraclekit.cli import parser
from miraclekit.common import Refuse, load, run, save
from miraclekit.fields import field
from miraclekit.media import Color, export, frame_hash, inspect_media
from miraclekit.routing import MUSE
from miraclekit.seam import detect


def execute(*params):
    opt = parser().parse_args(list(map(str, params)))
    return opt.func(opt)


class Release(ut.TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        p = self.root = Path(t.name)
        self.source = p / "source.mp4"
        self.small = p / "small.png"
        self.m = dict(width=160, height=96, fps=24, rate="24", count=8, duration=8 / 24, has_audio=False)
        self.base = np.random.default_rng(36).uniform(0.1, 0.6, (96, 160, 3)).astype("f")
        Image.fromarray(np.uint8(self.base * 255)).save(self.small)
        self.movie(self.source, Color(), self.base)

    def movie(self, p, c, b):
        with export(p, self.m, c, lossless=True) as (write, rep):
            for _ in range(8):
                write(c.planes(b))
        return rep

    def test_current_tools(self):
        self.assertFalse(execute("doctor")["missing"])

    def test_full_range_yuv_decoded_exact(self):
        f = self.root / "range.mp4"
        rep = self.movie(f, Color(full=True), self.base)
        self.assertEqual(rep["decoded_yuv_sha256"], frame_hash(f, inspect_media(f)))

    def test_hdr_no_unlabelled_conform(self):
        p = self.root / "pq.mp4"
        self.movie(p, Color(10, "bt2020nc", False, "smpte2084", "bt2020"), self.base)
        with self.assertRaises(Refuse):
            execute("normalize", p, "--output", self.root / "out.mp4")
        res = execute("normalize", p, "--tone-map", "--output", self.root / "outSDR.mp4")
        self.assertTrue(res["tone_map"])
        self.assertFalse(inspect_media(res["output"])["is_hdr"])

    def test_preserve_both_audio_tracks(self):
        p = self.root / "two.mp4"
        run(
            "-i",
            self.source,
            "-f",
            "lavfi",
            "-i",
            "sine=f=440:r=48000:d=0.333333",
            "-f",
            "lavfi",
            "-i",
            "sine=f=335:r=48000:d=0.333333",
            "-map",
            "0:v:0",
            "-map",
            "1:a",
            "-map",
            "2:a",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            p,
        )
        result = execute(
            "local-fx",
            "--mode",
            "gain",
            "--whole",
            "--ev",
            ".33",
            "--source",
            p,
            "--out-dir",
            self.root / "tracks",
            "--quick",
        )
        data = load(result["audit"])
        self.assertEqual(data["audio"]["status"], "pcm_match")
        self.assertEqual(len(data["audio"]["tracks"]), 2)
        self.assertTrue(all(t["payload_match"] for t in data["audio"]["tracks"]))

    def test_transcode_not_marked_exact(self):
        p = self.root / "pcm.mov"
        run(
            "-i",
            self.source,
            "-f",
            "lavfi",
            "-i",
            "sine=f=440:r=48000:d=0.333333",
            "-map",
            "0:v:0",
            "-map",
            "1:a",
            "-c:v",
            "copy",
            "-c:a",
            "pcm_s16le",
            p,
        )
        result = execute("normalize", p, "--audio", "aac", "--output", self.root / "transcoded.mp4")
        self.assertEqual(result["audio"]["status"], "transcoded")
        self.assertFalse(result["exact_audio_match"])

    def test_missing_region_keys(self):
        p = self.root / "keys.json"
        save(p, {"regions": [{"kind": "box", "span": [2, 8], "keys": {"1": [0.1, 0.2, 0.25, 0.35]}}]})
        with self.assertRaises(Refuse):
            execute(
                "regions", "--source", self.source, "--spec", p, "--output", self.root / "region.npy"
            )

    def test_moving_focus_holes(self):
        p = self.root / "keys.json"
        save(
            p,
            {
                "frames": 8,
                "regions": [
                    {
                        "kind": "box",
                        "span": [1, 8],
                        "keys": {"1": [0.1, 0.1, 0.4, 0.9], "7": [0.6, 0.1, 0.9, 0.9]},
                    },
                    {"kind": "ellipse", "op": "subtract", "keys": {"0": [0.18, 0.4, 0.30, 0.6]}},
                ],
            },
        )
        o = self.root / "track.npy"
        result = execute(
            "regions",
            "--source",
            self.source,
            "--spec",
            p,
            "--output",
            o,
            "--preview",
            self.root / "scope.jpg",
        )
        v = np.load(o)
        self.assertEqual(result["active"], [[1, 8]])
        self.assertEqual(v[1, 48, 35], 0)
        self.assertEqual(v[7, 50, 110], 255)
        self.assertFalse(v[0].any())
        self.assertFalse(v[7, 48, 35])

    def test_focus_rejects_remote_change(self):
        s = np.full((128, 256, 3), 0.19, "f")
        e = s.copy()
        e[33:75, 40:70, 0] = 0.82
        e[33:75, 175:214, 1] = 0.85
        seed = np.zeros(s.shape[:2], "f")
        seed[40:45, 52:56] = 1
        alpha, _ = detect(s, e, focus=seed, localize=True)
        self.assertEqual(alpha[43, 50], 1)
        self.assertEqual(alpha[48, 190], 0)

    def test_muse_reference_board(self):
        b = self.root / "brief.json"
        save(
            b,
            {
                "operation": "rebuild",
                "target": "a glass ornament",
                "preserve": "art direction",
                "change": "new performance",
                "accept_new_motion": True,
                "model": MUSE,
                "aspect": "16:9",
                "image_count": 1,
                "seconds": 5,
            },
        )
        out = execute("plan", "--source", self.source, "--brief", b, "--board", self.small)
        self.assertEqual(out["board"][0]["role"], "@Image1")
        self.assertFalse(out["source_clip"])
        self.assertFalse(out["auto_submit"])

    def test_muse_rejects_stale_board(self):
        b = self.root / "brief.json"
        save(
            b,
            {
                "operation": "rebuild",
                "target": "new",
                "preserve": "appearance",
                "change": "new performance",
                "accept_new_motion": True,
                "model": MUSE,
                "aspect": "16:9",
                "image_count": 2,
                "seconds": 5,
            },
        )
        with self.assertRaises(Refuse):
            execute("plan", "--source", self.source, "--brief", b, "--board", self.small)

    def test_direct_rejects_global_drift(self):
        p = self.root / "inverted.mp4"
        self.movie(p, Color(), self.base + 0.2)
        r = execute(
            "finish",
            "--source",
            self.source,
            "--candidate",
            p,
            "--quick",
            "--out-dir",
            self.root / "bad",
        )
        self.assertIn("BROAD_DRIFT", r["issues"])
        self.assertEqual(r["status"], "HOLD")
        r = execute(
            "finish",
            "--source",
            self.source,
            "--candidate",
            p,
            "--quick",
            "--global-restyle",
            "--out-dir",
            self.root / "global",
        )
        self.assertEqual(r["status"], "REVIEW")

    def test_bad_mask_length_rejected(self):
        short = self.root / "short.npy"
        np.save(short, np.ones((7, 96, 160), "f"))
        with self.assertRaises(Refuse):
            next(field(short, self.m))

    def test_embedded_alpha_not_luma(self):
        video = self.root / "matte.mov"
        rgba = np.zeros((96, 160, 4), "uint8")
        rgba[..., 2] = 255
        rgba[:, :80, 3] = 255
        im = self.root / "a.png"
        Image.fromarray(rgba).save(im)
        run(
            "-loop",
            "1",
            "-framerate",
            "24",
            "-t",
            "0.333333",
            "-i",
            im,
            "-frames:v",
            "8",
            "-an",
            "-c:v",
            "qtrle",
            "-pix_fmt",
            "argb",
            video,
        )
        mask = next(field(video, self.m))
        self.assertGreater(mask[12, 15], 0.99)
        self.assertLess(mask[30, 120], 0.01)

    def test_wrong_clock_cannot_become_a_match(self):
        self.assertFalse(inspect_media(self.source)["needs_normalize"])
        with self.assertRaises(Refuse):
            execute(
                "finish",
                "--source",
                self.source,
                "--candidate",
                self.source,
                "--active-span",
                "0,2",
                "--out-dir",
                self.root / "bad",
            )

    def test_protected_witness_catches_noop_target(self):
        p = self.root / "target.png"
        Image.fromarray(np.full((96, 160), 255, "uint8")).save(p)
        r = execute(
            "audit",
            "--source",
            self.source,
            "--candidate",
            self.source,
            "--need-mask",
            p,
            "--quick",
            "--out-dir",
            self.root / "q",
        )
        self.assertEqual(r["issues"]["MISSING_REQUIRED"], [[0, 8]])
        self.assertEqual(r["status"], "HOLD")

    def test_transmission_fields(self):
        for pattern in ((96, 160), (8, 96, 160), (96, 160, 3), (8, 96, 160, 3)):
            p = self.root / "tau.npy"
            np.save(p, np.full(pattern, 0.75, "f"))
            samples = list(field(p, self.m, "transmission"))
            self.assertEqual(len(samples), 8)
            self.assertAlmostEqual(float(np.mean(samples[5])), 0.75)

    def test_empty_focus_keeps_no_object(self):
        s = np.full((130, 266, 3), 0.2, "f")
        z = s.copy()
        z[40:80, 42:120] = 0.9
        mask = np.zeros(s.shape[:2], "f")
        alpha, r = detect(s, z, focus=mask, localize=True)
        self.assertFalse(alpha.any())

    def test_png_scope_enforces_edges_after_guidance(self):
        s = self.base.copy()
        g = s.copy()
        g[25:83, 23:120] = [0.9, 0.1, 0.07]
        im = self.root / "paint.png"
        Image.fromarray(np.uint8(g * 255)).save(im)
        support = np.zeros((96, 160), "uint8")
        support[32:64, 40:92] = 255
        path = self.root / "scope.png"
        Image.fromarray(support).save(path)
        out = self.root / "result.png"
        report = execute(
            "lock-kf",
            "--base",
            self.small,
            "--edited",
            im,
            "--mode",
            "surface",
            "--edit-mask",
            path,
            "--output",
            out,
        )
        self.assertEqual(report["status"], "REVIEW")
        result = np.array(Image.open(out))
        self.assertTrue(np.array_equal(result[support == 0], np.uint8(s * 255)[support == 0]))

    def test_strict_reject_without_control(self):
        with self.assertRaises(Refuse):
            execute(
                "local-fx",
                "--mode",
                "gain",
                "--ev",
                "1",
                "--whole",
                "--strict",
                "--source",
                self.source,
                "--out-dir",
                self.root / "no",
            )
