"""Analytic invariants. No hosted calls, fixture downloads or network access."""

import json
import unittest as ut
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from miraclekit.cli import parser
from miraclekit.clock import align_indices
from miraclekit.common import Refuse, box, ids, save, sha, spans
from miraclekit.fields import field
from miraclekit.motion import Stabilizer, apply_fit, fit
from miraclekit.optics import glass, pyramid, reflection, replace_background, retinex, tint
from miraclekit.prep import anchors, roi_path, window_bounds
from miraclekit.routing import COMPOSITE, FLASH, HW, LTX, MUSE, OMNI, SEED, WAN, plan
from miraclekit.seam import border_mask, detect
from miraclekit.surfaces import interpolate, mesh_map
from miraclekit.transfer import HLG, PQ, SRGB, Color, decode, encode, from_lab, oklab, srgb_hex


def command(*argv):
    a = parser().parse_args(list(map(str, argv)))
    return a.func(a)


class TestUnits(ut.TestCase):
    def test_command_inventory(self):
        commands = set(parser()._subparsers._group_actions[0].choices)
        self.assertEqual(
            commands,
            set(
                "probe normalize auto-roi lock-kf fuse-keyframes cut-windows last-frame stitch-windows smart-seam finish local-fx heal-frames splice mux-stems sketch isolate selftest doctor plan track audit review catalog sheet retakes batch regions intake prep-batch dual-finish assemble-both".split()
            ),
        )

    def test_anchors(self):
        for n in range(1, 270):
            area = [0] * (n // 2) + [1] * (n - n // 2)
            chosen = anchors(n, np.linspace(0, 100, n), area, count=4)
            frames = [i for tag, i in chosen]
            self.assertEqual(frames, sorted(set(frames)))
            self.assertEqual(frames[0], n // 2)
            self.assertEqual(frames[-1], n - 1)
            self.assertEqual(len(frames), min(4, n - n // 2))
        with self.assertRaises(Refuse):
            anchors(4, [2] * 4, [0] * 4)

    def test_gap_anchors(self):
        areas = [0, 0, 0.05, 0.3, 0.8, 1, 1, 0, 0, 0, 0.6, 0.9, 0.3, 0, 0]
        got = dict(anchors(len(areas), [1] * len(areas), areas, count=4))
        self.assertEqual(got["entry"], 3)
        self.assertEqual(got["exit"], 12)
        self.assertIn(10, got.values())

    def test_windows_preserve_correspondence(self):
        for N in [1, 12, 219, 220, 221, 431, 620, 780, 7200, 17999]:
            W = window_bounds(N, 220, 12)
            self.assertEqual(W[-1]["stop"], N)
            self.assertEqual(sum(w["frames"] - w["overlap_prev"] for w in W), N)
            for j in range(1, len(W)):
                self.assertEqual(W[j]["start"], W[j - 1]["start"] + W[j]["anchor_from_prev"])
                self.assertEqual(W[j]["start"] + 12, W[j - 1]["stop"])
                self.assertLessEqual(W[j]["frames"], 220)

    def test_banded_alignment(self):
        s = np.eye(12, dtype="f")
        c = np.vstack((s[:5], s[4], s[5:]))
        idx = align_indices(s, c)
        self.assertEqual((idx[0], idx[-1]), (0, 12))
        self.assertTrue(np.all(np.diff(idx) >= 0))
        self.assertTrue(np.all(s == c[idx]))
        for a, b in [(8, 40), (30, 12), (68, 73), (73, 68), (144, 119)]:
            idx = align_indices(np.ones((a, 2)), np.ones((b, 2)))
            self.assertEqual(idx, np.rint(np.linspace(0, b - 1, a)).astype(int).tolist())

    def test_ranges(self):
        self.assertEqual(ids("1,3-5,4", 8), [1, 3, 4, 5])
        self.assertEqual(spans([1, 2, 3, 5]), [[1, 4], [5, 6]])
        with self.assertRaises(Refuse):
            ids("8", 8)
        with self.assertRaises(Refuse):
            box("3,2,10,10", 100, 100)

    def test_follow_encloses_every_sample(self):
        bounds = [None] + [(10 + i * 36, 120, 75 + i * 36, 210) for i in range(50)] + [None]
        path = roi_path(bounds, 1920, 1080, follow=True, margin=64, aspect="16:9")
        self.assertGreater(path[-1][0], path[0][0] + 900)
        for p, q in zip(bounds, path):
            x, y, w, h = box(q, 1920, 1080)
            if p:
                self.assertTrue(x <= p[0] < p[2] <= x + w and y <= p[1] < p[3] <= y + h)
        with self.assertRaises(Refuse):
            roi_path(bounds, 1920, 1080, margin=64, aspect="16:9")

    def test_native_planes(self):
        rng = np.random.default_rng(9)
        for precision in (8, 10):
            for full in (True, False):
                cs = Color(precision, full=full)
                rgb = rng.random((54, 80, 3), dtype="f")
                q = cs.planes(rgb)
                src = cs.rgb(q)
                self.assertTrue(
                    all(
                        np.array_equal(a, b)
                        for a, b in zip(q, cs.planes(src, q, src, np.ones((54, 80), bool)))
                    )
                )
                allowed = np.ones(src.shape[:2], bool)
                allowed[10, 11] = False
                z = cs.planes(1 - src, q, src, allowed)
                self.assertEqual(q[0][10, 11], z[0][10, 11])
                self.assertEqual(q[1][5, 5], z[1][5, 5])
                self.assertEqual(q[2][5, 5], z[2][5, 5])

    def test_color_round_trip(self):
        x = np.arange(1, 256, dtype="f") / 255
        for t in [SRGB, "bt709", HLG, PQ]:
            np.testing.assert_allclose(encode(decode(x, t), t), x, atol=0.0004)
        color = np.float32([[[0.12, 0.48, 0.25]]])
        np.testing.assert_allclose(from_lab(oklab(color)), color, atol=1e-5)

    def test_mismatched_hdr_rejected(self):
        with self.assertRaises(Refuse):
            Color().convert(np.zeros((3, 3, 3), "f"), Color(10, "bt2020nc", False, PQ, "bt2020"))

    def test_soft_shadow_and_hair(self):
        q = np.linspace(0, 1, 129, dtype="f")[None, :].repeat(20, axis=0)
        fg = np.full((*q.shape, 3), 0.2, "f")
        old = fg * 2
        new = fg * 3
        current = old * (1 - q[..., None]) + fg * q[..., None]
        true = fg * q[..., None] + new * (1 - q[..., None])
        result = replace_background(current, q, new, old=old)
        np.testing.assert_allclose(result, true, atol=1e-6)
        self.assertGreater(len(np.unique(result[0, :, 0])), 123)

    def test_no_black_fringe_without_core(self):
        a = np.full((64, 64), 0.46, "f")
        c = np.full((64, 64, 3), 0.42, "f")
        np.testing.assert_allclose(replace_background(c, a, c), c, atol=1e-6)

    def test_refractive_displacement(self):
        alpha = np.zeros((40, 96), "f")
        alpha[:, 20:73] = 1
        alpha[:, 20] = 0.5
        f = np.zeros((40, 96, 2), "f")
        f[:, :, 0] = 3
        old = np.full((40, 96, 3), 0.2, "f")
        new = np.linspace(0.1, 0.6, 96, dtype="f")[None, :, None] * np.ones_like(old)
        tau = np.float32([0.6, 0.7, 0.9])
        spec = 0.07
        src = (1 - alpha[..., None]) * old + alpha[..., None] * (spec + old * tau)
        z = glass(src, alpha, old, new, tau, f)
        np.testing.assert_allclose(z[:, 22:70], spec + new[:, 25:73] * tau, atol=1e-6)
        np.testing.assert_allclose(z[:, 0:19], new[:, 0:19], atol=1e-6)
        np.testing.assert_allclose(glass(src, alpha, old, old, tau, f), src, atol=1e-6)
        np.testing.assert_allclose(
            glass(src, alpha, old, new, tau, f, only_glass=True)[:, 0:19], src[:, 0:19], atol=1e-6
        )

    def test_rotated_reflection_only_hits_receiver(self):
        b = np.zeros((100, 100, 3), "f")
        a = b.copy()
        a[5:15, 6:16, 1] = 0.6
        mat = np.float32([[0, -1, 96], [1, 0, 5], [0, 0, 1]])
        mask = np.zeros((100, 100), "f")
        mask[:, :92] = 1
        out = reflection(b, a, b, mat, mask, 0.5, 0)
        self.assertAlmostEqual(float(out[15, 88, 1]), 0.3, places=5)
        self.assertFalse(out[:, 92:].any())

    def test_oklab_dark_to_white(self):
        s = np.full((42, 54, 3), 0.008, "f")
        m = np.ones(s.shape[:2], "f")
        out, ref = tint(s, m, "#F5F5F5")
        np.testing.assert_allclose(out[10, 10], srgb_hex("#F5F5F5"), atol=2e-5)
        self.assertGreater(ref, 0)

    def test_pyramid_limits(self):
        rng = np.random.default_rng(4)
        s = rng.random((63, 69, 3), dtype="f")
        b = 1 - s
        alpha = np.zeros((63, 69), "f")
        alpha[:, 20:43] = 0.4
        alpha[:, 43:] = 1
        z = pyramid(s, b, alpha)
        self.assertTrue((z <= np.maximum(s, b) + 0.000001).all())
        self.assertTrue((z >= np.minimum(s, b) - 0.000001).all())
        self.assertTrue(np.array_equal(z[:, :20], s[:, :20]))
        self.assertTrue(np.array_equal(z[:, 43:], b[:, 43:]))

    def test_retinex_rejects_old_silhouette(self):
        a = np.zeros((120, 330, 3), "f")
        a[:, 100:200] = 1
        b = np.full_like(a, 0.2)
        z = retinex(a, b, 0.9, True)
        self.assertLess(float(np.max(np.abs(z - b))), 0.005)

    def test_receiver_and_split(self):
        s = np.full((216, 384, 3), 0.18, "f")
        v = s.copy()
        v[60:150, 40:96] = (0.9, 0.1, 0.1)
        v[70:140, 122:125] = (0.9, 0.2, 0.3)
        v[20:60, 250:340] = 0.202
        receiver = np.zeros(s.shape[:2], "f")
        receiver[16:66, 238:346] = 1
        alpha, r = detect(s, v, effects=receiver)
        self.assertGreater(r["island_count"], 1)
        self.assertEqual(alpha[86, 123], 1)
        self.assertEqual(alpha[36, 280], 1)
        self.assertEqual(alpha[200, 372], 0)

    def test_border_never_spans_target(self):
        a = border_mask(300, 150, [0, 40, 300, 150], (700, 500), 30)
        self.assertEqual(a[40, 0], 1)
        self.assertEqual(a[50, 299], 0)
        self.assertEqual(a[63, 180], 1)

    def test_coverage_does_not_outlive_object(self):
        m = Stabilizer(0.8)
        gray = np.zeros((100, 160), "uint8")
        full = np.ones_like(gray, "f")
        m(gray, full)
        self.assertFalse(m(gray, full * 0).any())

    def test_invalid_matte_is_not_fullscreen(self):
        with self.assertRaises(Refuse):
            next(field("absent.png", {"count": 1, "width": 10, "height": 10}))

    def test_mesh(self):
        src = np.ones((12, 12, 4), "f")
        v = np.float32([[[3, 4], [14, 4]], [[3, 15], [14, 15]]])
        z = mesh_map(src, 24, 24, v)
        self.assertTrue(z[7, 7, 3] > 0.99 and z[1, 1, 3] == 0)
        with self.assertRaises(Refuse):
            mesh_map(src, 24, 24, v[:, ::-1])
        np.testing.assert_allclose(interpolate({0: v, 10: v + 6}, 5), v + 3)


class Routing(ut.TestCase):
    def setUp(self):
        self.m = dict(count=120, fps=24, width=1280, height=720, duration=5)
        self.b = dict(
            target="traveler in olive jacket",
            change="linen coat",
            preserve="expression and camera",
            operation="wardrobe",
        )

    def test_no_implicit_generation(self):
        res = plan(self.b, self.m)
        self.assertFalse(res["auto_submit"])
        self.assertEqual(res["model"], SEED)
        self.assertTrue(res["source_clip"])

    def test_muse_never_replaces_source_editor(self):
        with self.assertRaises(Refuse):
            plan(dict(self.b, model=MUSE), self.m)
        for bad in [
            dict(video_inputs=1),
            dict(last_frame=True),
            dict(first_frame=True),
            dict(image_count=21),
            dict(seconds=31),
            dict(strict=True),
            dict(accept_new_motion=False),
            dict(preserve_performance=True),
        ]:
            b = dict(
                self.b,
                model=MUSE,
                operation="rebuild",
                image_count=2,
                accept_new_motion=True,
                aspect="16:9",
            )
            b.update(bad)
            with self.assertRaises(Refuse):
                plan(b, self.m)

    def test_muse_choice(self):
        for opts in [dict(first_frame=True), dict(image_count=6, aspect="21:9")]:
            res = plan(
                dict(self.b, model=MUSE, operation="rebuild", accept_new_motion=True, **opts), self.m
            )
            self.assertTrue(res["native_sound"])
            self.assertFalse(res["source_clip"] or res["performance_lock"] or res["splice"])
            self.assertEqual(res["resolution"], "720p")

    def test_reject_clocks(self):
        for b, m in [
            (dict(model=LTX, anchor_times=[0, 1]), dict(count=242)),
            (dict(model=LTX, image_count=1), dict(fps=60)),
            (dict(model=FLASH), dict(duration=2)),
            (dict(model=HW), dict(fps=23.976)),
            (dict(model=WAN), dict(duration=15.01, seconds=15)),
            (dict(model=COMPOSITE), {}),
            (dict(model=OMNI), {}),
        ]:
            self.assertEqual(plan(dict(self.b, **b), dict(self.m, **m))["status"], "HOLD")

    def test_timed_lock(self):
        self.assertEqual(
            plan(dict(self.b, model=LTX, anchor_times=[0.5], image_count=1), self.m)["status"], "HOLD"
        )
        with self.assertRaises(Refuse):
            plan(dict(self.b, model=LTX, anchor_times=[0, 0]), self.m)

    def test_cast_tag_clash(self):
        with self.assertRaises(Refuse):
            plan(dict(self.b, cast={"a": {"tag": "Blue"}, "b": {"tag": "blue"}}), self.m)

    def test_local_and_restylings(self):
        self.assertEqual(plan(dict(self.b, operation="glass"), self.m)["scope"], "deterministic")
        self.assertEqual(plan(dict(self.b, operation="restyle"), self.m)["finish"], "global-restyle")
        with self.assertRaises(Refuse):
            plan(dict(self.b, model="kling_4.0"), self.m)


class StillChecks(ut.TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        self.rgb = np.random.default_rng(12).integers(38, 174, (180, 320, 3), "uint8")
        self.base = self.image("base", self.rgb)
        self.out = self.d / "result.png"
        self.candidate = self.rgb.copy()
        self.candidate[50:111, 40:102] = [210, 40, 80]
        self.edit = self.image("raw", self.candidate)

    def image(self, k, img):
        p = self.d / (k + ".png")
        Image.fromarray(img).save(p)
        return p

    def test_registered_shift(self):
        M = np.float32([[1, 0, 3], [0, 1, -2], [0, 0, 1]])
        g = apply_fit(self.candidate, M)
        reg, info = fit(self.rgb, g)
        self.assertTrue(info["ok"])
        self.assertLess(np.abs(reg[0, 2] + 3), 0.5)
        self.assertLess(np.abs(reg[1, 2] - 2), 0.5)

    def test_lock_and_hand(self):
        occ = np.zeros((*self.rgb.shape[:2], 4), "uint8")
        occ[:, :, :3] = self.rgb
        occ[67:90, 50:80, 3] = 255
        p = self.image("hand", occ)
        mask = np.zeros(occ.shape[:2], "uint8")
        mask[30:133, 20:118] = 255
        rep = command(
            "lock-kf",
            "--base",
            self.base,
            "--edited",
            self.edit,
            "--output",
            self.out,
            "--edit-mask",
            self.image("allowed", mask),
            "--occluder-matte",
            p,
            "--report",
            self.d / "kf.json",
            "--mask-out",
            self.d / "matte.png",
        )
        self.assertEqual(rep["status"], "REVIEW")
        self.assertEqual(rep["outside_max_diff"], 0)
        self.assertEqual(rep["occluder_solid_max_diff"], 0)
        result = np.array(Image.open(self.out))
        self.assertTrue(np.array_equal(result[mask == 0], self.rgb[mask == 0]))
        self.assertGreater(int(result[65, 91, 0]), 190)

    def test_lost_shield_is_error(self):
        with self.assertRaises(Refuse):
            command(
                "lock-kf",
                "--base",
                self.base,
                "--edited",
                self.edit,
                "--output",
                self.out,
                "--occluder-matte",
                self.base,
            )

    def test_identical_rejected(self):
        self.assertEqual(
            command("lock-kf", "--base", self.base, "--edited", self.base, "--output", self.out)[
                "status"
            ],
            "HOLD",
        )

    def test_staged_and_overlap(self):
        E = self.rgb.copy()
        E[:, 216:246] = 89
        ep = self.image("other", E)
        command("fuse-keyframes", "--base", self.base, "--edits", self.edit, ep, "--output", self.out)
        self.assertTrue(np.array_equal(np.array(Image.open(self.out))[:, 216:246], E[:, 216:246]))
        with self.assertRaises(Refuse):
            command(
                "fuse-keyframes",
                "--base",
                self.base,
                "--edits",
                self.edit,
                self.edit,
                "--output",
                self.out,
            )

    def test_sketch_and_isolate(self):
        before = sha(self.base)
        spec = [
            {"type": "dashed_circle", "box": [0.1, 0.1, 0.3, 0.4]},
            {"type": "arrow", "from": [0.3, 0.2], "to": [0.8, 0.2]},
        ]
        q = command(
            "sketch",
            self.base,
            "--sketch-spec",
            json.dumps(spec),
            "--sketch-out",
            self.d / "guide.png",
            "--coords-out",
            self.d / "grid.png",
        )
        self.assertEqual(len(q["anchor_zones"]), 6)
        self.assertEqual(sha(self.base), before)
        p = np.full((100, 100, 3), 240, "uint8")
        p[25:76, 25:76] = 62
        command("isolate", self.image("ref", p), self.out, "--match-aspect", "16x9")
        v = np.array(Image.open(self.out))
        self.assertEqual(v[1, 1, 3], 0)
        self.assertGreater(v[50, 89, 3], 254)

    def test_quad_respects_lock(self):
        cfg = {
            "inner_quad": [[0.12, 0.22], [0.4, 0.22], [0.4, 0.68], [0.12, 0.68]],
            "outer_quad": [[0.1, 0.2], [0.42, 0.2], [0.42, 0.70], [0.1, 0.70]],
            "protect_boxes": [[0.15, 0.3, 0.21, 0.56]],
        }
        p = self.d / "cfg.json"
        save(p, cfg)
        command(
            "lock-kf",
            "--mode",
            "quad",
            "--config",
            p,
            "--base",
            self.base,
            "--edited",
            self.edit,
            "--output",
            self.out,
        )
        r = np.array(Image.open(self.out))
        self.assertTrue(np.array_equal(r[65:90, 50:66], self.rgb[65:90, 50:66]))
