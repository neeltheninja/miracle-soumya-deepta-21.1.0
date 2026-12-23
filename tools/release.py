#!/usr/bin/env python3
"""Maintainers only. Recompute a release seal after reviewing every changed file. Does not push."""

from __future__ import annotations

import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import CONTROL, ROOT, digest, formatted, payload, verify


def main():
    if sys.argv[1:] != ["--reviewed"]:
        sys.exit("Use --reviewed only on a clean, code-only tree after reviewing the changes.")
    for name in payload():
        f = ROOT / name
        if f.suffix not in (
            ".md",
            ".py",
            ".cjs",
            ".json",
            ".toml",
            ".html",
            ".lock",
            ".sh",
            ".css",
            ".yml",
        ) and name not in (".gitattributes", ".gitignore", "Makefile"):
            sys.exit("Review unexpected file: " + name)
        text = f.read_text("utf8").replace("<run>/work/", "<run>:work:")
        if name != "tools/release.py" and any(
            s in text
            for s in [
                "content." + "dashtoon.ai",
                "/wo" + "rk/",
                "asset_id:" + "0",
                "/tmp/" + "trials",
                "BEGIN PRIVATE KEY",
            ]
        ):
            sys.exit("Check private or nonportable content in " + name)
    (ROOT / CONTROL).write_bytes(formatted().encode())
    template = (ROOT / "skill/launcher.template.md").read_text("utf8")
    assert template.count("@@MANIFEST@@") == 1
    launcher = template.replace("@@MANIFEST@@", digest(ROOT / CONTROL))
    required = (
        "Gate 1",
        "Gate 2",
        "Gate 3",
        "Gate 4",
        "Normal",
        "code_only",
        "--precision",
        "--auto-scope",
        "lift_gamma_gain",
        "heal-frames",
        "--cut-ms",
        "--from-target",
        "--diagnostic",
        "intake",
        "prep-batch",
        "dual-finish",
        "assemble-both",
        "muse_v2v",
        "P_WRAP",
        "Manto Artifact",
        "--window-audits",
        "--target-mask",
        "--mend",
        "--mirror-reach",
        "closeups.jpg",
        "HOSTED_COPY",
    )
    if len(launcher) < 24000 or any(item not in launcher for item in required):
        raise ValueError("Incomplete operator manual: inspect the template before packaging")
    (ROOT / "miracle-soumya-deepta.md").write_bytes(launcher.encode("utf8"))
    print(verify())


if __name__ == "__main__":
    main()
