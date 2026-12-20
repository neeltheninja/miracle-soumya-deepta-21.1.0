"""Regression tests distilled from production failure patterns. No network or proprietary media."""

import unittest as ut
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np

from miraclekit.cli import parser
from miraclekit.common import Refuse, load_rgb, png, save
from miraclekit.corridor import boundary_report, corridor
from miraclekit.edgefit import snap_edge
from miraclekit.grade import Stack, at, knots, rotate
from miraclekit.handoff import advise, decisions
from miraclekit.integrity import check_scope, chroma_support, island_check
from miraclekit.precision import read_guide
from miraclekit.registration import footprint, register, structural
from miraclekit.routing import plan
from miraclekit.transfer import Color, oklab


def run(*argv):
    a = parser().parse_args([str(x) for x in argv])
    return a.func(a)


class Integrity(ut.TestCase):
    def test_shared_chroma_reconstruction(self):
        for siting in ("center", "left", "topleft"):
            for depth in (8, 10):
                with self.subTest(siting=siting, depth=depth):
                    c = Color(depth, chroma=siting)
                    p = np.full((36, 48, 3), 0.5, "f")
                    q = c.planes(p)
                    b = c.rgb(q)
                    target = np.full_like(b, [0.04, 0.33, 0.8])
                    gate = np.zeros(b.shape[:2], bool)
                    gate[5:29, 8:31] = True
                    gate[14:21, 20] = False
                    dest = c.planes(target, q, b, gate)
                    np.testing.assert_array_equal(c.rgb(dest)[~gate], b[~gate])
                    self.assertGreater(float(np.max(abs(c.rgb(dest) - b))), 0.2)

    def test_old_uv_cell_is_not_rgb_boundary(self):
        c = Color()
        q = c.planes(np.full((10, 16, 3), 0.5, "f"))
        b = c.rgb(q)
        a = np.zeros((10, 16), bool)
        a[2:6, 4:8] = True
        q[1][1, 2] += 20
        self.assertTrue((c.rgb(q)[~a] != b[~a]).any())
        self.assertFalse(chroma_support(a, "left")[1, 2])

    def test_single_unapproved_residual_cannot_contaminate_a_cell(self):
        c = Color()
        q = c.planes(np.full((10, 12, 3), 0.5, "f"))
        b = c.rgb(q)
        g = b.copy()
        g[:, 1, 0] = 1
        keep = np.ones((10, 12), bool)
        keep[:, 1] = False
        for p, f in zip(c.planes(g, q, b, keep), q, strict=True):
            np.testing.assert_array_equal(p, f)

    def test_witness_clustering_not_largest_only(self):
        a = np.zeros((30, 60), bool)
        a[:20, :20] = 1
        a[24, 56:59] = 1
        d = np.zeros_like(a, dtype="f")
        d[:20] = 33
        self.assertEqual(island_check(a, d, 3)["missed"], 1)

    def test_no_fuzzy_permissions(self):
        for g in (np.ones((12, 16), "f"), np.array([[0, 0.002], [1, 0]])):
            with self.assertRaises(Refuse):
                check_scope(g)

    def test_temporal_policy_does_not_mutate_brief(self):
        b = dict(operation="recolor", preservation="pixel_locked", generation="code_only")
        c = decisions(b, True)
        self.assertEqual(c["operation"], "layers")
        self.assertEqual(b["operation"], "recolor")
        self.assertTrue(c["strict"])

    def test_refuses_silent_route(self):
        for b in [
            dict(operation="tint"),
            dict(operation="swap", generation="no_video", preservation="normal"),
            dict(
                operation="layers",
                generation="code_only",
                preservation="pixel_locked",
                model="seedance_2_5",
            ),
            dict(
                operation="layers",
                generation="code_only",
                preservation="pixel_locked",
                extraction="alpha",
            ),
            dict(operation="layers", generation="no_video", preservation="pixel_locked", strict=False),
            dict(operation="reframe", generation="generate", preservation="pixel_locked"),
        ]:
            with self.assertRaises(Refuse):
                decisions(b, True)

    def test_risk_based_recommendations(self):
        m = dict(width=1920, height=1080, count=120, fps=24, duration=5)
        self.assertEqual(advise(dict(operation="recolor"), m)["recommended_generation"], "code_only")
        self.assertEqual(advise(dict(operation="remake"), m)["recommended_preservation"], "normal")
        self.assertTrue(
            advise(dict(operation="remove", risks=["mirror", "hand"]), m)["editor_constraints"][
                "needs_receiver"
            ]
        )

    def test_26_real_caps(self):
        m = dict(width=1280, height=720, count=120, fps=24, duration=5)
        b = dict(
            target="object", operation="swap", change="linen", preserve="scene", model="seedance_2_6"
        )
        self.assertEqual(plan(b, m)["model"], "seedance_2_6")
        self.assertEqual(plan(dict(b, resolution="480p"), m)["status"], "HOLD")
        self.assertEqual(plan(dict(b, image_count=31), m)["status"], "HOLD")

    def test_mask_generalization(self):
        b = np.zeros((160, 240, 3), "f")
        c = b.copy()
        c[60:78, 30:68, 0] = 1
        c[40, 90:109, 0] = 1
        c[6:10, 130:148, 1] = 0.04
        c[59:75, 160:207, 2] = 1
        auth = np.zeros(b.shape[:2], "f")
        auth[2:-2, 2:-2] = 1
        seed = np.zeros_like(auth)
        seed[71, 49] = 1
        seed[40, 98] = 1
        fx = np.zeros_like(auth)
        fx[6:10, 130:148] = 1
        hand = np.zeros_like(auth)
        hand[60:68, 42:46] = 1
        weight, stats = corridor(b, c, auth, seed, fx, hand, reach=28)
        self.assertEqual(weight[65, 45], 0)
        self.assertEqual(weight[40, 100], 1)
        self.assertEqual(weight[8, 145], 1)
        self.assertEqual(weight[65, 180], 0)
        self.assertGreater(stats["rejected"], 600)

    def test_hard_clip_with_no_feather(self):
        a = np.zeros((64, 64, 3), "f")
        v = a.copy()
        v[:, 32:] = 0.85
        scope = np.zeros((64, 64), "f")
        scope[:, 32:] = 1
        self.assertTrue(boundary_report(a, v, scope, scope, None)["bad"])

    def test_registration_subpixel_on_texture(self):
        b = cv.GaussianBlur(
            np.random.default_rng(93).integers(0, 252, (288, 432, 3), dtype=np.uint8), (5, 5), 0.9
        )
        gate = np.ones(b.shape[:2], bool)
        gate[50:214, 114:308] = False
        v = b.copy()
        v[~gate] = [72, 141, 18]
        v = cv.warpAffine(
            v,
            np.float32([[1, 0, 2.375], [0, 1, -1.125]]),
            (432, 288),
            borderMode=cv.BORDER_REPLICATE,
            flags=cv.INTER_CUBIC,
        )
        for still in (True, False):
            H, report = register(b, v, gate, still=still)
            self.assertTrue(report["ok"], report)
            xy = H @ np.array([202.375, 118.875, 1])
            np.testing.assert_allclose(xy[:2] / xy[2], [200, 120], atol=0.27)
            self.assertFalse(footprint(H, 288, 432).all())

    def test_registration_blocks_unauthorized_pan(self):
        b = np.random.default_rng(64).integers(0, 253, (120, 190, 3), dtype=np.uint8)
        t = np.ones(b.shape[:2], bool)
        self.assertFalse(register(b, np.roll(b, 28, axis=0), t)[1]["ok"])
        self.assertFalse(register(b, b, ~t)[1]["ok"])

    def test_snap_contour_does_not_move_permission(self):
        b = np.zeros((100, 160, 3), "f")
        b[:, 60:105] = [0.8, 0.2, 0.07]
        prior = np.zeros((100, 160), "f")
        prior[:, 57:102] = 1
        a = np.zeros_like(prior)
        a[:, 40:125] = 1
        out, r = snap_edge(b, prior, 6, a)
        self.assertLess(float(np.abs(out - (b[..., 0] > 0.5)).mean()), 0.008)
        self.assertLessEqual(r["max_abs_shift"], 6)
        self.assertFalse(out[a == 0].any())

    def test_hue_retains_lightness(self):
        p = np.random.default_rng(3).random((71, 64, 3), dtype="f")
        new = rotate(p, 165.0, 1.2)
        np.testing.assert_allclose(oklab(p)[..., 0], oklab(new)[..., 0], atol=0.0001)

    def test_key_interpolation_not_frame_order(self):
        seq = knots("ev", {"8": 2, "2": -1}, 12)
        self.assertEqual([at(seq, i) for i in (1, 6, 11)], [-1, 1, 2])
        for v in ({"01": 1}, {"5": float("nan")}, {"12": 1}, {"0": False}):
            with self.assertRaises(Refuse):
                knots("ev", v, 12)


class Recipes(ut.TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        self.m = dict(
            height=128,
            width=192,
            count=1,
            fps=24,
            rate="24",
            duration=1 / 24,
            depth=8,
            video={"color_space": "bt709"},
            sha256="test",
        )
        self.x = np.full((128, 192, 3), 0.12, "f")
        self.L = np.full((128, 192), 110, np.uint8)
        self.mask = np.zeros_like(self.L, dtype="f")
        self.mask[25:90, 24:168] = 1
        self.s = self.mask.copy()
        self.s[15:109, 15:178] = 1
        np.save(self.d / "mask.npy", self.mask)
        np.save(self.d / "scope.npy", self.s)

    def stack(self, *groups, strict=False):
        p = self.d / "stack.json"
        save(p, dict(layers=list(groups), version=1))
        return Stack(p, self.m, strict)

    def group(self, *ops, **more):
        return dict(name="light", mask="mask.npy", ops=list(ops)) | more

    def test_soft_alpha_single_group(self):
        gs = self.group(dict(op="exposure", ev=1), dict(op="exposure", ev=1), opacity=0.25)
        out, _ = self.stack(gs).run(0, self.x, self.L)
        np.testing.assert_allclose(out[48, 50], 0.21, atol=0.00001)
        np.testing.assert_array_equal(out[self.mask == 0], self.x[self.mask == 0])

    def test_change_behind_plate(self):
        plate = self.x * 2
        np.save(self.d / "old.npy", plate)
        group = self.group(dict(op="shadow", ev=1), plate="old.npy", opacity=0.5)
        y, _ = self.stack(group).run(0, self.x, self.L)
        np.testing.assert_allclose(y[46, 48], 0.06, atol=0.0001)

    def test_shadow_and_glint(self):
        group = self.group(dict(op="shadow", ev=1), preserve_glints=True)
        self.x[45, 54] = 1
        y, _ = self.stack(group).run(0, self.x, self.L)
        np.testing.assert_array_equal(y[45, 54], 1)
        self.assertLess(y[46, 53, 0], 0.08)

    def test_directional_normals(self):
        n = np.full(self.x.shape, 0.5, "f")
        n[:64, :, 2] = 1
        n[64:, :, 2] = 0
        np.save(self.d / "n.npy", n)
        group = self.group(dict(op="light", direction=[0, 0, 1], ev=1), normals="n.npy")
        y, _ = self.stack(group).run(0, self.x, self.L)
        np.testing.assert_allclose(y[44, 50], 0.24)
        np.testing.assert_allclose(y[78, 50], 0.12)

    def test_mask_and_shape_checks(self):
        sample = self.group(dict(op="exposure", ev=0.5))
        for invalid in (
            dict(flare=True),
            dict(whole=True),
            dict(mask=""),
            dict(ops=[dict(op="exposure", eV=0.3)]),
            dict(span=[0, 2]),
            dict(mask="missing.npy"),
        ):
            with self.assertRaises(Refuse):
                self.stack(sample | invalid)
        with self.assertRaises(Refuse):
            self.stack(sample, sample)
        with self.assertRaises(Refuse):
            self.stack(sample, strict=True).run(0, self.x, self.L, np.zeros_like(self.mask))

    def test_layer_order(self):
        a = self.group(dict(op="exposure", ev=1))
        b = self.group(dict(op="contrast", amount=0.7), name="contrast")
        p, _ = self.stack(a, b).run(0, self.x, self.L)
        q, _ = self.stack(b, a).run(0, self.x, self.L)
        self.assertGreater(np.max(abs(p - q)), 0.04)

    def test_hdr_srgb_mismatch(self):
        self.m.update(
            is_hdr=True, depth=10, video={"color_transfer": "smpte2084", "color_primaries": "bt2020"}
        )
        with self.assertRaises(Refuse):
            self.stack(self.group(dict(op="hue", degrees=35)))
        self.assertTrue(self.stack(self.group(dict(op="exposure", ev=0.6))).cs.hdr)

    def anchor(self, raw, prefix, extra=()):
        d = self.d
        return run(
            "lock-kf",
            "--precision",
            "--original",
            d / "orig.png",
            "--base",
            d / "orig.png",
            "--edited",
            raw,
            "--edit-mask",
            d / "scope.npy",
            "--need-mask",
            d / "mask.npy",
            "--mask-out",
            d / (prefix + "mask.png"),
            "--report",
            d / (prefix + ".json"),
            "--zoom",
            d / (prefix + "z.jpg"),
            "--heatmap",
            d / (prefix + "heat.png"),
            "--output",
            d / (prefix + ".png"),
            *extra,
        )

    def test_registered_still_and_stale_heatmap(self):
        b = np.random.default_rng(2).integers(28, 186, size=self.x.shape, dtype=np.uint8)
        raw = b.copy()
        raw[self.mask == 1] = [232, 165, 202]
        d = self.d
        raw[110:115, 62:69] = 0
        png(d / "orig.png", b)
        png(d / "raw.png", raw)
        rep = self.anchor(d / "raw.png", "p1")
        self.assertEqual(rep["status"], "REVIEW", rep)
        self.assertEqual(rep["cumulative_outside_max_diff"], 0)
        self.assertEqual(rep["permission_max_diff"], 0)
        self.assertGreater(rep["changed_islands"]["count"], 0)
        read_guide(d / "p1.json")
        png(d / "p1heat.png", b)
        with self.assertRaises(Refuse):
            read_guide(d / "p1.json")

    def test_split_rejection(self):
        d = self.d
        b = np.full_like(self.x, 133, dtype="uint8")
        self.mask[95:98, 90:104] = 1
        np.save(d / "mask.npy", self.mask)
        raw = b.copy()
        raw[25:80, 24:168] = 90
        png(d / "orig.png", b)
        png(d / "raw.png", raw)
        rep = self.anchor(d / "raw.png", "p")
        self.assertIn("MISSING_TARGET_ISLAND", rep["issues"])
        self.assertEqual(rep["status"], "HOLD")

    def test_global_gradients(self):
        b = np.random.default_rng(3).integers(40, 240, size=self.x.shape, dtype=np.uint8)
        self.assertGreater(structural(b, b, np.ones_like(self.mask, bool), gradient=True), 0.99)

    def test_stacked_anchor(self):
        d = self.d
        b = np.full_like(self.x, 121, dtype="uint8")
        raw = b.copy()
        raw[40:86, 45:133] = [31, 92, 168]
        png(d / "orig.png", b)
        png(d / "raw.png", raw)
        self.assertEqual(self.anchor(d / "raw.png", "a")["status"], "REVIEW")
        edited = load_rgb(d / "a.png")
        edited[40:85, 46:120] = [61, 145, 145]
        png(d / "next.png", edited)
        rep = self.anchor(
            d / "next.png",
            "b",
            ["--base", d / "a.png", "--parent", d / "a.json", "--prev-mask", d / "amask.png"],
        )
        self.assertEqual(rep["pass_index"], 2)
        self.assertEqual(rep["cumulative_outside_max_diff"], 0)
        with self.assertRaises(Refuse):
            self.anchor(d / "next.png", "c", ["--base", d / "a.png"])

    def test_precision_from_code(self):
        d = self.d
        b = np.full_like(self.x, 121, dtype="uint8")
        png(d / "orig.png", b)
        self.stack(self.group(dict(op="exposure", ev=1.0)))
        rep = run(
            "lock-kf",
            "--precision",
            "--base",
            d / "orig.png",
            "--original",
            d / "orig.png",
            "--edit-mask",
            d / "scope.npy",
            "--need-mask",
            d / "mask.npy",
            "--recipe",
            d / "stack.json",
            "--mask-out",
            d / "mask.png",
            "--zoom",
            d / "z.jpg",
            "--heatmap",
            d / "heat.png",
            "--output",
            d / "o.png",
            "--report",
            d / "r.json",
        )
        self.assertEqual(rep["status"], "REVIEW", rep)
        self.assertEqual(rep["adjustments"]["layers"][0]["effective"], 1)
