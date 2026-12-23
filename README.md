# Miracle Edit · 27.0.0

Reproducible shot editing and finishing for Manto. The workflow is **`miracle-soumya-deepta`**. Its launcher is [miracle-soumya-deepta.md](miracle-soumya-deepta.md). Frame comparisons, shot groups and still reviews open in **Manto Artifacts**. GitHub hosts only code, configuration, tests and documentation. No personal footage, live media bindings, external UI hosting, paid SDK, model weights or credentials belong in this repository.

## What 27.0.0 changes

- **One solver for video and stills** ([how it works](docs/FUSION.md)). A take becomes Normal and Pixel-Locked in one pass, a matte is optional, and a take or matte of another size, length or rate is conformed by content instead of being refused.
- **The edit is never dropped.** Weak registration, a lost tracker or a wrong protection matte no longer bring the old object back.
- **Flicker is repaired as a whole run, in both results.** `--mend A-B` repairs a range named by a person.
- **Clean edges behind hands, hair and motion blur**, rebuilt from the picture's own colour line.
- **Hints do not block.** `HOLD` is kept for a wrong file. Everything else is a frame to look at.
- **About five times faster** at 1080p on the same host.

The [verification record](docs/VALIDATION.md) lists the trials, including what 26.0.0 did on them. `--classic` keeps the previous route.

## Production entry point

Use `bash operate.sh` for the guided workflow. `bash run.sh` remains the low-level development CLI; its examples are not an approval path. Read [the full command](miracle-soumya-deepta.md), [operator handbook](docs/OPERATOR.md), [color stack](docs/LAYERS.md) and [method notes](docs/METHODS.md). No host calls are made by the kit. Ask separately about preservation and generation, preview, verify every guide before reuse, keep receipts for assembly and inspect human-visible edges even if the outside metric is zero. No automatic promotion from review to approved. Keep production data outside this folder.

## Reproducible checkout

A public source copy has `AUTO` for both Git binding fields. This avoids trying to include a commit's own SHA in its contents. To create a deployment copy yourself, use a **fresh clone with its public HTTPS origin**, check the manifest against the originally received fingerprint, then run:

```sh
python3 -I -B -S tools/verify.py
python3 -I -B -S tools/bind.py
```

The binder writes `../miracle-binding/miracle-soumya-deepta.md`, outside the repository. It reads the actual full commit from Git, checks the origin and the clean worktree, verifies the release and refuses to overwrite an existing deployment copy. A different output folder can be selected with `--output-dir`. When the clone has no public HTTPS origin, re-clone from your public URL. Never commit the bound copy. Only use a checkout whose content and publisher you trust. A checksum detects changed content, not whether you can trust the publisher.

## Runtime

Linux or macOS with Bash, Git, Python 3.12+, uv, FFmpeg and FFprobe on PATH. The host needs AVC/HEVC and AAC support; the extended tests use zscale, tone mapping and related filters. The checked `uv.lock` pins Python dependencies. The first sync needs PyPI or a populated cache. The virtual environment is outside the code tree. Use `MIRACLE_CACHE` for an absolute custom cache location. Run from the verified checkout, keeping input and output files **outside it**.

```sh
bash run.sh doctor
bash run.sh selftest --fast
bash run.sh selftest
bash run.sh --help
# Rebuild two controlled tests and the associated comparison proxies.
bash run.sh lab ../lab-01 --frames 48 --width 640
```

The optical tests generate local data; none is bundled. The editing CLI can run on supplied material without a Manto service call. Cloud candidates, extraction and payment approvals stay with Manto. Muse Video 2 is available as an explicitly selected still-guided **new take**, not source-video preservation. No model access or outcome is promised.

## A first deterministic edit

```sh
bash run.sh probe ../source.mp4 --out-json ../meta.json
# If required, normalize to a new working master and probe it before editing.
bash run.sh local-fx --source ../source.mp4 --mode gain --ev 0.25 --whole --archival --out-dir ../take01
bash run.sh review --source ../source.mp4 --candidate ../take01/delivery_web.mp4 --audit ../take01/audit.json --id shot01 --revision r1 --label 'Exposure study' --out-dir ../review01
```

`review` prepares `clip.json` and a packed movie. It does not publish, open a local player or replace the master. The Manto agent resolves the job media at runtime, prepares a `catalog` for the comparison or `sheet` for a group, and publishes the Manto Artifact. The interface supports a draggable split, A/B, amplified difference, zoom, pan, slow playback, frame stepping and timestamped flags. Feedback is checked against the publication and clip revision before a retake list is created. **No GitHub Pages, Node server, sign-in token or playback service is required.** See [Manto integration](docs/MANTO.md).

## Reference

- [Fusion finish](docs/FUSION.md) — how both results are made, report keys, limits.
- [Operator guide](docs/FIELD_GUIDE.md) — coverage, optics, crop paths, shot preparation, retakes and sound.
- [Routing](docs/ROUTES.md) — 15 editing families and model boundaries.
- [Command reference](docs/CLI.md) — generated from the included parser.
- [Verification](docs/VALIDATION.md) — what the tests establish and what still needs review.
- [Metadata](skill/metadata.json) — command identity. `skill/launcher.template.md` is the maintainer source, not a second deployment file.

Exit 2 means invalid input or execution error. Exit 3 is a technical hold. REVIEW is a request to inspect, not proof that a person accepted it. Do not regenerate the entire video to resolve a local packaging or compositor error. A source author's permission, service rights and the suitability of each asset for public use remain separate matters. No license to third-party models or footage is granted by this repository.
