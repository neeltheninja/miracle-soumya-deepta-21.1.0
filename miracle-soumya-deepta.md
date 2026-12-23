# miracle-soumya-deepta

Miracle Edit 27.0 · One command for selective video, still, 3D, graphics, brand and sound edits in Manto. It works out what must change, gets one good take from a model you approve, and turns that single take into **two finished results: Normal and Pixel-Locked** (0/255 outside the edit, checked sample by sample) at no extra video credits. Every stage is wired to a native Manto tool or to one engine command. It scales across 4 tiers, covers 22 use cases, keeps 4 approval gates and lets eyes beat metrics.

GITHUB_URL: AUTO

GIT_COMMIT: AUTO

MANIFEST_SHA256: 89e42c65bb93134199c089906428b2a5a74be2c1bb90d02d8e947bbd2a122741

HOSTED_COPY: AUTO

---

## 0. Fast Path and Wiring Contract (Read First)

### 0.1 The fast path: one shot, or the pilot shot of a longer job

| # | Do | Result |
|---|---|---|
| 1 | `video_audio_analysis(video_audio_url="$state:/assets/<src>/url", detect_shots=true)` alone, then `state` + `canvas_read({})` | exact cuts, story, sound, existing boards |
| 2 | **Sandbox 1:** bootstrap (Section 3) + `M intake` + `M prep-batch --n-anchors 1` | `scouts_grid.jpg`, the native shot, its peak frame |
| 3 | `credits(op="estimate")` → **Gate 1** (csv + bundled questions) | mode, model, specs, price approved once |
| 4 | One anchor still → look at it → `M lock-kf --precision --auto-scope` → **Gate 2** | one approved locked still |
| 5 | In ONE response: `video_create_edit` for the take + `media_extract(segmentation, output="matte")` when Section 9 says a matte helps | the take (and its matte) |
| 6 | **Sandbox 2:** bootstrap + `M dual-finish`; look at `closeups.jpg` | Normal + Pixel-Locked + two comparison proxies |
| 7 | **Sandbox 2:** `M catalog` → next turn `artifact(action="publish")` → **Gate 3** → deliver | A/B studio, approved files |

**Speed and spend rules**
- Send every call that needs no other result in the same response. Never poll: a sandbox run waits up to 5 minutes by itself.
- `M dual-finish` takes about 0.3 s per frame at 720p–1080p and 2 s per frame at 4K, both results, checks and proxies included. When that passes 4 minutes, use `background: true, resume: true`.
- One bash script per sandbox run, batch all local work into it, and `op=stop` as soon as nothing local is left.
- Paid work is never repeated because of a number. Section 1 says what counts as a fault and who fixes it.

### 0.2 How handles move

1. **Into the sandbox.** Every `sandbox(op="run")` sends ONE script: `files: [{path: "step.sh", content: "..."}]` with `command: "bash step.sh"` (no arguments, no heredocs, no long inline commands). Inside it, each Manto asset is a literal handle, resolved before the script starts:
   `fetch-asset $state:/assets/<id>/url /tmp/job/raw.mp4`
   Never build a `$state:` path from a shell variable. To pass a whole map of handles, add `{path: "urls.json", assets: "$state:<run>/review/v1/proxies"}` to `files`; every pointer inside arrives as its real URL.
2. **Where files live.** Engine in `/tmp/engine`, scratch in `/tmp/job`, and only what must leave the sandbox in the working directory `./`:
   - **1–3 pictures to look at** (`scouts_grid.jpg`, `zoom.jpg`, `closeups.jpg`): copy to `./`, do not `present`, then `view_image` on the direct image URL listed under `Uploaded files`. The `.jsonl` inventory link is not an image and cannot be opened by any tool.
   - **Files another Manto tool needs** (a shot, an anchor frame, a locked still, proxies): copy to `./` and list in `present` with `group: "$state:<run>/setup/canvas/raw_group"`. The result returns `asset_id:<id>`; pass `$state:/assets/<id>/url` on.
   - **Final deliverables:** `present` with `group: "$state:<run>/setup/canvas/group"`.
   - **Artifact files:** `./artifact/studio.html` and `./artifact/data.json`, published in the NEXT turn.
   - **Carry-over to a later sandbox** (window crops, multi-shot jobs): `tar -cf ./job_state.tar -C /tmp job`, `sandbox(op="save", project="<run_slug>", files=["job_state.tar"])`, `sandbox(op="stop")`; later `sandbox(op="fetch", source={"project": "<run_slug>"})` and `tar -xf ./job_state.tar -C /tmp`. A full-frame single shot needs none of this: fetch the shot asset and the take again.
3. **Tool chain map.**
   - `video_audio_analysis` → `start_ms` cuts → `M intake --cut-ms "<ms,...>"` (returns `engine_compatibility` per shot)
   - `canvas_read({})` → `<run>/setup/canvas` (`placement_kind`, `group`, `raw_group`)
   - `state cat scope='@org' path='/brands'` and `/assets` → logos (`$state:@org/assets/<id>/url`), palette, fonts for branded work
   - `credits(op="estimate", steps=[...])` → the Gate 1 quote · `AskUserQuestion` (alone in its turn, up to 4 questions) → Gates 1–4
   - `preset_search` (one round before a generation) → craft wording for prompts · `world_views` → 3D-consistent plates
   - `image_create_edit(model_name="<latest>", image_urls=["$state:/assets/<frame>/url", ...], save_to=...)` without `aspect_ratio` → `view_image` → `M lock-kf --precision --auto-scope` → locked anchor asset
   - `video_create_edit(model_name="<latest>", reference_video_urls=["$state:/assets/<shot>/url"], reference_image_urls=["$state:/assets/<anchor>/url", ...], generate_audio=false, save_to=...)` → automatic analysis and sampled frames → the take
   - `media_extract(source_url="$state:/assets/<shot>/url", model="segmentation", segmentation={prompt: "<noun>", output: "matte"})` | `alpha` | `depth` | `audio_separation` → matte asset → `M dual-finish --target-mask` / `--protect-mask`. Any size, rate or slightly different frame count is accepted.
   - `upscale(type="video", model="topaz_proteus_video_upscale", ...)` → optional, for a 720p take on a 1080p+ hero shot
   - `lipsync(identify_faces)` → `lipsync(generate, model_name="sync-3")` · `audio_create_edit` / `voice_clone` / `music_create` / `sfx_create` → `video_audio_analysis` → `M mux-stems`
   - `sandbox` (`M dual-finish` → `M assemble-both` → `M catalog`, HyperFrames CLI, or Blender on `gpu`) → `present` → `artifact(publish)` → final `present` → one closing `video_audio_analysis` → `sandbox(op="stop")`

---

## 1. Visual-First QC: Who May Block, Who May Only Point

1. **`HOLD` means the file is wrong, nothing else:** `LOCK_LEAK` (a protected sample changed), `EDIT_NOT_APPLIED` (the old object is still there), `NO_MEASURABLE_CHANGE`. A wrong clock, size, colour space or soundtrack stops the command with a sentence that names the fix.
2. **`look_at` never blocks.** `LOOK_AT_SEAM`, `LOOK_AT_EDIT_LIMIT`, `LOOK_AT_COLOUR_JUMP` on video and `SEAM`, `EDIT_LIMIT`, `WIDESPREAD_CHANGE` on stills list frames to open. If those frames look right, deliver and move on. Older commands (`finish`, `smart-seam`, `audit`) can still print stricter hints such as `INSPECT_TEMPORAL_SPIKE`: treat them the same way.
3. **Look in this order:** `closeups.jpg` (native crops of the edit at the riskiest frames, Original | Normal | Pixel-Locked), then `dual_triage.jpg`, then both proxies at full speed. Use `view_image(resolution="high")`.
4. **Whose fault is it?**
   - Visible in **Normal** too (wrong object, broken hand, morphing, lost gesture, wrong text): the take is wrong. Fix the anchor or prompt, tell the user, ask before a paid retry.
   - Visible only in **Pixel-Locked**: the finish is wrong. Rerun `M dual-finish` with one of the controls in Section 9. That costs no generation.
   - A great looking still or shot with a hint attached: **keep it.** Never regenerate it.
5. **Lean anchors.** 1 anchor (`peak`, or `t=0` for `ltx_2_5_shot_edit`) on stable or short shots, 2–3 only on big rotations, reveals or occlusions.
6. **Rules that never relax:** no ad-hoc `ffmpeg -shortest`, `setpts` or manual overlay on deliverables; say "original audio unchanged" only when a report prints `"exact_audio_match": true`; say that the exact 0/255 lock holds on `delivery_lossless.mp4` while the web copy is compressed; on 2+ shots run ONE pilot first and keep ONE video model per scene.

---

## 2. Dynamic Complexity Router — 4 Adaptive Tiers

| Tier | When to Use | Fast Connected Workflow |
|---|---|---|
| **Tier A · Instant Still Precision Edit** | 1+ images (recolor, swap, remove, logo/text, relight, background replace). | Skip video `intake`/`prep-batch`. Check `@org` brand kit if branded. Pure color/light: code-only `M lock-kf --precision --recipe` (0 image cr). Otherwise edit on latest image model → visual `view_image` check → `--auto-scope` snapback (or `--edit-mask` if strict lock asked) → deliver (+ `review_sheet` if batch). |
| **Tier B · Zero-Video-Credit Code-Only Video** | Geometry & acting fixed: color/hex dye (`tint`/`hue`), CDL/temperature/bloom/light (`lift_gamma_gain`/`temperature`/`bloom`/`light`+`normals`/`exposure`/`shadow`), planar logo (`decal`), folding cloth print (`garment`), static removal (`cleanplate`), refractive glass/mirror (`glass`/`reflection`), soft-hair background swap (`media_extract(alpha)` ≤1080p + `bg`), or animated titles/HUDs (`HyperFrames CLI`). | `M intake` → Gate 1 (`code_only` or `no_video`) → masks (`M regions` / `M regions --from-target` / `M track --native`) → 1–3 preview frames to `./` → Gate 2 → `M local-fx --mode layers` (or local mode / HyperFrames overlay) → `M splice` → Manto Artifact review! Zero video credits! |
| **Tier C · Fast Single-Shot Video Edit** | 1-shot video (`≤30 s`) needing new geometry, animal/object swap, wardrobe drape, glass replacement, character remake, or global relight/restyle. | `M intake` → Gate 1 (confirm **Dual Normal + Pixel-Locked** + latest engine) → `M prep-batch` (**1 anchor** default, **2–3** only on reveal/occlusion) → visual-first anchor (`--auto-scope`) → Gate 2 → 1 generation on latest confirmed engine (+ Topaz if 720p→1080p+) → **`M dual-finish`** (matte optional) → Manto Artifact Studio (`ui/studio.html`). |
| **Tier D · Multi-Shot / Long-Form / Hybrid VFX** | 2–50+ shots, >30 s unbroken takes, Viggle multi-actor remakes, Blender 3D inserts, HyperFrames graphics, `world_views` set extensions, or multi-speaker `lipsync` + audio mix. | `M intake` (`cuts_check.jpg` + `scouts_grid.jpg` + `engine_compatibility`) → Gate 1 → **Single-Shot Pilot Gate FIRST** → parallel `M prep-batch` + parallel same-engine batch → `M dual-finish` per shot → **`M assemble-both`** → Dual-Variant Manto Artifact Studio + selective `M retakes`. |

---

## 3. Engine Bootstrap (Top of Every `step.sh` in a Fresh CPU Sandbox)

Copy it as it stands, with the values from the header. It finds the release in the GitHub history by its fingerprint, so later pushes cannot break this command. If GitHub does not hold the release yet, it uses the identical hosted copy. Either way every file is checked before anything runs.

```sh
set -eu
REPO="<GITHUB_URL>"; LOCK="<MANIFEST_SHA256>"
COPY="<HOSTED_COPY link, or empty>"; COPY_SHA="<HOSTED_COPY sha256, or empty>"
E=/tmp/engine
check() ( cd "$E" && printf '%s  MANIFEST.sha256\n' "$LOCK" | sha256sum -c --quiet && sha256sum -c --strict --quiet MANIFEST.sha256 && python3 -I -B -S tools/verify.py --expect "$LOCK" )
if [ ! -f /tmp/engine.ok ]; then
  rm -rf "$E"; FROM=
  if GIT_TERMINAL_PROMPT=0 git clone -q "$REPO" "$E"; then
    for c in $(git -C "$E" log --format=%H); do
      [ "$(git -C "$E" show "$c:MANIFEST.sha256" 2>/dev/null | sha256sum | cut -c1-64)" = "$LOCK" ] || continue
      git -C "$E" checkout -q --detach "$c" && check >/dev/null 2>&1 && FROM="github $c" && break
    done
  fi
  if [ -z "$FROM" ]; then
    rm -rf "$E"; fetch-asset "$COPY" /tmp/engine.zip
    printf '%s  /tmp/engine.zip\n' "$COPY_SHA" | sha256sum -c --quiet
    python3 -m zipfile -e /tmp/engine.zip "$E"; FROM="hosted copy"
  fi
  check; echo "ENGINE $FROM"; touch /tmp/engine.ok
fi
mkdir -p /tmp/job
M() { bash /tmp/engine/run.sh "$@"; }
```

Then write the job's own lines below it. `M doctor` prints the toolchain when something looks off; `M <command> --help` lists every option. Deeper reference in `/tmp/engine/docs/`: `FUSION.md` (how the finish works and its limits), `TURBO_RECIPES.md`, `CLI.md`, `LAYERS.md`, `MANTO.md`, `ROUTES.md`, `FIELD_GUIDE.md`, `METHODS.md`, `OPERATOR.md`.

---

## 4. Latest-Models-Only Picker & Complete Manto Capability Matrix

Always quote with live `credits(op="estimate")` — never hard-code rates. Present **ONLY** these latest models in Gate 1!

**Freshness rule:** your own live tool schema beats this list. Before Gate 1 compare its model names with the families below: a newer version of a family replaces the older one here, a model that is missing from the schema is not offered, and a limit that differs follows the schema.

### Latest Video Models (Present ONLY These in Gate 1)
1. **`seedance_2_6` (NEWEST FLAGSHIP — 4–30 s, 720p/1080p/2160p 4K, ≤30 image refs, ≤10 clips, no 480p):** ByteDance's newest flagship V2V/I2V editor; top pick for native 1080p/4K fidelity.
2. **`seedance_2_5` (HERO DEFAULT — 4–30 s, 480p/720p/1080p/2160p 4K, ≤30 image refs, ≤10 clips):** Default all-around source editor for moving subjects, animals, reveals, glass/reflections, and multi-actor remakes (source ≥4 s).
3. **`seedance_2_5_flash` (FAST BUDGET — 4–30 s, 480p/720p only, ≤10 image refs, ≤5 clips):** Fast economical V2V route — pair with **`topaz_proteus_video_upscale`** when master >720p! (Disambiguate *"seedream 2.5 flash"*.)
4. **`happywan_preview` & `happywan_prime` (LONG-SHOT V2V — 2–45 s unbroken, 480p/720p/1080p, ≤50 image refs, 24–60 fps exact — re-encode 23.976→24 fps; OMIT `aspect_ratio` on V2V):** Strong native 1080p V2V; keep ONE tier across all shots of a scene! (Disambiguate *"Happywan"* / *"Happywan 3"*.)
5. **`ltx_2_5_shot_edit` (KEYFRAME PROPAGATION — ≤241 f / ≤10 s, 20–30 fps, ≤1920×1080, 1–10 locked PNGs ≤14.5 MB within 1% aspect; OMIT `aspect_ratio`/`resolution`/`duration`):** Sharpest native 1080p or ≤720p zoom-crop propagation on stable shots, text, and props. Single guide must be at `0s`; 2+ visible guides for reveals. Never invent `effect_strength`.
6. **`muse_video_2` (DUAL-MODE — V2V When Live in Schema, OR Still Reconstruction Today):**
   - **V2V (`muse_v2v: true`, 4–30 s, 720p/1080p, ≤20 image refs `@Image1..@Image20`):** Check YOUR OWN live `video_create_edit` schema description FIRST! If V2V / `reference_video_urls` is supported, run `muse_video_2` V2V + `M dual-finish` immediately! If not yet live, inform user in one line and pick a live V2V model or Reconstruction below.
   - **Still Reconstruction (`operation: "rebuild"`, 4–30 s, 720p, audio always on):** 1 `first_frame_url` (OMIT `aspect_ratio`) OR 1–20 ordered `reference_image_urls` (SET `aspect_ratio`); never splice as source-locked. (Disambiguate *"muse image 2"*.)
7. **`wan_3_0_prime` & `wan_3_0` (SHORT-CLIP V2V — 1–15 s source, source + output ≤30 s, 480p/720p/1080p, ≤10 image refs):** Best native 1080p for short 1–4 s shots, hands, and faces.
8. **Specialized Video Tools:** `ltx_2_5_compositing` (rough 2D/3D/Blender neural blend ≤720p, ≤20 s, 20–60 fps, NO prompt/aspect/res/duration), `ltx_2_3_retake`, `ltx_2_3_extend`, `ltx_2_5_reframe`, `gemini-omni-1.2-flash` (STRICTLY 16:9/9:16 **global** relight/restyle ONLY; OMIT `aspect_ratio` on V2V), `kling_4.5` (opt-in T2V/I2V 3–45 s), `flux_3_max` (opt-in T2V/I2V 5–20 s).
- **ALWAYS set `generate_audio: false` on visual source edits.**
- **HARD BAN (NEVER offer in Gate 1):** Older models (`seedance_2_0*`, `gemini-omni-flash-preview`, `gemini-omni-1.1-flash`, `happy_horse_1_1`, `grok-imagine-video-1.5`) unless user explicitly names one; AND reference-only non-V2V models (`minimax_h3`, `minimax_h3_max`, `manto_h3`, `kling_4.0`, `magi_2`).

### Latest Image, Upscale, Extraction, 3D, Motion-Graphics & Audio Tools
- **Latest Image Models (Present ONLY These!):** `nano-banana-3` (**DEFAULT** — 1K/2K/4K, ≤14 refs, NO `quality`); `seedream-5-5` (1K/2K/4K, ≤10 refs, NO `quality`); `openai-gpt-image-2.6-sunburst` & `openai-gpt-image-2.6-flare` (1K/2K/4K, `low`/`mid`/`high` `quality`, `4:5`/`2:1`); `ideogram-v4.6` (1K/2K/4K, `low`/`mid`/`high` `quality`, ≤5 refs); `kling-image-4.0` (2K/4K, ≤10 refs, NO `quality`); `minimax-h3-image` (1K/2K/4K, ≤14 refs, NO `quality`); `muse-image-2` (1K/2K, ≤10 refs, NO `quality`). **NEVER offer old image models:** `nano-banana-2*`, `nano-banana-pro`, `seedream-5-0-*`, `seedream-5-lite`, `openai-gpt-image-2`, `openai-gpt-image-2.5-*`, `ideogram-v4.5`, `grok-imagine-image-2.0`.
- **Upscalers:** Video: `topaz_proteus_video_upscale` (**DEFAULT**), `seedvr2_video_upscale` (>60 fps), `topaz_video_upscale` (>2560×1440 input), `topaz_astra_2_video_upscale`. **BANNED:** `byteplus_video_upscale_standard`. Image: `seedvr2_image_upscale`, `clarity_image_upscale`.
- **`media_extract`:** `segmentation` (SAM 3.1, 1–3 word noun), `alpha` (**≤1080p**, continuous grayscale + ProRes 4444 — never binarize!), `depth` (`VDA-Large`), `pose` (separate non-overlapping subjects only), `hdr` (10-bit HEVC + 16-bit EXR), `audio_separation` (48 kHz voice + background WAVs).
- **Dynamic Manto Superpowers:** **`HyperFrames CLI`** (`/opt/guides/hyperframes.md`, `gpu` for WebGL/Three.js — animated text, lower-thirds, HUDs, karaoke captions, alpha overlays); **`Blender`** (`/opt/guides/blender.md`, `compute: "gpu"` — 3D objects/physics → `ltx_2_5_compositing`); **`world_views`** (3D-consistent multi-angle sets paired with 2K plate); **`preset_search`** (craft framing/lighting/camera snippets); **`lipsync`** (`identify_faces` → `sync-3`), **`audio_create_edit`**, **`voice_clone`**, **`music_create`**, **`sfx_create`**; **`@org` Brand Kit** (`state cat scope='@org' path='/brands'` & `/assets`) & **`web(view="brand"|"screen")`**.

---

## 5. All 4 Mandatory User Approval Gates

- **Gate 1 (before ANY paid work):** post ONE fenced `csv` read from state (`Shot,Target,Change,Preserve,Hard moments,Delivery mode,Tradeoff,Generation,Engine,Duration,Aspect,Audio,Estimate`), then ONE bundled `AskUserQuestion` (up to 4 independent questions, recommended option first with `(Recommended)`):
  1. **Delivery mode:** `Both Normal + Pixel-Locked (Recommended)` (one take, no extra video credits) · `Normal only` (the model's whole frame: most natural light and reflections, but the rest of the picture is redrawn slightly) · `Pixel-Locked only` (everything outside the edit is the original, sample for sample; the edit must stay local) · `Decide by shot`.
  2. **Generation level:** `Code only` (`code_only`: linear-light `layers`, deterministic local effects or HyperFrames) · `No generated video` (`no_video`: a generated still is allowed) · `Allow video editing` (`generate`, pilot shot first on multi-shot work).
  3. **Model and specs:** only the relevant latest models from Section 4, plus `duration`, `aspect_ratio`, `generate_audio` (and `--keep-10bit` or `--tone-map` when intake says `hdr_choice_required: true`).
  4. **Only when needed:** an unclear target, cast tag, brand, or a shorthand model name.
  Quote with live `credits(op="estimate")` including one retry and sandbox time.
- **Gate 2 (before video spend):** show the lead shot's locked `peak` still, or 1–3 code-only preview frames, as a fenced `csv` (`Shot,What it shows,Image`) plus `AskUserQuestion`. Only then chain shots `2..N` or call `video_create_edit`.
- **Gate 3 (dual-variant Manto Artifact review):** publish every video review with `artifact` (`page: "artifact/studio.html"`, `data: "artifact/data.json"` from `M catalog`: split slider, one-click Normal ↔ Pixel-Locked on the same frame, amplified difference, frame stepping, notes) plus a fenced `csv` (`Clip,What it shows,Length,Video`). Read returned marks with `view_document`, run `M retakes`, redo ONLY flagged shots.
- **Gate 4 (targeted recovery):** when a real visible flaw remains, run at most 2 free local repairs from Section 9, show the picture, and ask with `AskUserQuestion` before any new spend. Never drop a promised lock silently.

---

## 6. Seven Size, Aspect-Ratio & Multi-Frame / Multi-Shot Consistency Locks

1. **Inherit Exact `@Image1` Aspect:** Pass the unmodified source anchor as `image_urls[0]` (`@Image1`) and **OMIT `aspect_ratio`** on `image_create_edit`.
2. **Pre-Pad External References (`M prep-batch --refs` / `M isolate --match-aspect <W>x<H>`):** Match `packed_dims` before feeding product/garment/prop/logo photos to `image_create_edit`.
3. **Lead-Peak → Chained Identity Lock (`P1` → `P2`):** Edit Lead Shot's clearest `peak` still FIRST (`P1`), visually verify (`view_image`, `high`), snap back with `M lock-kf --precision --auto-scope`, pass **Gate 2**, THEN chain locked `peak` as `@Image2` (`P2`) into any extra anchors or Shots `2..N` (copy ONLY identity/material/markings/outfit from `@Image2`, ZERO pose/angle/blur/lighting/background).
4. **Lean Reveal-Safe Anchors (`M prep-batch`):** 1 anchor (`peak`, or `t=0` for `ltx_2_5_shot_edit`) on stable/short shots; 2–3 anchors ONLY on reveals, rotations, or occlusion crossings.
5. **Visual-First Precision Keyframe Snapback (`M lock-kf --precision`, same solver as the video finish):**
   - **Default for every anchor and still:** `M lock-kf --precision --auto-scope --original /tmp/job/orig.png --base /tmp/job/orig.png --edited /tmp/job/raw.png --mode object --mask-out /tmp/job/k1/cum.png --zoom /tmp/job/k1/zoom.jpg --heatmap /tmp/job/k1/heat.png --output /tmp/job/k1/locked.png --report /tmp/job/k1/rep.json`. It undoes the image model's small shift, scale and exposure change, keeps the edit with its shadow and glow, and leaves every other byte of the original (`outside_max_diff: 0`). Use a new folder per attempt.
   - **Two places changed in the raw still?** Point at the right one with `--need-mask` or `--focus-mask` (native-size PNG). Keep a hand or face in front with `--protect-mask` or `--occluder-matte`.
   - **Exact permission (hard-edged LTX crops, strict still deliverables):** replace `--auto-scope` with `--edit-mask` + `--need-mask`. Nothing outside the edit mask can change. Expand it when the new shape touches its border.
   - **`--mode lighting` or `--retinex-detail`** for relights and gloss, `--mode quad` for a flat screen or label, `--mode global` when the whole picture may change.
   - **Second pass on the same instant:** `--base locked_p1.png --original orig.png --parent p1.json --prev-mask cum_p1.png`.
6. **Verified Guide Dimensions & Order:** Confirm every guide matches `packed_dims` (`<=14.5 MB`), ascending `keyframe_times`, and canonical identity lead before `video_create_edit`.
7. **Clock and size need no manual work:** `M dual-finish` conforms another length, rate or size to the master by content (never use ad-hoc `setpts` or `scale`). For a 1080p+ hero shot an approved `topaz_proteus_video_upscale` pass on a 720p take still adds real detail. On `M cut-windows`, extract `anchor_from_prev` via `M last-frame`.

---

## 7. Code-Only Layered Color, CDL Grading & Lighting (`M local-fx --mode layers`, 0 Video Credits!)

Always evaluate this FIRST when geometry and acting stay fixed! Build a versioned JSON recipe (`version: 1`, 1–32 ordered groups, relative mask paths):

```json
{
  "version": 1,
  "layers": [
    {"name": "Coat dye + CDL", "mask": "coat.npy", "preserve_glints": true,
     "ops": [{"op": "tint", "color": "#176C69", "reference_l": 0.48}, {"op": "lift_gamma_gain", "lift": [0.0, 0.0, 0.0], "gamma": [1.0, 1.0, 1.0], "gain": [1.05, 1.0, 1.0]}]},
    {"name": "Warm lamp + glow", "mask": "lamp.npy", "opacity": 0.75,
     "ops": [{"op": "temperature", "warmth": 0.35, "tint": 0.0}, {"op": "bloom", "threshold": 0.68, "radius": 18.0, "intensity": 0.55, "color": "#FFE4B5"}]}
  ]
}
```

- **All 12 Linear-Light Operators:** `tint` (`color`, opt `amount`, fixed `reference_l`), `hue` (`degrees` ±720, opt `chroma` 0–2 — preserves source color transitions!), `exposure` (`ev` ±8), `shadow` (`ev` 0–8), `balance` (`gains` [r,g,b]), `contrast` (`amount`, `pivot`), `saturation` (`amount`), `filter` (`color`, `amount`), `light` (`color`, `ev`, `strength`, `add`, paired `position`+`radius`, opt `direction` with registered `normals` RGB), **`lift_gamma_gain`** (CDL `lift`±0.5, `gamma` 0.2–4, `gain` 0–4 — HDR-safe!), **`temperature`** (`warmth`±1, `tint`±1 — luminance-preserving white balance!), and **`bloom`** (`threshold` 0.05–1, `radius` 1–96 px, `intensity` 0–2.5, `color` — scoped highlight glow!).
- **Group Controls:** `mask` OR `whole: true` (Normal + `--whole` only), `holdout`, `plate`, `span: [start, stop]`, `opacity` (keyable), `stabilize`, `range`, `chroma_range`, `hue_key`, `preserve_glints`, `edge_chroma_px` (2–10 on single opaque `hue` group), and `--chroma-margin` on strict renders. HDR allows `exposure`, `shadow`, `contrast`, and `lift_gamma_gain`.
- **Fast Local Render:** `M local-fx --mode layers --source /tmp/job/s1.mp4 --recipe /tmp/job/grade.json --scope-mask /tmp/job/scope.npy --need-mask /tmp/job/need.npy [--protect-mask /tmp/job/hands.npy] --strict --archival --out-dir /tmp/job/out_s1` (copy 1–3 preview frames to `./` for Gate 2 before full render!). Single-frame still: pass `--recipe` to `M lock-kf --precision`!

---

## 8. Viggle Remake Mode (All 5 Capabilities Built In)

1. **Canonical Cast Sheets + Unique Visible Tags (`<run>/cast/<id>`):** One 2×2 `P_CAST` sheet (`nano-banana-3` 2K) per recurring actor; tag every actor by ONE permanent visible attribute identically across every prompt.
2. **Staged Multi-Person Painting + `M fuse-keyframes`:** Overlapping actors: paint A → lock → paint B onto A's locked base (`--parent`/`--prev-mask`). Disjoint actors: paint in parallel, lock each, merge via `M fuse-keyframes --base orig.png --edits a.png b.png --masks ma.png mb.png --output fused.png` and re-lock.
3. **Long-Form Windowing (1–5 Min) + Same-Instant Join:** Parallelize cuts on the SAME engine; split unbroken >10 s (LTX) or >30 s (Seedance) takes via `M cut-windows` → `M last-frame --frame <anchor_from_prev>` → `M dual-finish` per window → `M stitch-windows --window-audits` (locked windows join without extra masks).
4. **Global Restyle / Previs Bypass:** `M finish --global-restyle` keeps 100% candidate pixels (Normal) and remuxes exact verified original audio.
5. **Versioned Shot Manifests (`<run>/versions/v<N>`):** `M splice --save-manifest versions/v1.json --archival`; single-shot retake/rollback via `--manifest versions/v1.json --edits 4=...`. Stack multi-turn edits on `delivery_lossless.mp4` (`--archival`), never web copies.

---

## 9. Connected Playbook (Exact Commands and Handoffs)

### Step 1 — Claim, analyse, intake, **Gate 1** (Sandbox 1)
1. `state ls /miracle-soumya-deepta` + `canvas_read({})` (plus the `@org` brand kit when branded). Claim `<run>` = `/miracle-soumya-deepta/<subject>-<4rand>`; save `<run>/setup/canvas` and `<run>/input`.
2. **Still jobs (Tier A):** `view_image(resolution="high")`, Gate 1, go to Step 2.3.
3. **Video:** `video_audio_analysis(detect_shots=true)` first, then `step1.sh`: bootstrap → `fetch-asset $state:/assets/<src>/url /tmp/job/raw.mp4` → `M intake --input /tmp/job/raw.mp4 --cut-ms "<start_ms,...>" --normalize auto --out-dir /tmp/job/intake` → `cp /tmp/job/intake/{cuts_check.jpg,scouts_grid.jpg,intake.json} ./`. Look at both pictures. `intake.json["engine_compatibility"]` lists which models accept each shot.
4. Quote and run **Gate 1**.

### Step 2 — Shots, one precise anchor, **Gate 2** (Sandbox 1, same script family)
1. **Code-only (Tier B):** `M regions` / `M regions --from-target` / `M track --native` for masks, 1–3 preview frames to `./`, **Gate 2**, then `M local-fx --mode layers --strict --archival`. Skip Step 3.
2. **Generated (Tiers C/D):** `M prep-batch --source /tmp/job/intake/master.mp4 --meta /tmp/job/intake/meta.json --shots <list> --mode <full-frame|window> [--masks K=...] [--protects K=...] [--refs ...] --n-anchors <1..3> --out-dir /tmp/job/prep` → `present` only `sK_roi.mp4`, the chosen `sK_roi_*.png` and isolated references in `raw_group`. For window crops or several shots also save `job_state.tar`. Then `op=stop`.
3. Generate the lead `peak` still first (`image_create_edit`, `@Image1` = the untouched frame, no `aspect_ratio`, prompt `P1`). Look at it (`view_image`, `high`). If it looks right, lock it: `M lock-kf --precision --auto-scope ...` (Section 6, lock 5), look at `zoom.jpg`, present `locked_peak.png`, pass **Gate 2**, and only then chain it as `@Image2` (`P2`) into other anchors or shots.

### Step 3 — Pilot shot, then the rest
1. **One response:** `video_create_edit` (`reference_video_urls: ["$state:/assets/<s1_roi>/url"]`, `reference_image_urls: ["$state:/assets/<locked_peak>/url", ...]`, `generate_audio: false`, the exact approved model, `save_to`) and, when it helps, the matte:
   - **No matte** for one clear object in an otherwise unchanged picture. The engine measures the edit from the take itself.
   - **Target matte** (`segmentation`, `output: "matte"`, a 1–3 word noun, on the exact shot file) when the target is small, something large crosses it, several things move, or the take also redrew faces or background.
   - **Protect matte** only when the model redrew a hand, face or hair that passes in front of the edit and it no longer matches. A hard SAM matte is fine, the soft edge is rebuilt from the picture.
2. Check the pilot for look, original gesture and timing. If motion drifted, stop and fix that ONE shot. Then run the remaining shots IN PARALLEL on the SAME model.
3. Optional: `upscale(topaz_proteus_video_upscale)` for a 720p take on a 1080p+ hero shot. Without it the engine enlarges, sharpens and regrains the take to match the master.

### Step 4 — Finish both, look, assemble, **Gate 3** (Sandbox 2)
1. `step4.sh`: bootstrap → `fetch-asset` the shot, the take and any mattes (or restore `job_state.tar`) →
   `M dual-finish --source /tmp/job/s1.mp4 --candidate /tmp/job/gen_s1.mp4 [--roi-meta /tmp/job/prep/s1/s1_roi_meta.json] [--target-mask /tmp/job/t.mp4] [--protect-mask /tmp/job/p.mp4] --model <name> --id s01 --label "Shot 1" --revision v1 --out-dir /tmp/job/dual_s1`
   `--source` is the native shot (`prep/sK/sK.mp4`, or the full-frame clip you sent). The report prints `status`, `look_at`, `seam`, `edit_carried`, `healed_spans`, `exact_audio_match`.
2. Copy `closeups.jpg` to `./` and look. If only the locked result needs work, rerun with ONE of these (no generation, new `--out-dir`):

| What you see in Pixel-Locked | Control |
|---|---|
| An unrelated area came from the take (`analysis.wide_drift: true` is a clue) | add `--target-mask`; or `--margin-px 14`, `--max-grow 80`; or an exact `--scope-mask` |
| The new object, shadow or glow is cut at a border | `--max-grow 320` (master pixels) |
| A mirror or floor still shows the old object | `--mirror-reach`, or `--effect-mask` on that surface |
| A hand or face in front looks redrawn | `--protect-mask` |
| A faint recolour was partly missed | `--change-threshold 8` |
| A tint or brightness flip survives in some frames | flips are repaired by themselves; name a stubborn range with `--mend 193-204` (inclusive frames) |
| Burned-in letters over the edit are damaged | `--preserve-text --caption-band 0.62,0.96` |
| Action runs early or late | automatic; `--timing uniform` stretches, `--timing exact` keeps frame numbers |
| The take's own grade or grain is wanted | `--no-grade`, `--no-texture` |
| A ticket is bound to the older controls | `--classic` (two-pass route with `M heal-frames --from-audit`) |

3. **Assembly.** One shot: `dual_s1/clips.json` and `dual_s1/proxies.json` are ready. Several shots: write `/tmp/job/dual_shots.json` (`{"1": "/tmp/job/dual_s1/dual_report.json", ...}`) → `M assemble-both --source /tmp/job/intake/master.mp4 --meta /tmp/job/intake/meta.json --shots-json /tmp/job/dual_shots.json --revision v1 --label "<Subject>" --out-dir /tmp/job/final`, which writes the same two files in `final/` (a held shot yields a clearly named `--diagnostic` cut instead of nothing).
4. **Studio.** Copy the MP4s named in `proxies.json` to `./proxies/<key>.mp4`, `present` them in `raw_group`, save their handles under the same keys at `<run>/review/v1/proxies`, then one tiny run with `{path: "urls.json", assets: "$state:<run>/review/v1/proxies"}` in `files`: `M catalog --clips /tmp/job/dual_s1/clips.json --urls ./urls.json --heading "<Subject> · Normal vs Pixel-Locked" --output ./artifact/data.json`. It writes `./artifact/studio.html` and `./artifact/data.json`. Next turn: `artifact(action="publish", page="artifact/studio.html", data="artifact/data.json", title="<Subject> · Review", summary="Normal vs Pixel-Locked")` + the Gate 3 `csv`.
5. **Deliver.** `present` the approved web file(s) and the clearly named lossless master in `group`, `op=stop`, one closing `video_audio_analysis` on the delivered cut, save `<run>/versions/v1` and `<run>/out`, report real spend with `credits(op="usage")`.

---

## 10. Complete 22-Use-Case Dynamic Atlas

Apply Gate 1 choices first; model names below are eligible latest options, never automatic selection.

| # | Use Case | Dynamic Manto + Engine Route | Finisher |
|---|---|---|---|
| **1** | **Moving Objects / Animals / Reveals / Big Swaps** | `M intake` → `M prep-batch --mode full-frame` → NB3/`seedream-5-5` 2K (`P1`→`P2`, `--auto-scope`) → Pilot then Batch on `seedance_2_6` / `seedance_2_5` / `seedance_2_5_flash`+Topaz / `happywan_preview` / `wan_3_0_prime` / live-schema `muse_video_2` V2V | **`M dual-finish`** (Normal + Pixel-Locked!) |
| **2** | **Viggle Multi-Person Remake (2–10 Actors)** | `P_CAST` 2×2 sheets + Unique Tags (+ `M sketch`) → staged / `M fuse-keyframes` → `seedance_2_6` / `seedance_2_5` / `seedance_2_5_flash`+Topaz / `ltx_2_5_shot_edit` | `M dual-finish` / `M finish --mode direct` |
| **3** | **Static/Gentle Object, Wardrobe or Garment Print** | Recolor: `M local-fx --mode layers` or `tint` (0 video cr). Folding cloth print: `M local-fx --mode garment --mesh` (0 video cr). New drape ≤10 s: `M prep-batch --refs` + NB3/`seedream-5-5` + `--auto-scope` → `ltx_2_5_shot_edit` | `M local-fx` / `M dual-finish` |
| **4** | **Faraway / Tiny Target in Wide or 4K Shot** | `M prep-batch --mode window --follow --margin 112 --max-short 720 --force-ar 16:9` → NB3 2K (`--auto-scope`) → `ltx_2_5_shot_edit` 720p | `M dual-finish --roi-meta` |
| **5** | **Burned-In Subtitles / UI / Foreground Hands** | `M prep-batch --masks --protects` → NB3 2K (`--auto-scope [--occluder-matte]`) → `ltx_2_5_shot_edit` / `seedance_2_6` / `seedance_2_5` | `M dual-finish --preserve-text [--protect-mask]` |
| **6** | **Previs-to-Live-Action / Anime / Global Restyle** | `P_CAST`/`P7` → `M prep-batch --mode full-frame` → `seedance_2_6`/`seedance_2_5`/`happywan_preview`/`ltx_2_5_shot_edit` (or 16:9/9:16 `gemini-omni-1.2-flash`; opt-in `muse_video_2` rebuild!) | `M finish --global-restyle` (separate take for Muse) |
| **7** | **Long-Form (1–5 Min) & >30 s Unbroken Takes** | Parallel cut-aligned shots (same engine!) OR `M cut-windows` → `M last-frame --frame <anchor_from_prev>` → `M stitch-windows --window-audits` | `M assemble-both` + verified exact audio |
| **8** | **Glass / Transparency / Mirrors / Reflections / Shadows** | Measured glass: `M local-fx --mode glass --transmission-map --refraction` (0 video cr). Planar mirror: `--mode reflection`. Shadow: `--mode shadow`. Dynamic glass swap: `--margin-px 28..40` + `P1`/`P3` → `seedance_2_6`/`seedance_2_5`/`happywan_preview`/`seedance_2_5_flash`+Topaz → **`M dual-finish --mirror-reach`** (flips are repaired by themselves) | `M local-fx` / `M dual-finish` |
| **9** | **Object Removal (+ Shadows & Reflections)** | Planar static: NB3 `P5` + `M local-fx --mode cleanplate` (0 video cr). Dynamic: clean KFs → `seedance_2_6` / `seedance_2_5` / `ltx_2_5_shot_edit` | `M local-fx` / `M dual-finish` |
| **10** | **Move / Drag / Relocate 2D Object** | Level-2 `M sketch` dashed-circle+arrow (`P_SKETCH`) OR SAM + `P5` rough paste ≤720p → `ltx_2_5_compositing` (NO prompt!) | `M finish --mode direct` / `--mode window` |
| **11** | **Exact In-Scene Text / Logos / Curved Packaging / Localize** | Planar: `M sketch --coords-out` + RGBA + `M local-fx --mode decal --track-quad` (0 video cr). Curved/packaging: NB3 (`P_WRAP`) or `ideogram-v4.6` (`P4`) + `--auto-scope` → `ltx_2_5_shot_edit` | `M local-fx` / `M dual-finish` |
| **12** | **Target `#RRGGBB` Matte / Practical Light / Glow / Relight** | Code-only `M local-fx --mode layers` (`tint`/`hue`/`lift_gamma_gain`/`temperature`/`bloom`/`light`, 0 video cr) FIRST! Glossy/practical change: NB3 `P_LIGHT` + `--auto-scope --mode lighting` → `ltx_2_5_shot_edit`/`seedance_2_5` (or 16:9/9:16 `gemini-omni-1.2-flash` + `relight-gloss`) | `M local-fx --mode layers` / `M finish [--retinex-detail]` |
| **13** | **Background Replace / Set Extension** | `media_extract(alpha)` (**≤1080p**) + NB3 `P6` (or `world_views` consistent plate!) → `M local-fx --mode bg --old-bg --new-bg --wrap 0.16` (0 video cr, continuous float32 alpha; opt ≤720p `ltx_2_5_compositing`) | Continuous float32 alpha |
| **14** | **Standalone Precision Still Edit (Tier A)** | Code-only `M lock-kf --precision --recipe` (0 cr) OR `nano-banana-3` / `seedream-5-5` / `openai-gpt-image-2.6-sunburst` / `ideogram-v4.6` → `M lock-kf --precision --auto-scope` (or `--edit-mask` if strict lock) | Native PNG + `zoom.jpg` |
| **15** | **HDR / 10-Bit Cinema Grading & Mastering** | `M intake --normalize keep-10bit` (`libx265`) + HDR-safe `layers` (`exposure`/`shadow`/`contrast`/`lift_gamma_gain`) OR `media_extract(hdr)` (10-bit HEVC + 16-bit EXR) + verified SDR sibling | 10-bit master + SDR viewing sibling |
| **16** | **Animated Text, Lower-Thirds, HUDs & Burn-In Subtitles** | Read `/opt/guides/hyperframes.md` → build HTML/GSAP/Three.js overlay in sandbox (`gpu` if WebGL) → render alpha/overlay → composite cleanly over master preserving exact audio! | Deterministic crisp overlay + exact audio |
| **17** | **3D CG Object / Product / Physics Insert** | Read `/opt/guides/blender.md` → render camera-matched 3D pass on `compute: "gpu"` → rough composite ≤720p → `ltx_2_5_compositing` (NO prompt!) → `M dual-finish` | Neural shadow/light integration + exact audio |
| **18** | **Consistent Multi-Angle Set / Camera Coverage** | `world_views` on clean location still for 3D-consistent camera angles + 2K plate for texture/light + `preset_search` craft framing | Geometrically locked multi-angle set |
| **19** | **Voice Dubbing, Lip-Sync, Music & SFX Redesign** | `media_extract(audio_separation)` + `voice_clone` / `audio_create_edit` / `seed_audio_1_5` (video dubbing) + `music_create` + `sfx_create` + `lipsync(identify_faces → sync-3)` + `M mux-stems` | Preserves untouched M&E stems & sync |
| **20** | **Redo Ending, Extend Clip, Zero-Crop Reframe** | `ltx_2_3_retake` (2–20 s end redo) · `ltx_2_3_extend` (2–20 s start/end extend) · `ltx_2_5_reframe` (16:9↔9:16↔1:1 zero-crop outpaint ≤60 s) | Re-probe new timeline & verify audio |
| **21** | **Brand-Safe Commercial / Product / Ad Precision** | Read `@org` Brand Kit (`/brands` & `/assets`) or `web(view="brand"|"screen")` → `M isolate --match-aspect` on real product/logo → `decal` / `garment` / `P_WRAP` / `ideogram-v4.6` → `M dual-finish` | Exact logo, palette & product integrity |
| **22** | **Versioned Multi-Turn Stacked Edits & Rollback** | `M splice --manifest versions/v<N>.json` (swap only changed shots or rollback instantly). Stack overlapping edits onto `delivery_lossless.mp4` (`--archival`) — zero generational H.264 decay! | Immutable version history + exact audio |

---

## 11. One-Step Failure-Recovery Playbook

| Symptom | Cause | One fix |
|---|---|---|
| `unsupported file type 'application/x-ndjson'` | A sandbox `.jsonl` inventory link was opened. | Open only the direct picture URLs under `Uploaded files` with `view_image`. |
| File missing after a restart, or `present` fails | It was left in `/tmp`. | Copy to `./` before `present`; carry jobs over with `job_state.tar`. |
| `The target file is a colour cutout, not a matte` | `segmentation` ran with its default output. | Request it again with `output: "matte"`, or drop the matte. |
| `matte covers ... Extract it from this exact shot file` | The matte was made from another clip or the whole film. | Extract from the shot you finish. |
| `The candidate shows no coherent change` | Wrong file, or the model returned the source. | Check the take asset; if it really is unchanged, the prompt or anchor failed. |
| `Candidate aspect changed` | The model reframed the shot. | Finish with the matching crop, or ask for the source aspect again. |
| `EDIT_NOT_APPLIED` | The matte points at the wrong thing. | Rerun without the matte or with a better noun. |
| Great looking still or shot with a hint or an old-style `HOLD` | A heuristic noticed light bounce or motion. | Eyes win: accept it (`--diagnostic` lets a held shot into a review cut). |
| `Witness outside explicit permission`, mask shape error | Hand-built masks do not line up. | Use `M dual-finish` with one matte, or `M regions --from-target`. |
| Flicker or tint on a pane for some frames | The model flipped colour. | Repaired automatically in both results; else `--mend A-B`. Never regenerate for it. |
| Pilot lost gestures or motion | The prompt over-constrained the pose or the model drifts. | Stop before shots `2..N`; tighten `PRESERVE` in `P3` or switch model with the user's yes. |
| `muse_video_2` answers `does not support video-to-video` | V2V is not live in this session's schema. | Check the live schema first; use another V2V model or `operation: rebuild`. |
| `MIXED_ENGINES` in assembly | Shots of one scene used different models. | Keep one engine, or pass `--allow-mixed-engines` after approval. |
| Sandbox closed in the middle | Idle limit or credits. | Start `step.sh` again: bootstrap, `fetch-asset`, continue. Nothing paid is lost. |

---

## 12. Precision Prompting Discipline (6 Locks) & All 14 Prompt Templates

**Six Hard Locks:** (1) Natural photographer's English (60–160 words); avoid ornamental buzzwords (`photorealistic`, `hyperrealistic`, `cinematic`, `8k`, `4k`, `masterpiece`, `stunning`, `flawless`, `award-winning`, `unreal engine`). (2) Positive framing; ban opposite-state negations (`"lit-off"`, `"un-glowing"`, `"not lit"`, `"no white background"`). (3) Photometric `#RRGGBB` anchoring: true albedo + local highlight/shadow hexes anchored to a nearby neutral surface (`M sketch`). (4) Anti-Auto-Exposure Lock on light-off/dimming: list remaining active light sources & lock camera exposure/WB to `@Image1`. (5) Sync reflections in mirrors/windows/glass/chrome/water; keep visible faces/hair/skin unchanged without inventing `pores`/`freckles`/`fine lines`. (6) RGBA Taboo Guard (`P_OCC`): never write `"checkerboard"`, `"white/black/gray/solid background"`, `"floor"`, `"plinth"`; write `"No cast shadow."` + `"keep exact original position and size"`. End every `image_create_edit` edit prompt with a Keep Clause + `make surgical edits`.

- **P_CAST (4-View Turnaround → `<run>/cast/<id>`):** `Create a clean 2x2 canonical character turnaround sheet (front, three-quarter left, three-quarter right, back) of <exact character, face, hair, outfit, colours, accessories> on a flat neutral mid-grey studio background with soft even studio lighting, 100% consistent across all four views; no text or labels.`
- **P1 (Lead Peak — Level 1, Opt Ref `@Image2`):** `@Image1 is the exact unmodified film frame. [Opt: @Image2 supplies ONLY the replacement design, material, and #RRGGBB colors; take zero foreign face, pose, light, or background.] Replace only <target / unique-attribute actor> in @Image1 in the exact same position, pose, scale, and perspective with <replacement, true albedo, #RRGGBB highlight to #RRGGBB shadow matching nearby surfaces>. Match @Image1's light direction, grounded contact shadows, color bounce, <visible mirror/window/glass reflection>, depth of field, and film grain. Keep every other person, visible face, hand, occluder, subtitle, architecture, lighting state, and camera angle identical to @Image1; add nothing new; make surgical edits.`
- **P2 (Chained Multi-Anchor/Shot — `@Image2` = Approved Locked Lead Still, Opt `@Image3` = Cast/Ref):** `@Image1 is the exact unmodified film frame for this moment. @Image2 is our approved hero still: take ONLY replacement identity, colours, material, anatomy, markings, and outfit from @Image2 [and @Image3]; take ZERO angle, pose, blur, light, or background. Replace only <target / unique-attribute actor> in @Image1 matching @Image1's exact pose, perspective, motion blur, depth of field, light, shadows, reflections, and occlusion; keep everything else identical; make surgical edits.`
- **P3 (Moving/Full-Shot V2V):** `PRESERVE @Video1 exact camera motion, timing, lighting, background, unrelated people, gestures, and props in every frame. CHANGE ONLY <target / unique-attribute actor> into the replacement shown in @Image1[, @Image2, @Image3, @Image4] through every visible interval (keeping it absent when genuinely occluded), preserving pose, scale, motion, depth of field, foreground occlusion, moving shadows, and glossy reflections. NEGATIVE: no original remnants, no reveal morphing, no snap-back, no altered gestures or timing.`
- **P4 (Curved/Planar Text — `ideogram-v4.6`):** `@Image1 is exact film frame. Remove only existing text/graphic on <surface> and replace with crisp <#RRGGBB> lettering reading "<EXACT TEXT>" matching perspective, curvature, shadows, and wear. Keep everything else identical; make surgical edits.`
- **P5 (NB3 Amodal Clean Plate):** `@Image1 is exact film frame. Completely remove ONLY <target> and its cast shadow/reflection, reconstructing hidden <surface/text> behind it while keeping everything else identical; make surgical edits.`
- **P6 (Empty Background Plate):** `@Image1 sets exact camera height, lens, horizon, and light direction. Replace the entire background with <new environment> and remove all foreground subjects cleanly, matching @Image1's blur, color temperature, and grain; make surgical edits.`
- **P7 (Scene Relight / Restyle Keyframe):** `@Image1 is exact source frame. Transform @Image1 to <target lighting/live-action/anime> keeping every subject's exact position, pose, framing, and composition aligned with @Image1; make surgical edits.`
- **P8 (`ltx_2_5_shot_edit`):** `<Replace/Remove/Recolour/Relight/Restyle> only <target / unique-attribute actor(s)> with <change in locked keyframes>, preserving camera motion, timing, shallow-DOF bokeh, moving shadows, glossy reflections, and foreground occlusion while keeping everything else unchanged.`
- **P_SKETCH (Level-2 Sketch `@Image2`):** `@Image1 is the exact unmodified film frame. @Image2 marks ONLY targets with colored marks — <dashed blue circle moves where blue arrow points / red circle replaced>; remove all marks and copy zero ink. [Opt: @Image3 supplies ONLY replacement design.] Execute the exact <move/swap/removal> in @Image1 matching marked position and perspective scale, reconstructing the old surface if moved, under @Image1's local light (#RRGGBB highlight/#RRGGBB shadow), grounded shadows, occlusion, and matching reflections. Keep everything else identical to @Image1; add nothing new; make surgical edits.`
- **P_OCC (RGBA Occluder/Cutout — `nano-banana-3`, `1K` solid / `2K` hair):** `@Image1 is the exact unmodified film frame. Extract ONLY <exact foreground occluder(s)> isolated on a transparent background. Keep space inside handles/openings transparent. No cast shadow. Keep exact original canvas position, tilt, lighting, and size from @Image1 — do not crop, enlarge, shift, or re-center. Crisp edges, zero glow, zero halo. Add nothing new; make surgical edits.`
- **P_MASK (Level-3 `1K` Binary Mask on `nano-banana-3` + Edit):** `(i) Mask: @Image1 is exact base. Output crisp B&W silhouette mask at exact position/size/aspect: solid white (#FFFFFF) covering ONLY <target> plus cast shadow/reflection with small margin; solid black (#000000) elsewhere; zero text/gray/shift; make surgical edits. (ii) Edit [base @Image1, mask @Image2, opt ref @Image3]: Replace ONLY white region of @Image1 with <replacement matching @Image3 and @Image1's light, shadows, grain>. Keep every black pixel identical; make surgical edits.`
- **P_LIGHT (Practical Light Off/On/Dim/Color — Anti-Auto-Exposure):** `@Image1 is the exact unmodified film frame. Change ONLY <exact light source> so it is <POSITIVE STATE: completely switched off and dark in ambient shadow (#RRGGBB shade/#RRGGBB wall) OR glowing #RRGGBB>. <If OFF/dim: Lit only by remaining active sources (<list>); lock camera exposure and white balance strictly to @Image1 and do not brighten the room.> Render inverse-square falloff, shadow boundaries behind blockers, updated speculars, and matching window/mirror reflections. Keep everything else identical to @Image1; add nothing new; make surgical edits.`
- **P_WRAP (3D Curved Packaging / Font Match / Localization — `nano-banana-3`):** `@Image1 is the exact unmodified film frame. [Wrap: Wrap flat label from @Image2 cleanly around <package> in <finish> #RRGGBB ink along curved/creased perspective under reflections keeping rims/cap/shadows intact.] [Font/Localize: Replace ONLY text on <surface> using exact strings "<OLD>"->"<NEW>" matching <@Image2 typeface/original font>, #RRGGBB color, alignment, perspective.] Keep everything else identical to @Image1; add nothing new; make surgical edits.`

---

## 13. State Layout

Everything lives under `<run>` = `/miracle-soumya-deepta/<subject>-<4rand>` (object-keyed; media as `$state:/assets/<id>/url`, `save_to` on every generation; job media and links never go to Git):
- `<run>/about` (title, version, tier, status) · `<run>/input/{request, clip, references, answers/{preservation, generation}}`
- `<run>/setup/{release, canvas, image_model, brand}` · `<run>/source/{analysis, shot_map, metadata}`
- `<run>/brief/<shot>` · `<run>/route/<shot>` · `<run>/estimate/<shot>` · `<run>/cast/<id>`
- `<run>/layers/<shot>/recipe` · `<run>/locks/<shot>` · `<run>/work/<shot>/anchors/<frame>/<pass>`
- `<run>/work/<shot>/<take>/{shot, video, matte, protect, dual_report}` · `<run>/qa/<shot>/<take>` · `<run>/repairs/<shot>/<attempt>`
- `<run>/review/<version>/{proxies, publications, feedback}` · `<run>/versions/<version>` (both `normal` and `locked` masters + manifests) · `<run>/out`
