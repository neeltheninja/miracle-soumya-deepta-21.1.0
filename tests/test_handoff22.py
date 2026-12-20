"""End-to-end FFmpeg, gated plans and evidence. No outside calls or live consent."""

import unittest as ut
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np

from miraclekit.cli import parser
from miraclekit.clock import align_indices
from miraclekit.common import Refuse, load, load_rgb, png, save, sha
from miraclekit.handoff import enforce
from miraclekit.media import Color, export, frames, inspect_media
from miraclekit.precision import read_guide


def args(*argv):
    return parser().parse_args([str(x) for x in argv])


def run(*argv):
    a = args(*argv)
    return a.func(a)


class Production(ut.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.d = d = Path(cls.temp.name)
        cls.src = d / "source.mp4"
        cls.candidate = d / "candidate.mp4"
        cls.h = 126
        cls.w = 224
        cls.n = 12
        n, h, w = cls.n, cls.h, cls.w
        meta = dict(width=w, height=h, count=n, rate="24", fps=24, duration=n / 24, has_audio=False)
        rng = np.random.default_rng(113)
        bg = cv.GaussianBlur(rng.uniform(0.2, 0.6, (h, w, 3)).astype("f"), (3, 3), 0.6)
        scope = np.zeros((h, w), "uint8")
        scope[16:112, 30:190] = 255
        png(d / "scope.png", scope)
        guard = np.zeros((n, h, w), bool)
        need = guard.copy()
        slots = guard.copy()
        for i in range(n):
            x = 48 + 4 * i
            guard[i, 39:66, 112 - i : 116 - i] = 1
            slots[i, 32:88, x : x + 62] = 1
            need[i, 47:72, x + 8 : x + 36] = 1
        for name, data in [("need", need), ("guard", guard), ("slots", slots)]:
            np.save(d / (name + ".npy"), data)
        for p, color in [(cls.src, [0.81, 0.24, 0.14]), (cls.candidate, [0.04, 0.46, 0.68])]:
            c = Color()
            with export(p, meta, c, lossless=True) as (write, _):
                for i in range(n):
                    v = bg.copy()
                    v[slots[i]] = color
                    v[guard[i]] = [0.7, 0.48, 0.36]
                    write(c.planes(v))
        cls.m = inspect_media(cls.src, hash_file=True)
        cls.core = [
            "--scope-mask",
            d / "scope.png",
            "--protect-mask",
            d / "guard.npy",
            "--need-mask",
            d / "need.npy",
        ]
        cls.rec = d / "recipe.json"
        save(
            cls.rec,
            dict(
                version=1,
                layers=[
                    dict(
                        name="textile",
                        mask="slots.npy",
                        ops=[
                            dict(op="tint", color="#268467"),
                            dict(op="exposure", ev={"0": 0.05, "11": 0.18}),
                        ],
                    )
                ],
            ),
        )
        cls.brief = dict(
            target="sweater",
            change="green",
            preserve="hand and framing",
            risks=["hand"],
            operation="layers",
            generation="code_only",
            preservation="pixel_locked",
            reviewed_scope=True,
        )
        cls.roi = run(
            "auto-roi",
            "--source",
            cls.src,
            "--full-frame",
            "--n-anchors",
            "3",
            "--from-mask",
            d / "slots.npy",
            "--out-dir",
            d / "prep",
        )[1]

    def path(self, name):
        return self.d / (self._testMethodName + name)

    def ticket(self, brief, flags, extra=()):
        b = self.path("b.json")
        save(b, brief)
        argv = ["plan", "--source", self.src, "--brief", b, *flags, *extra]
        p = run(*argv, "--phase", "offer")
        self.assertEqual(p["status"], "AWAIT_APPROVAL")
        self.assertFalse(p["can_dispatch"])
        permit = self.path("g.json")
        save(permit, dict(gate1="approved", gate2="approved", decision_sha256=p["decision_sha256"]))
        dest = self.path("ticket.json")
        t = run(*argv, "--phase", "dispatch", "--consent", permit, "--out-json", dest)
        self.assertTrue(t["can_dispatch"])
        return dest

    def test_1_offline_layers_approved_render_and_output_audit(self):
        flags = [*self.core, "--recipe", self.rec]
        t = self.ticket(self.brief, flags)
        r = run(
            "local-fx",
            "--source",
            self.src,
            "--mode",
            "layers",
            *flags,
            "--strict",
            "--archival",
            "--ticket",
            t,
            "--out-dir",
            self.path("out"),
        )
        rep = load(r["audit"])
        self.assertEqual(rep["protected_worst"], 0)
        self.assertEqual(rep["exact_decoder_rgb_max_255"], 0)
        self.assertEqual(rep["changed_frames"], self.n)
        self.assertEqual(rep["render"]["generation_calls"], 0)
        self.assertEqual(rep["render"]["approved_contract"], load(t)["decision_sha256"])
        self.assertEqual(rep["render"]["adjustments"]["layers"][0]["effective"], self.n)
        self.assertNotIn("LOCK_LEAK", rep["issues"])
        for i, (x, y) in enumerate(
            zip(frames(self.src, self.m), frames(r["delivery_lossless"], self.m), strict=True)
        ):
            fixed = (cv.imread(str(self.d / "scope.png"), 0) == 0) | np.load(self.d / "guard.npy")[i]
            c = Color.of(self.m)
            np.testing.assert_array_equal(
                c.rgb(x)[fixed], c.rgb(y)[fixed]
            )  # A hue can rotate without large luma motion. Check the actual material and affected chroma on each frame.
            sample = np.load(self.d / "need.npy")[i] & ~fixed
            before = np.median(c.rgb(x)[sample], axis=0)
            after = np.median(c.rgb(y)[sample], axis=0)
            self.assertGreater(before[0] - before[1], 0.4)
            self.assertGreater(after[1] - after[0], 0.25)
            self.assertGreater(int(cv.absdiff(x[2], y[2]).max()), 75)
            self.assertGreater(int(cv.absdiff(x[0], y[0]).max()), 0)

    def test_normal_layer_ticket(self):
        b = dict(self.brief, preservation="normal")
        f = ["--recipe", self.rec]
        t = self.ticket(b, f)
        a = args(
            "local-fx",
            "--source",
            self.src,
            "--mode",
            "layers",
            *f,
            "--ticket",
            t,
            "--archival",
            "--out-dir",
            self.path("r"),
        )
        self.assertEqual(enforce(a, self.m)["preservation"], "normal")
        a.strict = True
        with self.assertRaises(Refuse):
            enforce(a, self.m)

    def test_basic_tint_ticket(self):
        f = ["--mask", self.d / "slots.npy", *self.core]
        b = dict(self.brief, operation="tint", local_args={"hex_color": "#216556"})
        t = self.ticket(b, f)
        a = args(
            "local-fx",
            "--source",
            self.src,
            "--mode",
            "tint",
            *f,
            "--strict",
            "--archival",
            "--ticket",
            t,
            "--hex-color",
            "#216556",
            "--out-dir",
            self.path("r"),
        )
        self.assertEqual(enforce(a, self.m)["preservation"], "pixel_locked")
        a.hex_color = "#DECAFE"
        with self.assertRaises(Refuse):
            enforce(a, self.m)

    def test_stale_controls_or_consent(self):
        f = [*self.core, "--recipe", self.rec]
        t = self.ticket(self.brief, f)
        a = args(
            "local-fx",
            "--source",
            self.src,
            "--mode",
            "layers",
            *f,
            "--strict",
            "--archival",
            "--ticket",
            t,
            "--out-dir",
            self.path("r"),
        )
        a.need_mask = str(self.d / "slots.npy")
        with self.assertRaises(Refuse):
            enforce(a, self.m)
        with self.assertRaises(Refuse):
            run(
                "plan",
                "--source",
                self.src,
                "--brief",
                self.path("b.json"),
                *f,
                "--phase",
                "dispatch",
                "--consent",
                t,
            )

    def test_reject_forgiving_auto_route(self):
        p = self.path(".json")
        save(p, dict(target="x", change="y", preserve="z", operation="tint"))
        res = run("plan", "--source", self.src, "--brief", p)
        self.assertFalse(res["can_dispatch"])
        self.assertCountEqual(res["missing_answers"], ["preservation", "generation"])
        with self.assertRaises(Refuse):
            run("plan", "--source", self.src, "--brief", p, "--phase", "dispatch")

    def test_critical_shield_missing(self):
        p = self.path(".json")
        save(p, self.brief)
        with self.assertRaises(Refuse):
            run(
                "plan",
                "--source",
                self.src,
                "--brief",
                p,
                "--phase",
                "offer",
                "--recipe",
                self.rec,
                "--scope-mask",
                self.d / "scope.png",
                "--need-mask",
                self.d / "need.npy",
            )

    def test_strict_guide_order_and_v2v(self):
        rm = self.roi
        d = self.d
        g = self.path("guides")
        g.mkdir()
        records = {}
        lead = g / "peak.json"
        inp = np.load(d / "slots.npy")
        fg = np.load(d / "guard.npy")
        for name in ["peak", "entry", "exit"]:
            f = rm["heroes"][name]
            k = f["roi_frame"]
            base = f["png"]
            image = load_rgb(base)
            image[inp[k] & ~fg[k]] = [12, 133, 153]
            png(g / f"{name}-raw.png", image)
            png(g / f"{name}-need.png", np.load(d / "need.npy")[k].astype("uint8") * 255)
            png(g / f"{name}-guard.png", fg[k].astype("uint8") * 255)
            report = g / f"{name}.json"
            records[k] = report
            rec = run(
                "lock-kf",
                "--precision",
                "--frame",
                k,
                "--roi-meta",
                rm["roi_meta"],
                "--original",
                base,
                "--base",
                base,
                "--edit-mask",
                d / "scope.png",
                "--need-mask",
                g / f"{name}-need.png",
                "--protect-mask",
                g / f"{name}-guard.png",
                "--edited",
                g / f"{name}-raw.png",
                "--report",
                report,
                "--output",
                g / f"{name}.png",
                "--mask-out",
                g / f"{name}-cum.png",
                "--heatmap",
                g / f"{name}-diff.png",
                "--zoom",
                g / f"{name}-zoom.jpg",
                *(["--lead", lead] if name != "peak" else []),
            )
            self.assertEqual(rec["status"], "REVIEW", rec)
            read_guide(report)
        ordered = [records[k] for k in sorted(records)]
        b = dict(
            self.brief,
            generation="generate",
            operation="wardrobe",
            model="ltx_2_5_shot_edit",
            named_model="ltx_2_5_shot_edit",
            image_count=3,
            generate_audio=False,
        )
        save(g / "brief.json", b)
        control = [*self.core, "--focus-mask", d / "slots.npy"]
        argv = [
            "plan",
            "--brief",
            g / "brief.json",
            "--source",
            rm["roi_video"],
            "--master",
            rm["shot_video"],
            "--roi-meta",
            rm["roi_meta"],
            "--lead",
            lead,
            *control,
        ]
        offer = run(*argv, "--phase", "offer", "--guides", *ordered)
        self.assertEqual(offer["status"], "AWAIT_APPROVAL", offer)
        with self.assertRaises(Refuse):
            run(*argv, "--phase", "offer", "--guides", *reversed(ordered))
        save(
            g / "confirm.json",
            dict(gate1="approved", gate2="approved", decision_sha256=offer["decision_sha256"]),
        )
        ticket = run(
            *argv,
            "--phase",
            "dispatch",
            "--guides",
            *ordered,
            "--consent",
            g / "confirm.json",
            "--out-json",
            g / "ticket.json",
        )
        self.assertTrue(ticket["can_dispatch"])
        self.assertEqual(ticket["lead_sha256"], sha(g / "peak.png"))
        got = run(
            "smart-seam",
            "--source",
            rm["shot_video"],
            "--candidate",
            self.candidate,
            "--roi-meta",
            rm["roi_meta"],
            "--ticket",
            g / "ticket.json",
            "--archival",
            "--strict",
            *control,
            "--out-dir",
            g / "render",
        )
        audit = load(got["audit"])
        self.assertEqual(audit["protected_worst"], 0)
        self.assertEqual(audit["changed_frames"], 12)
        self.assertEqual(audit["exact_decoder_rgb_max_255"], 0)
        self.assertNotIn("UNVERIFIED_REGISTRATION", audit["render"]["warnings"])
        self.assertNotIn("LOCK_LEAK", audit["issues"])
        save(g / "brief.json", dict(b, model="seedance_2_5", seconds=4, aspect="16:9"))
        with self.assertRaises(Refuse):
            run(*argv, "--phase", "offer", "--guides", *reversed(ordered))
        stale = load(ordered[1])
        stale["original_sha256"] = "0" * 64
        save(ordered[1], stale)
        with self.assertRaises(Refuse):
            run(*argv, "--phase", "offer", "--guides", *ordered)

    def test_profile_binding_changes(self):
        g = self.path("grade.json")
        save(g, load(self.rec))
        flags = [*self.core, "--recipe", g]
        t = self.ticket(self.brief, flags)
        a = args(
            "local-fx",
            "--mode",
            "layers",
            "--source",
            self.src,
            *flags,
            "--ticket",
            t,
            "--strict",
            "--archival",
            "--out-dir",
            self.path("out"),
        )
        j = load(g)
        j["layers"][0]["name"] = "different"
        save(g, j)
        with self.assertRaises(Refuse):
            enforce(a, self.m)

    def test_native_reseed_and_hidden_gap(self):
        s = self.path("seed.json")
        save(s, {"0": "scope.png", "11": "scope.png"})
        dest = self.path("track.npy")
        run(
            "track",
            "--native",
            "--side",
            128,
            "--source",
            self.src,
            "--seeds",
            s,
            "--output",
            dest,
            "--hidden",
            "4-6",
            "--protect-mask",
            self.d / "guard.npy",
        )
        out = np.load(dest)
        self.assertEqual(out.shape, (self.n, self.h, self.w))
        self.assertFalse(out[4:7].any())
        self.assertFalse(out[np.load(self.d / "guard.npy")].any())

    def test_precise_projection(self):
        p = self.path("seeds")
        r = run(
            "regions",
            "--source",
            self.roi["shot_video"],
            "--project-mask",
            self.d / "slots.npy",
            "--roi-meta",
            self.roi["roi_meta"],
            "--output",
            p,
        )
        for j, rec in r["frames"].items():
            np.testing.assert_array_equal(
                cv.imread(rec["png"], 0) > 0, np.load(self.d / "slots.npy")[int(j)]
            )

    def test_unsupported_guide_pre_reveal(self):
        masks = np.load(self.d / "slots.npy")
        masks[:2] = 0
        p = self.path("g.npy")
        np.save(p, masks)
        with self.assertRaises(Refuse):
            run(
                "auto-roi",
                "--source",
                self.src,
                "--from-mask",
                p,
                "--full-frame",
                "--anchor-frames",
                "0,7",
                "--out-dir",
                self.path("r"),
            )

    def test_wrong_native_scope_rejected(self):
        p = self.path("s.png")
        png(p, np.ones((self.h // 2, self.w // 2), dtype="uint8") * 255)
        with self.assertRaises(Refuse):
            run(
                "audit",
                "--exact",
                "--source",
                self.src,
                "--candidate",
                self.candidate,
                "--scope-mask",
                p,
                "--out-dir",
                self.path("r"),
            )

    def test_equal_length_retiming_opt_in(self):
        x = np.eye(17, dtype="f")
        y = x[[0, 1, 2, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15, 16]]
        z = align_indices(x, y, search_equal=True)
        self.assertEqual(z[0], 0)
        self.assertEqual(z[-1], 16)
        self.assertEqual(z[4], 5)
        self.assertEqual(z, sorted(z))
        self.assertEqual(list(range(17)), align_indices(x, y))
