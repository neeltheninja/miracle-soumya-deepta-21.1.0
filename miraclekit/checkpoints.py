"""Make reviewable local frames; record but never self-approve a specific motion warning."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .common import ensure_output, ids, load, png, require, save, sha, u8
from .evidence import _pair_view
from .fields import field
from .media import frames
from .transfer import Color


def layer_preview(a, m, b, proof):
    from types import SimpleNamespace

    from .grade import render_stack

    require(
        a.phase == "offer" and b["operation"] == "layers", "Preview the bound stack in the offer phase"
    )
    require(not m["is_hdr"], "Use an approved viewing transform for HDR, never an untagged PNG")
    d = Path(a.preview_dir)
    require(not d.exists(), "New preview directory required")
    d.mkdir(parents=True)
    c = Color.of(m)
    n = m["count"]
    sample = ids(a.preview_frames, n)
    sample = sample or sorted(set([0, n // 2, n - 1, *b.get("hard_frames", [])]))
    require(0 < len(sample) <= 16, "Choose up to 16 named checkpoints; use --preview-frames")
    stats = {}
    wanted = set(sample)
    rows = []
    v = SimpleNamespace(
        recipe=a.recipe,
        source=a.source,
        whole=b.get("whole", False),
        strict=b["preservation"] == "pixel_locked",
        scope_mask=a.scope_mask,
        protect_mask=a.protect_mask,
        mask=None,
        amodal_plate=None,
        new_bg=None,
        old_bg=None,
        candidate=None,
        decal_png=None,
        hex_color=None,
        ev=0.0,
        opacity=1.0,
        hidden=None,
        chroma_margin=b.get("chroma_margin", False),
    )
    for i, (q, t, hold, scope) in enumerate(
        zip(
            frames(a.source, m),
            render_stack(v, m, stats),
            field(v.protect_mask, m),
            field(v.scope_mask, m),
            strict=True,
        )
    ):
        if i not in wanted:
            continue
        x, y = c.rgb(q), c.rgb(t)
        im = u8(y)
        f = d / f"look_{i:06d}.png"
        png(f, im)
        _pair_view(u8(x), im, i, d)
        if v.strict:
            fixed = scope == 0
            if hold is not None:
                fixed |= hold >= 0.98
            require(np.array_equal(x[fixed], y[fixed]), "Preview: protected sample drift")
        rows.append(dict(frame=i, look=str(f), sha256=sha(f), inspection=str(d / f"frame_{i:06d}.png")))
    require(not stats.get("warnings"), "An enabled required layer made no measurable adjustment")
    return save(
        d / "preview.json",
        dict(
            status="REVIEW",
            source_sha256=m["sha256"],
            decision_sha256=proof,
            items=rows,
            review="These are code-rendered still checks; not a final or temporal approval.",
        ),
    )


def challenge(a):
    """Only a human source-transition decision can adjudicate a pure, source-backed spike.
    Never remove measurements, mutate an existing audit, or override another blocking issue.
    """
    p = Path(a.transition_report)
    j = load(p)
    decision = load(a.decisions)
    rows = p.parent / "frames.jsonl"
    dest = ensure_output(
        Path(a.out_dir) / "audit.json", a.transition_report, a.decisions, a.source, a.candidate
    )
    require(not dest.exists(), "Choose a new evidence directory")
    require(
        j.get("master_status") == "HOLD"
        and j.get("status") == "HOLD"
        and j.get("render", {}).get("strict")
        and not j["render"].get("warnings")
        and j["web_qc"]["status"] == "REVIEW",
        "Only a sole temporal question on an otherwise clean archive can be examined",
    )
    require(
        j.get("protected_worst") == 0
        and j.get("exact_decoder_rgb_max_255") == 0
        and set(j["issues"]) == {"INSPECT_TEMPORAL_SPIKE"},
        "Never waive a gate on protection, target, timing, registration or seam",
    )
    require(
        j["source_sha256"] == sha(a.source)
        and j["artifact_sha256"] == sha(a.candidate)
        and j["measurements_sha256"] == sha(rows),
        "Evidence changed",
    )
    require(
        decision.get("audit_sha256") == sha(p)
        and decision.get("review") == "source_transition_confirmed"
        and decision.get("reviewer")
        and decision.get("reason", "").strip(),
        "Require an explicit human comparison and confirmation for these frames",
    )
    flagged = {i for s, e in j["issues"]["INSPECT_TEMPORAL_SPIKE"] for i in range(s, e)}
    require(
        sorted(flagged) == decision["frames"] and flagged,
        "Decide each flagged frame, including start and end of every range",
    )
    seen = set()
    for line in rows.read_text().splitlines():
        r = json.loads(line)
        i = r["i"]
        if i not in flagged:
            continue
        t = r["temporal_challenge"]
        require(
            t["source_p90"] >= 12 and t["output_p90"] <= t["source_p90"] + 4 and t["excess_p90"] <= 8,
            "Not independently corroborated by source motion. Repair instead.",
        )
        seen.add(i)
    require(seen == flagged, "Some frames have no source measurements")
    j["source_transition_decision"] = dict(
        original_status="HOLD", original_sha256=sha(p), record=decision
    )
    j["measurements"] = str(rows.resolve())
    j["status"] = j["master_status"] = "REVIEW"
    j["semantic_approval"] = False
    j["diagnosis"]["next"] = (
        "Human source transition adjudication on file. Raw flags retained. Still needs final review."
    )
    return save(dest, j)
