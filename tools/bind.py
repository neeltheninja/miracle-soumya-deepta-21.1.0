#!/usr/bin/env python3
"""Make a pinned external copy of this launcher from a clean public GitHub clone."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import ROOT, verify

NAME = "miracle-soumya-deepta.md"


def git(*args):
    return subprocess.check_output(
        ["git", "-C", str(ROOT), *args], text=True, stderr=subprocess.DEVNULL
    ).strip()


def canonical(url):
    url = url.rstrip("/").removesuffix(".git")
    if not re.fullmatch(
        r"https://github[.]com/[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_.-]{1,100}", url
    ) or url.split("/")[-1] in ("", ".", ".."):
        raise ValueError("Use the clean HTTPS GitHub origin of the source repository")
    return url


def bind(folder, expected=None):
    verified = verify(expected)
    if Path(git("rev-parse", "--show-toplevel")).resolve() != ROOT or git("status", "--porcelain"):
        raise ValueError(
            "Start from the clean repository root, not a parent project or nested directory."
        )
    url = canonical(git("remote", "get-url", "origin")) + ".git"
    commit = git("rev-parse", "--verify", "HEAD^{commit}")
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Expected an immutable full commit ID")
    target = Path(folder).expanduser().resolve() / NAME
    if target.is_relative_to(ROOT):
        raise ValueError("Keep the bound copy outside the public repository")
    text = (ROOT / NAME).read_text(encoding="utf-8")
    for key, val in (("GITHUB_URL", url), ("GIT_COMMIT", commit)):
        if text.count(key + ": AUTO") != 1:
            raise ValueError("Unexpected launcher format")
        text = text.replace(key + ": AUTO", key + ": " + val)
    if len(text) < 40000 or "GIT_COMMIT: AUTO" in text:
        raise ValueError("Missing complete bound operator manual")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return dict(verified, repository=url, commit=commit, file=str(target), installed=False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--expect", help="Trusted manifest digest supplied separately from the repository")
    ap.add_argument("--output-dir", type=Path, default=ROOT.parent / "miracle-binding")
    args = ap.parse_args()
    try:
        print(json.dumps(bind(args.output_dir, args.expect), indent=2))
    except subprocess.CalledProcessError:
        sys.exit("Use a clean Git checkout with an HTTPS origin.")
    except (ValueError, OSError) as e:
        sys.exit(str(e))
