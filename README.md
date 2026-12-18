# Miracle Edit · 21.1.0

Reproducible shot editing and finishing for Manto. The workflow is **`miracle-soumya-deepta`**. Its launcher is [miracle-soumya-deepta.md](miracle-soumya-deepta.md). Frame comparisons, shot groups and still reviews open in **Manto Artifacts**. GitHub hosts only code, configuration, tests and documentation. No personal footage, live media bindings, external UI hosting, paid SDK, model weights or credentials belong in this repository.

## Publish this folder on GitHub

1. Create an **empty public repository**, with no generated README, license, templates or gitignore. Its repository name can be any valid name. The launcher filename and command name stay `miracle-soumya-deepta`.
2. Extract the release ZIP in an empty folder. Put its contents at the **repository root**. Include `.gitignore` and `.gitattributes`. Do not upload the ZIP itself or nest the folder inside the repository. Do not rename, reformat or edit any files before the first push. No substitutions in the launcher are necessary.
3. Use GitHub Desktop to commit all the extracted files and publish, or run the commands below in the extracted folder. Replace only `OWNER` and `REPOSITORY` in the command.
4. Send Manto the **public repository URL**. Manto can resolve its current commit, compare the exact file manifest against the separately supplied release, and prepare a pinned launcher. The installation is a separate approval step. A public GitHub repository does **not** publish a Manto skill to the workspace.

```sh
python3 -I -B -S tools/verify.py
git init -b main
git add --all
git status --short
git commit -m 'Miracle Edit 21.1.0'
git remote add origin https://github.com/OWNER/REPOSITORY.git
git push -u origin main
git rev-parse HEAD
```

Use the clean HTTPS repo link, not a folder link or a link with credentials. After the first push, keep the pinned release reachable. If you intentionally change it, test and approve a **new release**; the deployed skill does not update itself when a branch moves.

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

- [Operator guide](docs/FIELD_GUIDE.md) — coverage, optics, crop paths, shot preparation, retakes and sound.
- [Routing](docs/ROUTES.md) — 15 editing families and model boundaries.
- [Command reference](docs/CLI.md) — generated from the included parser.
- [Verification](docs/VALIDATION.md) — what the tests establish and what still needs review.
- [Metadata](skill/metadata.json) — command identity. `skill/launcher.template.md` is the maintainer source, not a second deployment file.

Exit 2 means invalid input or execution error. Exit 3 is a technical hold. REVIEW is a request to inspect, not proof that a person accepted it. Do not regenerate the entire video to resolve a local packaging or compositor error. A source author's permission, service rights and the suitability of each asset for public use remain separate matters. No license to third-party models or footage is granted by this repository.
