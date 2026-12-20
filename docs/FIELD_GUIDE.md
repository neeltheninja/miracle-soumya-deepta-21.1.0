> **22.0.0:** For real work start with [the operator contract](OPERATOR.md). The examples below describe individual low-level mechanisms or historical tests, not complete authorizations. In particular, separate hard binary permissions from soft coverage; use operate.sh, precision receipts, reviewed handoffs and matching archival splice audits. Do not treat historical counts as current.

# Field guide · from the source to review

Commands here use Bash from a **separate working directory** next to a verified checkout named `engine`. `M` is a shell abbreviation for the executable. Do not run jobs in the repository; no private source or review files belong in a git commit.

```bash
M() { bash ../engine/run.sh "$@"; }
M doctor --out-json environment.json
M selftest --fast
```

Every example uses **real measured inputs you supply**. Filenames in examples are illustrative. `lab` builds its own two reproducible datasets. The package contains no external model client, hidden server, pretrained weights, GitHub credentials or production footage.

## A. Time, geometry and color

```bash
M probe raw.mp4 --out-json inspect.json
# Only if needed. Keep the original read-only.
M normalize raw.mp4 --output source.mp4 --keep-10bit
M probe source.mp4 --out-json meta.json
# Example: after inspection, first frames of later shots are 72 and 164 (zero based).
M probe source.mp4 --cuts 72,164 --out-json confirmed.json
```

`probe` measures decoded presentation timestamps, rational frame rate, color and stream metadata, interlacing, display rotation and offset. Its cut detector proposes boundaries. Verify flashes, pans and dissolves. Specify `--cuts none` for a confirmed single shot. If normalization is unnecessary, use the original as `source.mp4` or change the example paths. `normalize` bakes orthogonal rotation, deinterlaces if needed, pads odd edges and produces a square-pixel CFR working master; choose a deliberate FPS (`--fps 30000/1001` for example) for VFR. Recompute cuts and align masks to the **new** timeline. Reject material which cannot be conformed without a creative timing decision. Use `--audio none` only for intentional silence; `--audio aac` is explicit lossy transcoding, not parity. The default is `copy`. For PCM consider a MOV working master. Keep original sidecars, captions, chapters and extra streams separately: only one video and the mapped audio tracks are assembled.

The internal picture contract is planar 4:2:0 YUV (8-bit or 10-bit). `--keep-10bit` requests retention on normalization; renderers preserve their working depth. Tagged PQ/HLG must have compatible color space and 10-bit depth. `normalize --tone-map` explicitly creates an SDR viewing/edit proxy, not an HDR recovery. Do not transplant SDR candidates into HDR without an approved color transform. Check for missing tags and contradictory metadata. Untagged high-definition images use a BT.709 working assumption, and smaller SD images use the SD matrix. Inspect in a managed viewer. The local per-channel clip, chroma reconstruction and transfer functions do not model a cinema display transform. No metadata-only retagging as a fix for unknown colors.

### Coordinates and data

- Frames are zero-based on the decoded, oriented, **shot-local** raster. Only shot numbers start at 1. `--hard-frames 0-3,9,44-49` is inclusive. Spans in region specs, windows and issue lists are `[start,stop)`; `active_span` and `end_frame` on shots are inclusive. `--window` and `--roi` use **x,y,width,height** in pixels, even for all four values. Normalized still boxes use **left,top,right,bottom** in 0–1. Artwork quad points use pixels, in perimeter order.
- Use the same clock for plates, masks and source. Never repeat a missing mask or enlarge one of the wrong aspect. Prepare a clean matte with the background black and white for inclusion or obstruction as named by the flag. Alpha is continuous. A real embedded alpha track takes priority over brightness, so verify that the chosen file is not accidentally entirely opaque. A bare matte image can be an 8-bit or 16-bit grayscale PNG. Matte videos may be a greyscale or alpha-bearing stream. Masks at reduced size must match aspect. An `.npy` holds H×W or N×H×W coverage, normalized float, boolean or unsigned data. RGB plates and transmission fields use three channels in **RGB** order. RGB plate arrays are linear values in the working primaries; color image files are interpreted as sRGB. Transmission may also be scalar H×W or N×H×W. A per-frame XY map is floating N×H×W×2, in working-resolution pixels. No Python objects or pickles.
- A mask used to *measure* a protected place should come from the source or an approved independent drawing, not the detected change itself. Supply a nonempty control. Distinguish an attached reflection from one across the room. Keep at least three disjoint witnesses where possible: changed center, quiet skin or fixed landmark, and one optical consequence. Do not make every foreground pixel a rigid keep-out if it is translucent.

## B. Plan and isolate shots

```bash
M auto-roi --source source.mp4 --meta confirmed.json --shots 1,2 --scout-only --out-dir scouts
M auto-roi --source source.mp4 --meta confirmed.json --shots 2 --full-frame --n-anchors 4 --out-dir p2
M plan --source p2/s2_roi.mp4 --roi-meta p2/s2_roi_meta.json --brief ../engine/examples/sample-local.json --out-json plan.json
```

The `s2.mp4` working shot is verified against original decoded samples and is silent. `s2_roi.mp4` is the **working input for the edit provider**, never the delivery. The sidecar gives `heroes`, exact shot and ROI frame indices, guide times, dimensions, ROI path, padding and provenance. Inspect each hero and the surrounding motion. The packed clip is a processed proxy even at native scale. `--full-frame` keeps the whole frame with a default 1080-class working limit. `--native` avoids that cap; do not send an oversized result to an incompatible model. With `--from-mask target.mp4` and `--full-frame`, visibility informs guide choice but does not shorten the shot. `--context receivers.mp4` adds the indirect footprint to a moving crop. `--anchor-frames` accepts verified frame indices and takes priority over automatic selection.

```bash
# Use a shot-local track. Omit --follow if a fixed native region contains the full path.
M auto-roi --source source.mp4 --meta confirmed.json --shots 2 --from-mask target.mp4 --context receivers.mp4 --follow --margin 112 --max-short 720 --force-ar 16:9 --out-dir p2native
```

`--force-ar` is a request for a compatible crop; a crop cannot be both overlarge and native. Use at least a full feather width plus defocus/motion allowance on all artificial boundaries. Do not use a static scout pair on a moving target. `--from-scout-orig` plus `--from-scout-edit` measures a registered still difference. For difficult shapes draw a scope instead. Distinguish a target's **first trace** from its first readable anchor; the 12% visibility heuristic selects guides, not edit endpoints. Explicitly check tiny targets, even if the detected area was small. `--active-only` is **not** for a normal mid-shot reveal: use only when the visible target and all interactions genuinely disappear into clean room tone and background. A slow pack (`--pack-fps`) keeps frames but changes the provider motion prior and billed time. Optional `--pad-min-s 4.1` appends held frames, never a reversed action. The finish path trims proportionally and pins endpoints. Prefer a compatible unpadded route. `--require-ltx` blocks an ineligible packed clip.

### Planner / Manto boundary

The brief is a local JSON object. Required: `operation`, `target`, `change`, `preserve`. Optional: `hard_frames` on the prepared input, `cast` keyed by identity with unique `tag`, `risks`, `strict`, `model`, `image_count`, `seconds`, `anchor_times`. Common risk tags: `tiny`, `occlusion`, `caption`, `glass`, `mirror`, `chrome`, `transmission`, `shadow`. Use real facts. `plan` prints constraints and a **non-submitting handoff**. It does not create footage, infer visual intent or establish native model availability. The operation families are listed in `miraclekit/routing.py`. Resolve timing, permissions, guide count, source dimensions and price at the host before any generation. Inspect the response against the actual target. Store every candidate and its shot provenance outside Git.

```bash
# When the user selects a new Muse performance; neither this command nor the repo calls the provider.
M plan --source source.mp4 --brief ../engine/examples/sample-muse.json --board identity.png design.png --out-json muse-plan.json
```

The local `--source` here supplies inspection metadata only. To plan a single opening-frame take set `first_frame` true, remove `aspect` and `image_count`, and pass only that frame after `--board`. For the separate board option, image order is the order in the plan. Do not pass slot times, video, sound references, or a closing frame into the reconstruction path. Label it a new take and review the delivered action against its own intended timing. Do not describe preflight tests as a successful cloud edit.

## C. Image preparation

```bash
M sketch peak.png --coords-out grid.jpg --out swatches.json --measure '{"leather":[0.28,0.34,0.32,0.4]}'
M sketch peak.png --sketch-spec '[{"type":"dashed_circle","box":[0.2,0.3,0.42,0.59],"color":"blue"},{"type":"arrow","from":[0.4,0.5],"to":[0.63,0.49],"color":"blue"}]' --sketch-out guide.png
M isolate product.png item.png --mode auto --match-aspect 16x9 --preview-jpg item-preview.jpg
M lock-kf --base peak.png --edited painted.png --mode object --edit-mask permission.png --occluder-matte hand.png --report lock.json --mask-out active.png --zoom zoom.png --output locked.png
M fuse-keyframes --base peak.png --edits locked_a.png locked_b.png --masks support_a.png support_b.png --output ensemble.png --report ensemble.json
```

Keep the original clean; annotate a separate copy. `isolate` removes a simple connected border or cleans a real alpha. `--keep-position` is for in-shot matte alignment, not a padded reference. A mixed background is held for an actual cutout. A `lock-kf` output is not automatically accepted: inspect raw, registered, locked, glare, foreground and heat map. Wrong aspect, rejected alignment, unknown alpha and overlapping disjoint layers need attention. Keyframe permission is a hard limit after filtering. The automatic region is evidence of visual difference, **not** proof of semantic locality. `--protect-mask` is aligned coverage; `--occluder-matte` expects original RGB plus alpha. A failed occluder must not be discarded silently. `--effect-mask` is the indirect receiver. `--original` plus `--prev-mask` tests an accumulated edit against its initial untouched master. Only use `.png` on the locked route. A guide that exceeds the cap must be repacked rather than transcoded to JPEG and called exact. `--roi-meta` without `--base` is an aspect-only compatibility branch with no pixel guarantee.

`--mode surface` is for an unchanged material surface; `--mode lighting` is for local illumination. Optional `--retinex-detail` transfers a controlled high-frequency band in regions with supporting geometry; never use it for a different animal or design. `--mode global` bypasses local snapback; inspect structure separately. `--mode quad --config screen.json` uses the full inner region and tapers to an outer polygon. Example normalized config:

```json
{"allow_boxes":[[0.1,0.1,0.8,0.9]],"inner_quad":[[0.25,0.3],[0.6,0.28],[0.6,0.7],[0.25,0.68]],"outer_quad":[[0.21,0.26],[0.65,0.24],[0.65,0.76],[0.21,0.75]],"protect_boxes":[[0.4,0.45,0.43,0.55]],"shade_match":false}
```

## D. Coverage is not identity

```bash
M regions --source shot.mp4 --spec ../engine/examples/sample-regions.json --output allowed.png --preview preview.png
M regions --source shot.mp4 --spec moving.json --output focus.npy --preview focus-grid.png --hard-frames 0,11,18,25
M track --source shot.mp4 --seeds seeds.json --hidden 10-11 --max-gap 8 --output matte.npy --report track.json
```

`moving.json` example, for a shot of at least 26 frames:

```json
{"regions":[{"kind":"ellipse","span":[5,26],"keys":{"5":[0.3,0.4,0.45,0.68],"25":[0.55,0.42,0.72,0.69]}},{"kind":"poly","op":"subtract","span":[14,20],"keys":{"14":[[0.48,0.42],[0.59,0.41],[0.5,0.6]]}}]}
```

Shapes interpolate between measured keys within a span; they are not automatic segmentation. `op` can add, subtract, or intersect. Fixed PNG requires a single key per shape spanning the clip. `seeds.json` is a frame-index-to-filename map, e.g. `{"0":"start.png","8":"before.png","12":"return.png","20":"next.png","25":"end.png"}` relative to the JSON file. The tracker checks both directions, refuses large gaps, and reports weak support and disagreement. Give returning subjects a new seed. Don't flow through cuts or leave the old object in a now empty area. `track` is a short-gap assist, not neural segmentation.

## E. Finish a candidate

```bash
M finish --source p2/s2.mp4 --candidate take2.mp4 --roi-meta p2/s2_roi_meta.json --mode direct --witness-mask fixed.png --need-mask core.npy --hard-frames 0-3,12 --archival --out-dir v1-s2
M finish --source p2native/s2.mp4 --candidate crop2.mp4 --roi-meta p2native/s2_roi_meta.json --mode window --feather 56 --out-dir v1-s2-window
M smart-seam --source p2/s2.mp4 --candidate take2.mp4 --roi-meta p2/s2_roi_meta.json --scope-mask permission.npy --protect-mask hand.npy --focus-mask seed.npy --need-mask target.npy --effect-mask reflection.npy --mirror-reach --localize --archival --strict --out-dir v1-s2-lock
```

- **Direct:** one coherent take, no silhouette blend. It may change the surroundings. With matching decoded dimensions and color descriptors, no detail or grade adjustment, it passes the chosen candidate samples to the encoder without an RGB round trip. For an explicitly approved full look change select `--global-restyle`. This is not a remedy for accidental drift. `--witness-mask` measures an area without compositing it. Never claim source pixels are exact in direct mode.
- **Window:** inverse the recorded crop path. Mix only at artificial edges in linear light. No artificial ramp at a real frame edge. A full-frame candidate for a subregion must be declared via `--full-frame-cand`. Avoid `--allow-resize` unless the resolution compromise is approved. A delivery enlarged by resampling is not native resolution.
- **Smart seam:** localize change islands, including thin and separated ones. `--localize` rejects changes explained by small displacement of nearby material; it can miss low-contrast detail. `--focus-mask` seeds connected components and is not a silhouette. `--effect-mask` measures a separate indirect change. Inspect the contact zone. `--scope-mask` is the allowed ceiling; `--scope-taper` tapers inside an already generous permission area. `--protect-mask` is true foreground. The four-level blend is restricted to the transition band and clamped to the source/candidate color interval. Measured source protection applies to the archival **Y and shared UV samples** only when an independent scope and `--strict --archival` are supplied. A border pixel may share chroma, so a paint job a single sample wide can lose chroma. Avoid tight roto around moving objects.
- `--extra second.mp4:second.json` merges independent, non-overlapping same-shot candidate regions. Explicit overlap is a composition decision: stack on a previously accepted lossless master and update the shot metadata. Optional `--anchor` damps low-frequency changes in quiet areas from the original; it is not a guarantee against drift.
- `--timing exact` rejects frame-count differences. `auto` uses a constrained gradient alignment when counts differ, with endpoints pinned and a uniform fallback for ambiguous pictures. Same counts do not guarantee identical action. `uniform` avoids a biased content match. `stretch` is a deliberate override, not an artifact repair. Read the saved frame map. If color tags differ, verify an unedited landmark; `--candidate-as-source` only reinterprets a known mislabeled SDR transfer with otherwise matching signal. Do not guess it from a single screenshot.

## F. Local optics and artwork

```bash
M local-fx --mode tint --source shot.mp4 --mask cloth.npy --protect-mask strap.npy --hex-color '#1F5C46' --preserve-steam --out-dir green
M local-fx --mode gain --source shot.mp4 --mask lamp.npy --ev -1.1 --out-dir dim
M local-fx --mode shadow --source shot.mp4 --mask receiver.npy --softness 5 --ev -0.7 --out-dir grounding
M local-fx --mode bg --source shot.mp4 --mask alpha.mov --old-bg old.mp4 --new-bg new.mp4 --wrap 0 --out-dir set
M local-fx --mode glass --source shot.mp4 --mask lens.npy --old-bg old.npy --new-bg new.npy --transmission-map tau.npy --refraction inverse_xy.npy --temporal 0 --out-dir lens
M local-fx --mode reflection --source shot.mp4 --mask receiver.npy --old-bg old_subject.npy --new-bg new_subject.npy --source-quad '[[40,20],[140,20],[140,80],[40,80]]' --quad-track mirror.json --roughness 3 --strength .38 --out-dir reflection
M local-fx --mode cleanplate --source shot.mp4 --mask removal.npy --amodal-plate clear.png --out-dir cleanup
M local-fx --mode relight-gloss --source shot.mp4 --candidate matched-relight.mp4 --restore-detail .40 --out-dir light
M local-fx --mode decal --source shot.mp4 --decal-png lettering.png --quad '[[60,42],[170,49],[175,112],[52,109]]' --track-quad --out-dir lettering
M local-fx --mode garment --source shot.mp4 --mask cloth.npy --protect-mask strap.npy --decal-png design.png --mesh mesh.json --out-dir printed
```

All plates must be aligned and cover the action. For static clean plate alignment use `--static-plate` only when already registered. If no clean plate is supplied, the observed-pixel median needs the hidden background to have actually been visible. `--whole` explicitly selects global gain. `--temporal 0` leaves a measured alpha untouched. Use optical-flow stabilization for uncertain edges only. `--wrap` is an artistic light-wrap control, not a physics solver.

A real sampled foreground with coverage A is `C = A·F + (1−A)·B`. With a registered old plate, replace through `C + (1−A)·(Bnew−Bold)` rather than applying coverage a second time. For the lens let M be its coverage, T its transmission and D its backward lookup: `Cnew = C + (1−M)·ΔB + M·T·warp(ΔB,D)`. The unchanging surface reflection stays in C. `--glass-only` removes the first increment when only the view through the medium should change. `--transmission .7` or `--transmission .72,.65,.5` is an alternative to a map. Use `--flat-glass` instead of refraction only for an intentional no-displacement approximation. Clipping, caustics and unknown unseen surfaces are not invertible. An opaque foreground crossing requires a separate holdout; registering the plates and fields is essential.

`--quad-track` is keyed by local frame number with four ordered pixel-space corners per frame. `--mesh` uses the same map but a rectangular grid of `[x,y]` vertices, row-major from top left. Each key must have the same topology and a consistent winding. The projected decal is premultiplied before warping. An untrackable plane or inverted triangle must be re-keyed. Example static two-panel mesh:

```json
{"0":[[[30,25],[95,27],[160,22]],[[34,68],[94,75],[158,66]],[[40,116],[90,120],[160,117]]]}
```

## G. Conform, versions and sound

```bash
M cut-windows --source longshot.mp4 --window-frames 220 --overlap 12 --out-dir win
# Read the next window's anchor_from_prev in win/windows.json; use it in the previous conformed render.
M last-frame --video previous.mp4 --frame 208 --output start.png
# List exactly one conformed take per window, in order. This example assumes two.
M stitch-windows --source longshot.mp4 --windows-json win/windows.json --clips one.mp4 two.mp4 --output shot-v1.mp4 --report join.json
M splice --source source.mp4 --meta confirmed.json --edits 2=v1-s2/delivery_lossless.mp4 --save-manifest versions/v1.json --archival --output v1.mp4
M splice --source source.mp4 --meta confirmed.json --manifest versions/v1.json --edits 2=repaired/delivery_lossless.mp4 --save-manifest versions/v2.json --archival --output v2.mp4
M splice --source source.mp4 --meta confirmed.json --manifest versions/v2.json --edits 2=source --save-manifest versions/v3.json --output rollback.mp4
M mux-stems --video shot.mp4 --voice spoken.wav --background bed.wav --offset-ms 180 --bg-gain 0.65 --output dub.mp4
```

`208` is only correct when the next window starts 208 frames into the prior one. Use the actual local index. The join defaults to a single handoff; `--join blend` is only for demonstrably matching overlaps. Never crossfade from a new subject into an old one. Inspect either side of a cut at normal speed. Do not independently color-match two render windows without checking the overlap.

Each manifest stores relative paths, take hashes, parent, approved cuts, original hash and output hash. Keep the folder structure and original files when moving a job. Restoring a manifest does not redownload media. To revert to an earlier version, use its manifest without `--edits`, or reopen the previously approved output. The fast stream-copy path must pass a decoded sample and timeline comparison. Non-random-access or incompatible cuts fall back to rendering; for sample preservation supply `--archival`. It may be slower than generating a tiny preview. There is no fixed retake speed. A saved web derivative does not recover the first lossless master.

## H. Review and targeted retakes

Use [Manto Artifacts](MANTO.md) for every interactive review. `review` prepares a paired proxy; `catalog` packages a comparison; `sheet` packages a grid of clips or stills. The Manto agent publishes the result and validates returned notes with `retakes`. A movie export is not the review interface. Do not commit media, notes, links or publication records.

```bash
M audit --source source.mp4 --candidate v1.mp4 --hard-frames 0-2,71-73 --out-dir qa
M review --source source.mp4 --candidate v1.mp4 --audit qa/audit.json --meta confirmed.json --id main --revision v1 --label 'Review 01' --out-dir gallery
M batch --recipe ../engine/examples/sample-batch.json --report job-check.json --check-only
```

A `batch` is a list of explicit local operations, not a shell or a cloud scheduler. It parses the entire recipe, records each result and stops at a hold, authorization boundary or failure. `--check-only` checks structure, not the creative plan or file availability. Read the JSON receipts.

## I. QC and a reason to stop

An exit status of `0` does not approve a visual result. `audit.json` and `frames.jsonl` measure actual decoded outputs. `qa_triage.jpg` shows sample source, output and amplified difference; adjacent PNGs give native crops. Inspect the full output and both edges of every reveal, not just a large close-up. `--quick` turns off motion-compensated flicker checks; it is for diagnostics only. The primary audit for `--strict` is the lossless file; the sibling web file gets its own audit. Only supply a matching audit to a viewer. Look at all error and warning fields even if a requested edit appears obvious.

Symptom | First action | Do not
---|---|---
Dark rim, old fabric or duplicated lettering | Inspect raw candidate versus assembled frame and actual matte; remove redundant edge restoration | Blur the entire RGB image
Film-wide drift on a local request | Check color tags, timing and exposed witnesses; try a native window if supported | Mark a local edit global
Ghost hands or two sets of utensils | Compare source contact position to the candidate before compositing; use a source-derived tint or replace the failed take | Feather two different poses together
Disappearing thin detail | Check per-instance seed, registered support and split pieces | Keep only the largest connected component
Reflection missing | Add separate receiver evidence; inspect the approved raw take | Copy the old reflection unchanged
Old object visible at beginning or end | Check visibility and guide frames, inspect provider clock and unpadding | Crossfade to the original within a shot
Wrong speaker, audio offset or short track | Revisit source PTS, intentional stem offsets and delivery audio policy | Trust duration alone as a checksum

Before another paid take, determine which stage failed. A wrong candidate cannot be repaired by changing a seam threshold. A good candidate should not be regenerated because of a compositor error.
