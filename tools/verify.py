#!/usr/bin/env python3
"""Offline checkout verifier. No third party imports. Run before activating any environment."""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTROL = "MANIFEST.sha256"


def digest(p):
    with Path(p).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def payload(root=ROOT):
    files = []
    for f in root.rglob("*"):
        name = f.relative_to(root).as_posix()
        if name == ".git" or name.startswith(".git/"):
            continue
        if f.is_symlink():
            raise ValueError("Link not allowed: " + name)
        if f.is_dir():
            continue
        if not f.is_file() or not re.fullmatch(r"[A-Za-z0-9_.\-/]+", name):
            raise ValueError("Unexpected entry: " + name)
        if name not in (CONTROL, "miracle-soumya-deepta.md"):
            files.append(name)
    return sorted(files)


def formatted(root=ROOT):
    return "".join(f"{digest(root / name)}  {name}\n" for name in payload(root))


def verify(expected=None, root=ROOT):
    control = root / CONTROL
    if expected is not None and digest(control) != expected:
        raise ValueError("Release digest differs from the trusted launcher")
    if formatted(root).encode() != control.read_bytes():
        raise ValueError(
            "Missing, extra or modified file. Use a clean release tree, with the virtualenv outside it."
        )
    body = (
        (root / "skill/launcher.template.md").read_text("utf-8").replace("@@MANIFEST@@", digest(control))
    )
    if (root / "miracle-soumya-deepta.md").read_bytes() != body.encode():
        raise ValueError(
            "Launcher differs from the verified template. A bound launcher goes OUTSIDE this tree."
        )
    return {"verified_payload_files": len(payload(root)), "manifest_sha256": digest(control)}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--expect", help="Previous trusted manifest SHA-256, independent of this checkout")
    args = p.parse_args()
    try:
        print(verify(args.expect))
    except (OSError, ValueError) as e:
        sys.exit(str(e))
