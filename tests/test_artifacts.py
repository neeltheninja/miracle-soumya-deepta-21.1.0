"""Validate comparison and grouped review handoffs without any network activity."""

import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from miraclekit.cli import parser
from miraclekit.common import load, save, sha, Refuse


def invoke(*params):
    args = parser().parse_args(list(map(str, params)))
    return args.func(args)


class ArtifactRoundTrip(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = Path(d.name)
        self.clips = self.d / "clips.json"
        self.urls = self.d / "urls.json"
        self.out = self.d / "data.json"
        self.items = {
            "take01": {"kind": "image", "revision": "r2", "label": "Jacket still"},
            "take02": {"kind": "video", "revision": "r1", "label": "Camera move"},
        }
        self.links = {
            "take01": {"url": "https://media.invalid/p.png", "other": "private material"},
            "take02": "https://media.invalid/v.mp4",
        }
        self.rec = dict(
            id="take02",
            label="Camera move",
            revision="r1",
            width=640,
            height=400,
            sourceWidth=640,
            sourceHeight=400,
            frames=48,
            fps=24,
            duration=2,
            audio=False,
            points=[0, 47],
            segments=[],
            proxy_sha256="1" * 64,
            delivery_sha256="2" * 64,
            private="private material",
        )

    def publish(self, kind, entries, links):
        save(self.clips, entries)
        save(self.urls, links)
        return invoke(kind, "--clips", self.clips, "--urls", self.urls, "--output", self.out)

    def sheet(self):
        return self.publish("sheet", self.items, self.links)

    def compare(self):
        save(self.d / "clip.json", self.rec)
        return self.publish("catalog", {"take02": "clip.json"}, {"take02": self.links["take02"]})

    def inspect(self, report, answers, version=7, ident="test-project"):
        a = self.d / "notes.json"
        save(a, dict(artifact_id=ident, version=version, answers=answers))
        return invoke(
            "retakes",
            "--catalog",
            self.out,
            "--answers",
            a,
            "--artifact-id",
            "test-project",
            "--version",
            "7",
            "--catalog-sha256",
            report["catalog_sha256"],
            "--output",
            self.d / "redo.json",
        )

    def test_sheet(self):
        info = self.sheet()
        rows = load(self.out)["rows"]
        self.assertEqual(info["page"], "review_sheet")
        self.assertEqual(len(rows), 2)
        self.assertIn("image", rows[0])
        self.assertIn("video", rows[1])
        self.assertNotIn("private material", self.out.read_text())
        job = self.inspect(
            info,
            [
                dict(redo=True, id=rows[1]["id"], note="Revisit the hand"),
                dict(redo=False, id=rows[0]["id"]),
            ],
        )
        self.assertFalse(job["auto_submit"])
        self.assertEqual(len(job["retakes"]), 1)
        self.assertEqual(next(iter(job["retakes"].values()))["shot"], "take02")

    def test_stale_publication(self):
        info = self.sheet()
        with self.assertRaises(Refuse):
            self.inspect(info, [], version=6)
        with self.assertRaises(Refuse):
            self.inspect(info, [], ident="different")
        with self.assertRaises(Refuse):
            self.inspect(info, [dict(redo=True, id="take01:r1")])

    def test_altered_catalog(self):
        info = self.compare()
        self.out.write_text(self.out.read_text() + " ")
        with self.assertRaises(Refuse):
            self.inspect(info, [])

    def test_single_clock_template_has_no_job_data(self):
        info = self.compare()
        html = Path(info["page"]).read_text()
        self.assertLessEqual(len(html.encode()), 1048576)
        for s in [
            "localStorage",
            "media.invalid",
            "<iframe",
            "<script src",
            "data:video",
            "fetch(",
            "XMLHttpRequest",
            "@import",
        ]:
            self.assertNotIn(s, html)
        for s in ["window.frameo", "host.ready", "host.setAnswers", "data-frameo-control", "readOnly"]:
            self.assertIn(s, html)
        self.assertNotIn("private material", self.out.read_text())
        self.assertEqual(info["catalog_sha256"], sha(self.out))
        self.assertFalse(self.inspect(info, [])["retakes"])

    def test_nonhosted_or_missing_proxy(self):
        for invalid in (
            "file:///tmp/example.mp4",
            "data:video/mp4;base64,SGk=",
            "/invalid",
            "unresolved",
        ):
            self.links["take02"] = invalid
            with self.assertRaises(Refuse):
                self.sheet()
        self.links.pop("take02")
        with self.assertRaises(Refuse):
            self.sheet()

    def test_out_of_range_marker(self):
        self.rec["points"] = [48]
        with self.assertRaises(Refuse):
            self.compare()

    def test_ghost_frame_and_duplicate(self):
        info = self.compare()
        sample = dict(clip="take02", revision="r1", digest="2" * 64, frame=4, redo=True, note="inspect")
        with self.assertRaises(Refuse):
            self.inspect(info, [dict(sample, frame=48)])
        with self.assertRaises(Refuse):
            self.inspect(info, [sample, sample])
        with self.assertRaises(Refuse):
            self.inspect(info, [dict(sample, digest="0" * 64)])

    def test_wrong_proxy(self):
        self.links["take02"] = {"url": self.links["take02"], "sha256": "3" * 64}
        with self.assertRaises(Refuse):
            self.compare()
