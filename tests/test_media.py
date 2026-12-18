"""End-to-end regression suite. All media generated locally in temporary directories."""

import unittest as ut
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np
from PIL import Image

from miraclekit.cli import parser
from miraclekit.common import Refuse, load, run, save, sha
from miraclekit.media import Color, export, frame_hash, inspect_media, pcm


def call(*argv):
    args = parser().parse_args(list(map(str, argv)))
    return args.func(args)


class Integration(ut.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        cls.d = d = Path(cls.temp.name)
        cls.src = d / "src.mp4"
        cls.edit = d / "edit.mp4"
        w = cls.w = 256
        h = cls.h = 144
        n = cls.n = 18
        cls.shape = (h, w)
        cls.m = m = dict(width=w, height=h, count=n, rate="24", fps=24, duration=n / 24, has_audio=False)
        cls.bg = np.random.default_rng(98).uniform(0.22, 0.36, (h, w, 3)).astype("f")
        mono = np.full((h, w), 0.0, "f")
        mono[43:100, 51:184] = 1
        cls.mask = d / "mask.png"
        Image.fromarray((mono * 255).astype("uint8")).save(cls.mask)
        cls.tpl = d / "art.png"
        a = np.zeros((27, 38, 4), "uint8")
        a[1:-1, 1:-1] = [55, 218, 135, 255]
        Image.fromarray(a).save(cls.tpl)
        cls.zero = d / "blank.png"
        Image.fromarray(np.zeros((h, w), "uint8")).save(cls.zero)
        cls.plate = d / "plate.png"
        Image.fromarray((cls.bg * 255).astype("uint8")).save(cls.plate)
        cls.guard = d / "hand.png"
        g = np.zeros((h, w), "uint8")
        g[56:75, 93:117] = 255
        Image.fromarray(g).save(cls.guard)
        cls.need = d / "need.png"
        needs = np.zeros((n, h, w), "f")
        mattes = np.zeros_like(needs)
        cls.moving = d / "moving.npy"
        scope = np.zeros_like(g)
        scope[30:116, 34:204] = 255
        cls.allow = d / "allow.png"
        Image.fromarray(scope).save(cls.allow)
        for k in range(n):
            x = 60 + k * 3
            mattes[k, 50:96, x : x + 52] = 1
            needs[k, 62:80, x + 6 : x + 43] = 1
        np.save(cls.moving, mattes)
        Image.fromarray((needs[1] * 255).astype("uint8")).save(cls.need)
        cls.needs = d / "need.npy"
        np.save(cls.needs, needs)

        def movie(p, pat, cs=Color()):
            with export(p, m, cs, lossless=True) as (write, receipt):
                for k in range(n):
                    f = cls.bg.copy()
                    f[mattes[k] > 0] = pat
                    f[g > 0] = [0.57, 0.47, 0.21]
                    write(cs.planes(f))

        movie(d / "mute.mp4", [0.78, 0.13, 0.08])
        movie(cls.edit, [0.09, 0.25, 0.85])
        cls.ten = d / "ten.mp4"
        movie(cls.ten, [0.88, 0.13, 0.08], Color(10))
        cls.wav = d / "voice.wav"
        run(
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=430:sample_rate=48000:duration=0.75",
            "-c:a",
            "pcm_s16le",
            cls.wav,
        )
        run(
            "-i",
            d / "mute.mp4",
            "-i",
            cls.wav,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            cls.src,
        )
        cls.meta = d / "meta.json"
        call("probe", cls.src, "--cuts", "9", "--out-json", cls.meta)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def tmp(self):
        return self.d / self._testMethodName

    def test_foreground_transmission_and_holdout(self):
        r = call(
            "local-fx",
            "--mode",
            "glass",
            "--source",
            self.src,
            "--mask",
            self.moving,
            "--old-bg",
            self.plate,
            "--new-bg",
            self.zero,
            "--flat-glass",
            "--transmission",
            ".6,.7,.8",
            "--glass-only",
            "--out-dir",
            self.tmp(),
            "--protect-mask",
            self.guard,
            "--scope-mask",
            self.allow,
            "--archival",
            "--strict",
            "--quick",
        )
        self.assertEqual(r["protected_worst"], 0)
        self.assertTrue(r["exact_audio_match"])
        self.assertEqual(r["status"], "REVIEW")

    def test_unknown_glass_does_not_fallback_to_cutout(self):
        with self.assertRaises(Refuse):
            call(
                "local-fx",
                "--mode",
                "glass",
                "--source",
                self.src,
                "--mask",
                self.mask,
                "--old-bg",
                self.plate,
                "--new-bg",
                self.zero,
                "--out-dir",
                self.tmp(),
            )

    def test_coverage_from_seeds(self):
        seed = self.d / "keys.json"
        save(seed, {"0": "mask.png", "17": "mask.png"})
        out = self.d / "track.npy"
        r = call(
            "track",
            "--source",
            self.src,
            "--seeds",
            seed,
            "--hidden",
            "6-7",
            "--max-gap",
            "12",
            "--output",
            out,
        )
        data = np.load(out)
        self.assertEqual(data.shape, (self.n, *self.shape))
        self.assertFalse(data[6:8].any())
        self.assertEqual(data[0, 60, 60], 1)
        self.assertEqual(r["frames"], self.n)

    def test_preflight_and_roi(self):
        d = self.tmp()
        r = call(
            "auto-roi",
            "--source",
            self.src,
            "--full-frame",
            "--from-mask",
            self.moving,
            "--n-anchors",
            "4",
            "--out-dir",
            d,
            "--require-ltx",
        )[1]
        self.assertEqual(len(r["keyframe_times"]), 4)
        self.assertTrue(Path(r["shot_video"]).exists())
        self.assertEqual(r["heroes"]["entry"]["shot_frame"], 0)
        self.assertEqual(r["heroes"]["exit"]["shot_frame"], 17)
        f = self.d / "job.json"
        save(
            f,
            dict(
                operation="swap",
                target="box",
                change="blue",
                preserve="other",
                model="ltx_2_5_shot_edit",
            ),
        )
        result = call("plan", "--source", r["roi_video"], "--brief", f, "--roi-meta", r["roi_meta"])
        self.assertEqual(result["status"], "CONFIRM_EDIT")

    def test_padding_preserves_first_last(self):
        d = self.tmp()
        r = call("auto-roi", "--source", self.src, "--full-frame", "--pad-min-s", "4.1", "--out-dir", d)[
            1
        ]
        self.assertGreater(r["out_frames"], 96)
        self.assertEqual(r["active_frames"], self.n)
        res = call(
            "finish",
            "--source",
            r["shot_video"],
            "--candidate",
            r["roi_video"],
            "--roi-meta",
            r["roi_meta"],
            "--out-dir",
            d / "cut",
            "--quick",
        )
        m = load(d / "cut" / "audit.json")
        self.assertEqual(res["frames"], 18)
        self.assertEqual(m["render"]["layers"][0]["candidate_indices"], list(range(18)))

    def test_direct_no_rgb_roundtrip(self):
        d = self.tmp()
        r = call(
            "finish",
            "--source",
            self.src,
            "--candidate",
            self.edit,
            "--archival",
            "--out-dir",
            d,
            "--timing",
            "exact",
            "--hard-frames",
            "0-3,17",
            "--need-mask",
            self.needs,
        )
        self.assertEqual(r["status"], "REVIEW")
        self.assertTrue(r["exact_audio_match"])
        m = inspect_media(self.edit)
        z = Path(r["delivery_lossless"])
        self.assertEqual(frame_hash(self.edit, m), frame_hash(z, inspect_media(z)))
        self.assertEqual(pcm(z, 0), pcm(self.src, 0))
        self.assertTrue((d / "frame_000017.png").exists())

    def test_strict_yuv_chroma_protect(self):
        r = call(
            "smart-seam",
            "--source",
            self.src,
            "--candidate",
            self.edit,
            "--scope-mask",
            self.allow,
            "--protect-mask",
            self.guard,
            "--need-mask",
            self.needs,
            "--strict",
            "--archival",
            "--out-dir",
            self.tmp(),
            "--no-ecc",
            "--push",
            "3",
            "--taper",
            "6",
            "--quick",
        )
        self.assertEqual(r["protected_worst"], 0)
        self.assertTrue(r["exact_audio_match"])
        self.assertFalse(r["issues"])

    def test_mixed_clock_input_blocked(self):
        wrong = self.d / "bad.npy"
        np.save(wrong, np.ones((self.n - 1, *self.shape), "f"))
        with self.assertRaises(Refuse):
            call(
                "local-fx",
                "--mode",
                "tint",
                "--source",
                self.src,
                "--mask",
                wrong,
                "--out-dir",
                self.tmp(),
                "--hex-color",
                "#FFFFFF",
            )

    def test_full_10bit(self):
        r = call(
            "local-fx",
            "--mode",
            "gain",
            "--source",
            self.ten,
            "--whole",
            "--ev",
            "0.15",
            "--archival",
            "--keep-10bit",
            "--quick",
            "--out-dir",
            self.tmp(),
        )
        m = inspect_media(r["delivery_lossless"])
        self.assertEqual(m["depth"], 10)
        self.assertEqual(m["codec"], "hevc")

    def test_wardrobe_art(self):
        keys = self.d / "mesh.json"
        save(
            keys,
            {
                "0": [[[48, 40], [109, 42], [180, 41]], [[48, 105], [109, 108], [180, 103]]],
                "17": [[[57, 40], [116, 44], [189, 40]], [[57, 102], [116, 108], [189, 103]]],
            },
        )
        r = call(
            "local-fx",
            "--mode",
            "garment",
            "--source",
            self.src,
            "--mask",
            self.moving,
            "--mesh",
            keys,
            "--decal-png",
            self.tpl,
            "--protect-mask",
            self.guard,
            "--out-dir",
            self.tmp(),
            "--quick",
        )
        self.assertEqual(r["frames"], 18)
        self.assertTrue(r["exact_audio_match"])

    def test_local_modes(self):
        corners = "[[45,38],[163,41],[158,99],[50,99]]"
        ops = {
            "decal": ["--quad", corners, "--decal-png", self.tpl],
            "tint": ["--hex-color", "#18BC84", "--preserve-steam"],
            "shadow": ["--ev", "-.4"],
            "bg": ["--new-bg", self.plate, "--straight"],
            "cleanplate": ["--amodal-plate", self.plate, "--static-plate"],
            "relight-gloss": ["--candidate", self.edit],
            "reflection": [
                "--quad",
                corners,
                "--source-quad",
                corners,
                "--new-bg",
                self.plate,
                "--old-bg",
                self.zero,
            ],
        }
        for mode, args in ops.items():
            with self.subTest(mode=mode):
                result = call(
                    "local-fx",
                    "--source",
                    self.src,
                    "--mask",
                    self.mask,
                    "--mode",
                    mode,
                    *args,
                    "--out-dir",
                    self.tmp() / mode,
                    "--quick",
                )
                self.assertEqual(result["frames"], self.n)
                self.assertEqual(result["status"], "REVIEW")

    def test_rotation(self):
        p = self.d / "rot.mp4"
        run("-display_rotation", "90", "-i", self.src, "-c", "copy", p)
        self.assertTrue(inspect_media(p)["needs_normalize"])
        d = self.d / "upright.mp4"
        rep = call("normalize", p, "--output", d)
        self.assertEqual(rep["height"], self.w)
        self.assertTrue(rep["exact_audio_match"])
        self.assertEqual(inspect_media(d)["rotation"], 0)

    def test_uneven_pts(self):
        p = self.d / "vfr.mp4"
        run(
            "-i",
            self.src,
            "-vf",
            "setpts=PTS+gte(N\\,8)/(12*TB)",
            "-fps_mode",
            "vfr",
            "-c:v",
            "libx264",
            "-an",
            p,
        )
        self.assertTrue(inspect_media(p)["is_vfr"])
        d = self.d / "cfr.mp4"
        call("normalize", p, "--fps", "24", "--output", d)
        self.assertFalse(inspect_media(d)["is_vfr"])

    def test_stitch_at_same_instant(self):
        d = self.tmp()
        wm = call(
            "cut-windows", "--source", self.src, "--window-frames", 11, "--overlap", 3, "--out-dir", d
        )
        p = [d / w["video"] for w in wm["windows"]]
        self.assertEqual(wm["windows"][1]["anchor_from_prev"], 8)
        call("last-frame", "--video", p[0], "--frame", 8, "--output", d / "a.png")
        call("last-frame", "--video", p[1], "--frame", 0, "--output", d / "b.png")
        self.assertLess(np.mean(cv.absdiff(cv.imread(str(d / "a.png")), cv.imread(str(d / "b.png")))), 5)
        r = call(
            "stitch-windows",
            "--source",
            self.src,
            "--windows-json",
            d / "windows.json",
            "--clips",
            *p,
            "--output",
            d / "long.mp4",
        )
        self.assertEqual(r["frames"], 18)
        self.assertTrue(r["exact_audio_match"])
        self.assertEqual(r["status"], "REVIEW")

    def test_splice_non_idr_and_revert(self):
        d = self.tmp()
        d.mkdir()
        p = d / "part.mp4"
        run("-i", self.edit, "-frames:v", 9, "-an", "-c:v", "libx264", "-qp", "0", p)
        receipt = call(
            "splice",
            "--source",
            self.src,
            "--meta",
            self.meta,
            "--edits",
            f"1={p}",
            "--save-manifest",
            d / "versions/v1.json",
            "--archival",
            "--output",
            d / "v1.mp4",
        )
        self.assertTrue(receipt["exact_audio_match"])
        self.assertEqual(receipt["mode"], "lossless_encode")
        v2 = call(
            "splice",
            "--source",
            self.src,
            "--meta",
            self.meta,
            "--manifest",
            d / "versions/v1.json",
            "--edits",
            "1=source",
            "--save-manifest",
            d / "versions/v2.json",
            "--archival",
            "--output",
            d / "v2.mp4",
        )
        self.assertEqual(v2["frames"], 18)
        self.assertEqual(
            frame_hash(d / "v2.mp4", inspect_media(d / "v2.mp4")),
            frame_hash(self.src, inspect_media(self.src)),
        )
        p.write_bytes(b"wrong")
        with self.assertRaises(Refuse):
            call(
                "splice",
                "--source",
                self.src,
                "--meta",
                self.meta,
                "--manifest",
                d / "versions/v1.json",
                "--output",
                d / "bad.mp4",
            )

    def test_mux_voice_and_bed(self):
        for i, rest in enumerate(([], ["--background", self.wav, "--bg-gain", ".18"])):
            r = call(
                "mux-stems",
                "--video",
                self.src,
                "--voice",
                self.wav,
                "--output",
                self.d / f"mix{i}.mp4",
                *rest,
            )
            self.assertEqual(r["frames"], 18)

    def test_review_bind_retakes(self):
        d = self.tmp()
        report = call(
            "review",
            "--source",
            self.src,
            "--candidate",
            self.edit,
            "--meta",
            self.meta,
            "--label",
            "</script>",
            "--id",
            "demo",
            "--out-dir",
            d,
        )
        self.assertTrue((d / "comparison.mp4").exists())
        self.assertNotIn("viewer", report)
        self.assertFalse(any(d.glob("*.html")))
        save(d / "list.json", {"demo": "clip.json"})
        save(d / "bindings.json", {"demo": "https://media.invalid/comparison.mp4"})
        cat = d / "studio.json"
        out = call("catalog", "--clips", d / "list.json", "--urls", d / "bindings.json", "--output", cat)
        page = Path(out["page"]).read_text()
        self.assertNotIn("media.invalid", page)
        self.assertNotIn("localStorage", page)
        self.assertIn("window.frameo", page)
        self.assertEqual(load(cat)["clips"][0]["label"], "</script>")
        mark = {
            "redo": True,
            "clip": "demo",
            "frame": 15,
            "note": "red edge",
            "digest": sha(self.edit),
            "revision": "v1",
        }
        file = d / "answers.json"

        def resolve():
            save(file, dict(artifact_id="test-review", version=2, answers=[mark]))
            return call(
                "retakes",
                "--catalog",
                cat,
                "--answers",
                file,
                "--artifact-id",
                "test-review",
                "--version",
                "2",
                "--catalog-sha256",
                out["catalog_sha256"],
                "--output",
                d / "jobs.json",
            )

        self.assertEqual(list(resolve()["retakes"]), ["demo:2"])
        mark["revision"] = "stale"
        with self.assertRaises(Refuse):
            resolve()

    def test_batch_hold_on_noop(self):
        d = self.tmp()
        d.mkdir()
        p = d / "recipe.json"
        save(
            p,
            {
                "steps": [
                    {
                        "name": "unchanged",
                        "argv": [
                            "audit",
                            "--source",
                            str(self.src),
                            "--candidate",
                            str(self.src),
                            "--out-dir",
                            str(d / "qc"),
                            "--quick",
                        ],
                    },
                    {"name": "later", "argv": ["doctor"]},
                ]
            },
        )
        result = call("batch", "--recipe", p, "--report", d / "run.json")
        self.assertEqual(result["status"], "HOLD")
        self.assertEqual(result["complete"], 1)

    def test_two_regions(self):
        d = self.tmp()
        d.mkdir()
        mp = d / "extra.json"
        save(mp, dict(roi=[138, 0, 118, 144], active_span=[0, 17], out_frames=18))
        result = call(
            "smart-seam",
            "--source",
            self.src,
            "--candidate",
            self.edit,
            "--roi",
            "0,0,124,144",
            "--extra",
            f"{self.edit}:{mp}",
            "--full-frame-cand",
            "--no-ecc",
            "--push",
            3,
            "--taper",
            4,
            "--out-dir",
            d,
            "--quick",
        )
        self.assertEqual(len(load(d / "audit.json")["render"]["layers"]), 2)
        self.assertTrue(result["exact_audio_match"])

    def test_window_archive(self):
        r = call(
            "finish",
            "--source",
            self.src,
            "--candidate",
            self.edit,
            "--roi",
            "12,4,224,136",
            "--mode",
            "window",
            "--full-frame-cand",
            "--no-ecc",
            "--archival",
            "--scope-mask",
            self.allow,
            "--strict",
            "--feather",
            "18",
            "--quick",
            "--out-dir",
            self.tmp(),
        )
        self.assertEqual(r["protected_worst"], 0)
        self.assertEqual(r["frames"], 18)
