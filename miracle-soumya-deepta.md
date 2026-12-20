# miracle-soumya-deepta

Miracle Edit 26.0 (Final Master Edition) · Dynamic, End-to-End Manto Creative Editing Command connecting EVERY Manto native tool (`video_audio_analysis`, `canvas_read`, `credits`, `AskUserQuestion`, `preset_search`, `world_views`, `media_extract`, `image_create_edit`, `video_create_edit`, `upscale`, `lipsync`, `audio_create_edit`, `voice_clone`, `music_create`, `sfx_create`, `view_image`, `view_document`, `artifact`, `state`, and `sandbox` running our verified 31-command GitHub engine + `HyperFrames CLI` + `Blender GPU`). Auto-scales across 4 complexity tiers, covers all 22 editing use cases, delivers **BOTH Normal AND exact `0/255` Pixel-Locked results** from one generated take at zero extra video credits, uses **visual-first QC** (eyes beat rigid metric alarms), and shows ONLY the latest Manto models.

GITHUB_URL: AUTO

GIT_COMMIT: AUTO

MANIFEST_SHA256: 29c92ad01b5275b2a5dab770edd5e42ad7b333c9d7bcb32919c345347a04585e

---

## 0. Exact Manto Tool & Sandbox Wiring Contract (Read First — Zero Broken Calls!)

Every Manto tool speaks a specific handle format. Follow these exact connections so data flows cleanly between Manto tools and the sandbox on the first try:

1. **How Manto Assets Enter the Sandbox (`$state:/assets/<id>/url` → `fetch-asset`):**
   - EVERY `sandbox(op="run")` call sends ONE bash script in `files: [{path: "step.sh", content: "..."}]` with `command: "bash step.sh"` (never multiline inline commands, never shell heredocs!).
   - Inside `step.sh`, download every needed Manto asset using its literal `$state:/assets/<id>/url` handle (NEVER build `$state:` paths from shell variables!):
     `fetch-asset $state:/assets/<id>/url /tmp/job/raw.mp4`
   - To pass a State map of asset pointers (e.g. comparison proxy IDs for `M catalog` / `M sheet`) into the sandbox, put `{path: "urls.json", assets: "$state:<run>/review/v1/proxies"}` in `files` — Manto resolves every pointer to its real HTTPS URL inside `./urls.json`!
2. **Where Files Live Inside the Sandbox (`/tmp/engine`, `/tmp/job`, and the sandbox working directory (`./`)):**
   - Clone the GitHub engine into **`/tmp/engine`** (never `./engine` — keeps those 73 repo files out of the sandbox working directory (`./`)'s upload inventory!).
   - Keep working intermediates in **`/tmp/job/`** while a sandbox runs.
   - Copy into **`./`** ONLY the exact files you need right now:
     - **1–3 small QC JPGs to inspect (`cuts_check.jpg`, `scouts_grid.jpg`, `zoom.jpg`, `dual_triage.jpg`):** copy into `./` (do NOT list in `present`), then call `view_image` on their direct image URL shown under `Uploaded files`! **NEVER call `web(action="fetch")` or `view_document` on a `.jsonl` inventory URL (`application/x-ndjson` is unsupported and ALWAYS fails!).**
     - **Files needed by another Manto tool (`image_create_edit`, `video_create_edit`, `media_extract`, `upscale`, `lipsync`):** copy into `./` and list in `present: [{path: "s1_roi.mp4"}]` with `group: "$state:<run>/setup/canvas/raw_group"` (intermediates) or `group: "$state:<run>/setup/canvas/group"` (final approved deliverables). Manto returns `asset_id:<id>` — pass `$state:/assets/<id>/url` directly to the next tool!
     - **Files for `artifact(action="publish")`:** write `./artifact/studio.html` and `./artifact/data.json` (must live under the sandbox working directory (`./`)!), then in the NEXT turn call `artifact(action="publish", page="artifact/studio.html", data="artifact/data.json", title="...", summary="...")`!
     - **Files to carry into Sandbox 2 (`op=save` / `op=fetch` ONLY saves paths under the sandbox working directory (`./`)!):** before stopping Sandbox 1, archive `/tmp/job` cleanly with **`tar -cf ./job_state.tar -C /tmp job`**, call `sandbox(op="save", project="<run_slug>", files=["job_state.tar"])`, then call `sandbox(op="stop")`! In Sandbox 2, call `sandbox(op="fetch", source={"project": "<run_slug>"})` and unpack with **`tar -xf ./job_state.tar -C /tmp`**!
3. **End-to-End Tool Chain Map (How Every Manto Tool Plugs Together):**
   - `video_audio_analysis(video_audio_url="$state:/assets/<src>/url", detect_shots=true)` → exact `start_ms` cuts → `M intake --cut-ms "<ms,...>"` (also returns `engine_compatibility` per shot!)
   - `canvas_read({})` → existing boards/rows → `<run>/setup/canvas` (`placement_kind`, `group`, `raw_group`)
   - `state cat scope='@org' path='/brands'` & `/assets` → brand logos (`$state:@org/assets/<id>/url`), palettes & fonts (when branded)
   - `credits(op="estimate", steps=[...])` → real Gate 1 cost quote (never guessed)
   - `AskUserQuestion` (solo turn, up to 4 independent questions) → Gates 1, 2, 3, 4
   - `media_extract(source_url="$state:/assets/<shot>/url", model="segmentation"|"alpha"|"depth"|"audio_separation")` → `$state:/assets/<mask>/url` → `fetch-asset` → `M prep-batch --masks 1=...` (or 1-command `M dual-finish --target-mask ...`!)
   - `preset_search(query=..., categories=[...])` (round BEFORE generation) → verbatim craft wording in prompts
   - `world_views(source_image_url="$state:/assets/<plate>/url", ...)` → 3D-consistent camera plates → `image_create_edit`
   - `image_create_edit(model_name="<latest>", image_urls=["$state:/assets/<orig_frame>/url", ...], save_to=...)` (OMIT `aspect_ratio`!) → `view_image` visual check → fast `M lock-kf --precision --auto-scope` (with pre-envelope tone matching!) → `$state:/assets/<anchor>/url`
   - `video_create_edit(model_name="<latest>", reference_video_urls=["$state:/assets/<roi>/url"], reference_image_urls=["$state:/assets/<anchor>/url", ...], generate_audio=false, save_to=...)` → automatic analysis + sampled frames → `$state:/assets/<gen>/url`
   - `upscale(type="video", model="topaz_proteus_video_upscale", video_url="$state:/assets/<gen>/url", target_resolution=...)` (only when candidate < master resolution) → `$state:/assets/<up>/url`
   - `lipsync(operation="identify_faces", video_url=...)` → `lipsync(operation="generate", model_name="sync-3", active_speaker_detection=..., audio_url=...)`
   - `audio_create_edit` / `voice_clone` / `music_create` / `sfx_create` → `video_audio_analysis` verify → `M mux-stems`
   - `sandbox` (`M dual-finish` + `M assemble-both` + `M catalog`, OR `HyperFrames CLI`, OR `Blender GPU`) → `present` proxies to `raw_group` → `artifact(action="publish")` → final `present` deliverables to `<run>/setup/canvas` → `video_audio_analysis` final check → `sandbox(op="stop")`!

---

## 1. Visual-First QC Philosophy (EYES BEAT AUTOMATED METRICS — ZERO WASTED RERUNS!)

1. **Automated Metrics Are Diagnostic Hints, NEVER Automatic Veto Gates:** Engine reports (`audit.json`, `lock-kf`, `SEAM_DISAGREEMENT`, `INSPECT_TEMPORAL_SPIKE`, `LOW_CONTROL_STRUCTURE`, `WIDESPREAD_DRIFT`, `WEB_DERIVATIVE_REVIEW`) tell you **which frames to zoom into** — NOT to discard a visually great still or video! Only repair/regenerate when YOUR OWN EYES (`view_image` / `video_audio_analysis`) confirm a real visible flaw: obvious halo/seam, warped face/hand, wrong object/color/text, visible flicker, lost gestures, jump cut, or broken audio.
2. **Fast, Forgiving Keyframe Anchors:** Inspect every generated anchor still FIRST with `view_image(resolution="high")`. If it looks visually great, **KEEP IT!** Lock via `M lock-kf --precision --auto-scope` (auto-cancels tiny NB3 exposure drift via quiet-half Lab pre-shade matching!). If `./zoom.jpg` is visually clean, ACCEPT IT even if an automated soft-bounce warning fired; if `--auto-scope` ever clips a soft reflection on a Normal video guide, pass the visually clean still directly! Default to **1 anchor** (`peak`, or `t=0` for `ltx_2_5_shot_edit`) on stable/short shots; **2–3 anchors** ONLY on major rotations, reveals, or occlusions!
3. **Fast, Practical Video QC (Always Deliver Playable Cuts!):** `M dual-finish` outputs BOTH **Normal** AND **Pixel-Locked** (plus automatic 0-credit `M heal-frames` on 1–24 frame flicker spikes — or `M heal-frames --from-audit out/audit.json`!) from ONE clip. Inspect `./dual_triage.jpg` with `view_image`. If visually clean, NEVER regenerate over a minor automated `HOLD` flag — assemble via `M assemble-both` (uses `--diagnostic` cleanly if needed), disclose any metric honestly, and let the USER inspect in the Manto Artifact Studio!
4. **Hard Audio & Engine Rules That NEVER Relax:** NEVER use ad-hoc `ffmpeg -shortest` or `setpts` to mux/splice/retime deliverables; NEVER claim "original audio unchanged" unless `audit.json`/`splice` literally printed `"exact_audio_match": true`; disclose honestly that exact `0/255` lock holds on `delivery_lossless.mp4` (~3–8/255 codec variance on `delivery_web.mp4`); run **ONE Pilot Shot first** on multi-shot edits (2+ shots) and keep ONE video model across shots of a scene!

---

## 2. Dynamic Complexity Router — 4 Adaptive Tiers

| Tier | When to Use | Fast Connected Workflow |
|---|---|---|
| **Tier A · Instant Still Precision Edit** | 1+ images (recolor, swap, remove, logo/text, relight, background replace). | Skip video `intake`/`prep-batch`. Check `@org` brand kit if branded. Pure color/light: code-only `M lock-kf --precision --recipe` (0 image cr). Otherwise edit on latest image model → visual `view_image` check → fast `--auto-scope` snapback (or `--edit-mask` if strict lock asked) → deliver (+ `review_sheet` if batch). |
| **Tier B · Zero-Video-Credit Code-Only Video** | Geometry & acting fixed: color/hex dye (`tint`/`hue`), CDL/temperature/bloom/light (`lift_gamma_gain`/`temperature`/`bloom`/`light`+`normals`/`exposure`/`shadow`), planar logo (`decal`), folding cloth print (`garment`), static removal (`cleanplate`), refractive glass/mirror (`glass`/`reflection`), soft-hair background swap (`media_extract(alpha)` ≤1080p + `bg`), or animated titles/HUDs (`HyperFrames CLI`). | `M intake` → Gate 1 (`code_only` or `no_video`) → masks (`M regions` / `M regions --from-target` / `M track --native`) → 1–3 preview frames to `./` → Gate 2 → `M local-fx --mode layers` (or local mode / HyperFrames overlay) → `M splice` → Manto Artifact review! Zero video credits! |
| **Tier C · Fast Single-Shot Video Edit** | 1-shot video (`≤30 s`) needing new geometry, animal/object swap, wardrobe drape, glass replacement, character remake, or global relight/restyle. | `M intake` → Gate 1 (confirm **Dual Normal + Pixel-Locked** + latest engine) → `M prep-batch` (**1 anchor** default, **2–3** only on reveal/occlusion) → visual-first anchor (`--auto-scope`) → Gate 2 → 1 generation on latest confirmed engine (+ Topaz if 720p→1080p+) → **`M dual-finish`** (`--target-mask` 1-command supported!) → Manto Artifact Studio (`ui/studio.html`). |
| **Tier D · Multi-Shot / Long-Form / Hybrid VFX** | 2–50+ shots, >30 s unbroken takes, Viggle multi-actor remakes, Blender 3D inserts, HyperFrames graphics, `world_views` set extensions, or multi-speaker `lipsync` + audio mix. | `M intake` (`cuts_check.jpg` + `scouts_grid.jpg` + `engine_compatibility`) → Gate 1 → **Single-Shot Pilot Gate FIRST** → parallel `M prep-batch` + parallel same-engine batch → `M dual-finish` per shot → **`M assemble-both`** → Dual-Variant Manto Artifact Studio + selective `M retakes`. |

---

## 3. Verified Engine Setup Snippet (Copy Into `step.sh` Once Per Fresh CPU Sandbox)

```sh
set -eu
REPO=$1; COMMIT=$2; LOCK=$3
case "$REPO" in https://github.com/*/*.git) ;; *) exit 2;; esac
printf '%s\n' "$COMMIT" | grep -Eq '^[0-9a-f]{40}$'
printf '%s\n' "$LOCK" | grep -Eq '^[0-9a-f]{64}$'
if [ ! -e /tmp/engine ]; then
  GIT_TERMINAL_PROMPT=0 git clone --no-checkout --no-tags -- "$REPO" /tmp/engine
  git -C /tmp/engine checkout --detach "$COMMIT"
fi
(
  cd /tmp/engine
  test "$(git remote get-url origin)" = "$REPO"
  test "$(git rev-parse HEAD)" = "$COMMIT"
  printf '%s  MANIFEST.sha256\n' "$LOCK" | sha256sum -c -
  sha256sum -c --strict --quiet MANIFEST.sha256
  python3 -I -B -S tools/verify.py --expect "$LOCK"
)
mkdir -p /tmp/job
M() { bash /tmp/engine/run.sh "$@"; }
M doctor --out-json /tmp/job/runtime.json
```

Pass the literal `GITHUB_URL`, `GIT_COMMIT`, and `MANIFEST_SHA256` above as arguments. Deep reference docs live in `/tmp/engine/docs/`: `TURBO_RECIPES.md`, `OPERATOR.md`, `LAYERS.md`, `CLI.md`, `MANTO.md`, `ROUTES.md`, `FIELD_GUIDE.md`, `METHODS.md`.

---

## 4. Latest-Models-Only Picker & Complete Manto Capability Matrix

Always quote with live `credits(op="estimate")` — never hard-code rates. Present **ONLY** these latest models in Gate 1!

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

- **Gate 1 (Before ANY Paid Work):** Post ONE fenced `csv` block read from state (`Shot,Target,Change,Preserve,Hard moments,Delivery mode,Tradeoff,Generation,Engine,Duration,Aspect,Audio,Estimate`) + ONE bundled `AskUserQuestion` (up to 4 independent questions, recommended first with `(Recommended)`):
  1. **Delivery Mode:** `Both Normal + Pixel-Locked (Recommended)` (`M dual-finish`, 0 extra video credits!) vs `Normal only` vs `Pixel-Locked only` vs `Decide by shot`.
  2. **Generation Level:** `Code only` (`code_only` — linear-light `layers`, deterministic local FX, or HyperFrames) vs `No generated video` (`no_video`) vs `Allow video editing` (`generate`, Pilot Shot 1 first on multi-shot!).
  3. **Latest Models & Specs:** Offer ONLY relevant latest models from Section 4 + confirm `duration`, `aspect_ratio`, `generate_audio` (and `--keep-10bit` vs `--tone-map` if `hdr_choice_required: true`).
  4. **Disambiguation (only when needed):** Resolve unclear target, cast tag, brand choice, or shorthand model name.
  Pair with live `credits(op="estimate")` including retry + sandbox headroom!
- **Gate 2 (Before Video Spend):** Present Lead Shot's visually verified locked `peak` still (or 1–3 code-only layer preview frames) via Manto `review_sheet` + fenced `csv` (`Shot,What it shows,Image`) + `AskUserQuestion` BEFORE chaining Shots `2..N` or calling `video_create_edit`.
- **Gate 3 (Playwright-Verified Dual-Variant Manto Artifact Review):** Publish EVERY video review via `artifact` (`page: "artifact/studio.html"`, `data: "artifact/data.json"` built by `M catalog`, with 1-click same-frame Normal ↔ Pixel-Locked switching `#swapVariant` and real 4× Difference!) + fenced `csv` (`Clip,What it shows,Length,Video`). On returned marks, read with `view_document`, run `M retakes`, and redo ONLY flagged shots.
- **Gate 4 (Targeted Recovery, Max 2 Local Tries):** Only if a real visible flaw remains after `view_image`, run at most 2 fast 0-video-credit repairs (`M heal-frames --from-audit` for 1–24 frame spikes, expanding tight scope per `expand_scope_px`, or layer tuning). Never silently drop a lock or spend unapproved credits — show visual proof and ask via `AskUserQuestion`.

---

## 6. Seven Size, Aspect-Ratio & Multi-Frame / Multi-Shot Consistency Locks

1. **Inherit Exact `@Image1` Aspect:** Pass the unmodified source anchor as `image_urls[0]` (`@Image1`) and **OMIT `aspect_ratio`** on `image_create_edit`.
2. **Pre-Pad External References (`M prep-batch --refs` / `M isolate --match-aspect <W>x<H>`):** Match `packed_dims` before feeding product/garment/prop/logo photos to `image_create_edit`.
3. **Lead-Peak → Chained Identity Lock (`P1` → `P2`):** Edit Lead Shot's clearest `peak` still FIRST (`P1`), visually verify (`view_image`, `high`), snap back with `M lock-kf --precision --auto-scope`, pass **Gate 2**, THEN chain locked `peak` as `@Image2` (`P2`) into any extra anchors or Shots `2..N` (copy ONLY identity/material/markings/outfit from `@Image2`, ZERO pose/angle/blur/lighting/background).
4. **Lean Reveal-Safe Anchors (`M prep-batch`):** 1 anchor (`peak`, or `t=0` for `ltx_2_5_shot_edit`) on stable/short shots; 2–3 anchors ONLY on reveals, rotations, or occlusion crossings.
5. **Visual-First Precision Keyframe Snapback (`M lock-kf --precision`):**
   - **Fast Zero-Box Default (ALL video anchors & Normal stills):** `M lock-kf --precision --auto-scope --original /tmp/job/orig.png --base /tmp/job/orig.png --edited /tmp/job/raw.png --mode <object|surface|lighting> [--retinex-detail] [--occluder-matte /tmp/job/occ.png] --mask-out /tmp/job/cum.png --zoom ./zoom.jpg --heatmap ./heat.png --output ./locked.png --report /tmp/job/rep.json`
   - **Strict Scoped Mode (Tier A pixel-locked still deliverables or tight LTX hard masks):** Add `--edit-mask`, `--need-mask`, `--focus-mask`, optional `--protect-mask`/`--effect-mask`. Uses harmonic boundary matching + geodesic smooth corridor + guarded 3-level Laplacian + foreground edge spill decontamination (`outside_max_diff == 0`, PNG `<=14.5 MB`). `zoom.jpg` & `heatmap.png` always write even on `HOLD`; on `SCOPE_TOO_TIGHT`, **EXPAND** scope per `expand_scope_px`!
   - **Staged Pass 2 at Same Instant:** `--base locked_p1.png --original orig.png --parent p1.json --prev-mask cum_p1.png`.
6. **Verified Guide Dimensions & Order:** Confirm every guide matches `packed_dims` (`<=14.5 MB`), ascending `keyframe_times`, and canonical identity lead before `video_create_edit`.
7. **Matched Resolution & Same-Instant Windowing:** Upscale 720p takes to match a 1080p/1440p+ master via approved `topaz_proteus_video_upscale` BEFORE `M dual-finish` / `M finish` (`--timing auto`, NEVER ad-hoc `setpts`). On `M cut-windows`, extract `anchor_from_prev` via `M last-frame`.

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

- **All 13 Linear-Light Operators:** `tint` (`color`, opt `amount`, fixed `reference_l`), `hue` (`degrees` ±720, opt `chroma` 0–2 — preserves source color transitions!), `exposure` (`ev` ±8), `shadow` (`ev` 0–8), `balance` (`gains` [r,g,b]), `contrast` (`amount`, `pivot`), `saturation` (`amount`), `filter` (`color`, `amount`), `light` (`color`, `ev`, `strength`, `add`, paired `position`+`radius`, opt `direction` with registered `normals` RGB), **`lift_gamma_gain`** (CDL `lift`±0.5, `gamma` 0.2–4, `gain` 0–4 — HDR-safe!), **`temperature`** (`warmth`±1, `tint`±1 — luminance-preserving white balance!), and **`bloom`** (`threshold` 0.05–1, `radius` 1–96 px, `intensity` 0–2.5, `color` — scoped highlight glow!).
- **Group Controls:** `mask` OR `whole: true` (Normal + `--whole` only), `holdout`, `plate`, `span: [start, stop]`, `opacity` (keyable), `stabilize`, `range`, `chroma_range`, `hue_key`, `preserve_glints`, `edge_chroma_px` (2–10 on single opaque `hue` group), and `--chroma-margin` on strict renders. HDR allows `exposure`, `shadow`, `contrast`, and `lift_gamma_gain`.
- **Fast Local Render:** `M local-fx --mode layers --source /tmp/job/s1.mp4 --recipe /tmp/job/grade.json --scope-mask /tmp/job/scope.npy --need-mask /tmp/job/need.npy [--protect-mask /tmp/job/hands.npy] --strict --archival --out-dir /tmp/job/out_s1` (copy 1–3 preview frames to `./` for Gate 2 before full render!). Single-frame still: pass `--recipe` to `M lock-kf --precision`!

---

## 8. Viggle Remake Mode (All 5 Capabilities Built In)

1. **Canonical Cast Sheets + Unique Visible Tags (`<run>/cast/<id>`):** One 2×2 `P_CAST` sheet (`nano-banana-3` 2K) per recurring actor; tag every actor by ONE permanent visible attribute identically across every prompt.
2. **Staged Multi-Person Painting + `M fuse-keyframes`:** Overlapping actors: paint A → lock → paint B onto A's locked base (`--parent`/`--prev-mask`). Disjoint actors: paint in parallel, lock each, merge via `M fuse-keyframes --base orig.png --edits a.png b.png --masks ma.png mb.png --output fused.png` and re-lock.
3. **Long-Form Windowing (1–5 Min) + Same-Instant Join:** Parallelize cuts on the SAME engine; split unbroken >10 s (LTX) or >30 s (Seedance) takes via `M cut-windows` → `M last-frame --frame <anchor_from_prev>` → `M stitch-windows --window-audits`.
4. **Global Restyle / Previs Bypass:** `M finish --global-restyle` keeps 100% candidate pixels (Normal) and remuxes exact verified original audio.
5. **Versioned Shot Manifests (`<run>/versions/v<N>`):** `M splice --save-manifest versions/v1.json --archival`; single-shot retake/rollback via `--manifest versions/v1.json --edits 4=...`. Stack multi-turn edits on `delivery_lossless.mp4` (`--archival`), never web copies.

---

## 9. Connected 2-Sandbox Playbook (Clean the sandbox working directory (`./`), Exact Tool Handoffs!)

### Step 1 — Claim Run + Analyze + `M intake` + **Gate 1** (`Sandbox 1`, Part A)
1. `state ls /miracle-soumya-deepta` + `canvas_read({})` (plus `state cat scope='@org' path='/brands'` if branded). Claim `<run>` = `/miracle-soumya-deepta/<subject>-<4rand>`, save `<run>/setup/canvas` (`placement_kind`, `group`, `raw_group`) and `<run>/input`.
2. **Tier A (Still):** Inspect via `view_image(resolution="high")`, run Gate 1, skip Step 1.3–1.4.
3. **Video Tiers B/C/D:** Run `video_audio_analysis(detect_shots=true)` FIRST. Then run **Sandbox 1 (CPU)** with `step1.sh` in `files`: Verified Checkout Block (`/tmp/engine`) → `fetch-asset $state:/assets/<src_id>/url /tmp/job/raw.mp4` → **`M intake --input /tmp/job/raw.mp4 --cut-ms "<start_ms,...>" --normalize auto --out-dir /tmp/job/intake`** → `cp /tmp/job/intake/{cuts_check.jpg,scouts_grid.jpg,intake.json} ./` → `tar -cf ./job_state.tar -C /tmp job`! (Check `intake.json["engine_compatibility"]` for exact per-shot model readiness!)
4. Inspect `./cuts_check.jpg` & `./scouts_grid.jpg` via `view_image(resolution="high")` on their direct `Uploaded files` URLs, call `sandbox(op="save", project="<run_slug>", files=["job_state.tar"])` + `sandbox(op="stop")`, call `credits(op="estimate")`, and run **Gate 1**!

### Step 2 — `M prep-batch` + Visual-First Precision Anchors + **Gate 2** (`Sandbox 1`, Part B)
1. **Tier B (Code-only `layers` / deterministic local):** Restore `job_state.tar` (`tar -xf ./job_state.tar -C /tmp`), run `M regions` / `M regions --from-target` / `M track --native`, copy 1–3 preview JPGs to `./`, run **Gate 2**, then render `M local-fx --mode layers --strict --archival` directly — skip Step 3!
2. **Tiers C/D (Generated Dual / Normal / Locked):** Run any approved `media_extract(segmentation)` or `alpha` (≤1080p) into `raw_group`, then run ONE Sandbox script: restore `job_state.tar` → `fetch-asset` mask/ref URLs into `/tmp/job/` → **`M prep-batch --source /tmp/job/intake/master.mp4 --meta /tmp/job/intake/meta.json --shots <list> --mode <full-frame|window> [--masks K=...] [--protects K=...] [--effects K=...] [--refs ...] --n-anchors <1..3> --out-dir /tmp/job/prep`** → copy ONLY `sK_roi.mp4`, selected `sK_roi_*.png`, and isolated refs into `./` and list in `present` (`group: raw_group`) → `tar -cf ./job_state.tar -C /tmp job` → `sandbox(op="save", project="<run_slug>", files=["job_state.tar"])` → **`sandbox(op="stop")`**!
3. Generate Lead Shot's `peak` still FIRST (`image_create_edit`, `@Image1 = $state:/assets/<peak_id>/url`, OMIT `aspect_ratio`, `raw_group`, Prompt `P1`). **Inspect visually FIRST (`view_image`, `high`)!** If it looks great, lock with `M lock-kf --precision --auto-scope` (copying ONLY `./zoom.jpg` + `./locked_peak.png`, presenting `locked_peak.png` to `raw_group`), and pass **Gate 2** before chaining locked `peak` as `@Image2` (`P2`) into any extra anchors or Shots `2..N`! Batch-lock any extra anchors in one quick call, present ONLY `locked_*.png` to `raw_group`, and **STOP** before video generation!

### Step 3 — Single-Shot Pilot Gate → Remaining Shots (Parallel, Same Latest Engine!) + Optional Topaz Upscale
1. **Multi-shot jobs (2+ shots): Generate ONE Pilot Shot FIRST** (`video_create_edit`, `reference_video_urls: ["$state:/assets/<s1_roi_id>/url"]`, `reference_image_urls: ["$state:/assets/<locked_peak_id>/url", ...]`, `generate_audio: false`, `raw_group`, exact confirmed latest model). Verify look, original gesture/motion fidelity, and timing. If motion drifted, STOP and fix on that ONE shot before spending on Shots `2..N`!
2. Once Pilot passes, fire remaining shots IN PARALLEL on the **EXACT SAME latest video model** (`raw_group`). If 720p output feeds a 1080p/1440p+ master, run approved parallel `upscale(type="video", model="topaz_proteus_video_upscale", video_url="$state:/assets/<gen_id>/url", target_resolution=...)` right after!

### Step 4 — `M dual-finish` + `M assemble-both` + **Gate 3 Manto Artifact Review** (`Sandbox 2`)
1. Open **Sandbox 2 (CPU)**, `sandbox(op="fetch", source={"project": "<run_slug>"})`, and run ONE batched script `step4.sh`: Verified Checkout Block (`/tmp/engine`) → `tar -xf ./job_state.tar -C /tmp` → `fetch-asset` every generated/upscaled candidate into `/tmp/job/gen_sK.mp4` →
   - **Dual Delivery (Both Normal + Pixel-Locked — Recommended!):**
     `M dual-finish --source /tmp/job/prep/sK/sK.mp4 --candidate /tmp/job/gen_sK.mp4 --roi-meta /tmp/job/prep/sK/sK_roi_meta.json --target-mask /tmp/job/sam_sK.mp4 [--protect-mask ...] [--effect-mask ...] --id s0K --label "Shot K" --revision v1 --out-dir /tmp/job/dual_sK` *(or pass `--scope-mask`, `--need-mask`, `--focus-mask` directly; auto-heals 1–24 frame spikes via 0-credit bilateral Retinex `heal-frames`!)*
   - **Single-Mode Fallback:** `M finish --mode direct|window [--global-restyle] --archival` (Normal) or `M smart-seam --strict --archival` + optional `M heal-frames --from-audit` (Locked).
   - **Dual Full-Cut Assembly:** write `/tmp/job/dual_shots.json` → **`M assemble-both --source /tmp/job/intake/master.mp4 --meta /tmp/job/intake/meta.json --shots-json /tmp/job/dual_shots.json --revision v1 --label "<Subject>" --out-dir /tmp/job/final`** → copy ONLY `dual_triage_*.jpg` (for `view_image`, NOT `present`) and the comparison proxy MP4s from `/tmp/job/final/proxies.json` into `./proxies/` and list ONLY those proxy MP4s in `present` (`group: raw_group`) → `tar -cf ./job_final.tar -C /tmp job`!
2. Inspect `./dual_triage_*.jpg` via `view_image(resolution="high")` on their direct `Uploaded files` URLs! Save proxy `asset_id` pointers to `<run>/review/v1/proxies` in State.
3. **Gate 3 (Dual-Variant Manto Artifact Review):** Load `artifact-page-guide`. Run one tiny Sandbox 2 call passing `{path: "urls.json", assets: "$state:<run>/review/v1/proxies"}` in `files` → **`M catalog --clips /tmp/job/final/clips.json --urls ./urls.json --heading "<Subject> · Normal vs Pixel-Locked" --output ./artifact/data.json`** (writes `./artifact/studio.html` + `./artifact/data.json`!). In the NEXT turn, call **`artifact(action="publish", page="artifact/studio.html", data="artifact/data.json", title="<Subject> · Review", summary="Normal vs Pixel-Locked A/B")`** + post fenced `csv` (`Clip,What it shows,Length,Video`). On returned feedback, read with `view_document`, run `M retakes`, and redo ONLY flagged shots.
4. **Spotless Delivery & Shutdown:** Copy ONLY approved final deliverable(s) (`final_normal_v1.mp4` and/or `final_locked_v1.mp4` + clearly labeled `final_locked_lossless_v1.mp4`) into `./` and `present` into `<run>/setup/canvas` (`group`), save `job_final.tar`, **`sandbox(op="stop")` immediately**, run ONE final `video_audio_analysis` verification on the delivered cut, save `<run>/versions/v1` & `<run>/out`, and report real spend via `credits(op="usage")`!

---

## 10. Complete 22-Use-Case Dynamic Atlas

Apply Gate 1 choices first; model names below are eligible latest options, never automatic selection.

| # | Use Case | Dynamic Manto + Engine Route | Finisher |
|---|---|---|---|
| **1** | **Moving Objects / Animals / Reveals / Big Swaps** | `M intake` → `M prep-batch --mode full-frame` → NB3/`seedream-5-5` 2K (`P1`→`P2`, `--auto-scope`) → Pilot then Batch on `seedance_2_6` / `seedance_2_5` / `seedance_2_5_flash`+Topaz / `happywan_preview` / `wan_3_0_prime` / live-schema `muse_video_2` V2V | **`M dual-finish`** (Normal + Pixel-Locked!) |
| **2** | **Viggle Multi-Person Remake (2–10 Actors)** | `P_CAST` 2×2 sheets + Unique Tags (+ `M sketch`) → staged / `M fuse-keyframes` → `seedance_2_6` / `seedance_2_5` / `seedance_2_5_flash`+Topaz / `ltx_2_5_shot_edit` | `M dual-finish` / `M finish --mode direct` |
| **3** | **Static/Gentle Object, Wardrobe or Garment Print** | Recolor: `M local-fx --mode layers` or `tint` (0 video cr). Folding cloth print: `M local-fx --mode garment --mesh` (0 video cr). New drape ≤10 s: `M prep-batch --refs` + NB3/`seedream-5-5` + `--auto-scope` → `ltx_2_5_shot_edit` | `M local-fx` / `M dual-finish` |
| **4** | **Faraway / Tiny Target in Wide or 4K Shot** | `M prep-batch --mode window --follow --margin 112 --max-short 720 --force-ar 16:9` → NB3 2K (`--auto-scope`) → `ltx_2_5_shot_edit` 720p | `M dual-finish --mode window` / `--feather 56` |
| **5** | **Burned-In Subtitles / UI / Foreground Hands** | `M prep-batch --masks --protects` → NB3 2K (`--auto-scope [--occluder-matte]`) → `ltx_2_5_shot_edit` / `seedance_2_6` / `seedance_2_5` | `M dual-finish` (edge-decontaminated holdout!) |
| **6** | **Previs-to-Live-Action / Anime / Global Restyle** | `P_CAST`/`P7` → `M prep-batch --mode full-frame` → `seedance_2_6`/`seedance_2_5`/`happywan_preview`/`ltx_2_5_shot_edit` (or 16:9/9:16 `gemini-omni-1.2-flash`; opt-in `muse_video_2` rebuild!) | `M finish --global-restyle` (separate take for Muse) |
| **7** | **Long-Form (1–5 Min) & >30 s Unbroken Takes** | Parallel cut-aligned shots (same engine!) OR `M cut-windows` → `M last-frame --frame <anchor_from_prev>` → `M stitch-windows --window-audits` | `M assemble-both` + verified exact audio |
| **8** | **Glass / Transparency / Mirrors / Reflections / Shadows** | Measured glass: `M local-fx --mode glass --transmission-map --refraction` (0 video cr). Planar mirror: `--mode reflection`. Shadow: `--mode shadow`. Dynamic glass swap: `--margin-px 28..40` + `P1`/`P3` → `seedance_2_6`/`seedance_2_5`/`happywan_preview`/`seedance_2_5_flash`+Topaz → **`M dual-finish`** (auto harmonic match + 0-credit `heal-frames`!) | `M local-fx` / `M dual-finish` |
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

| Symptom | Exact Cause | Immediate 1-Step Fix |
|---|---|---|
| `unsupported file type 'application/x-ndjson'` | Tried to fetch sandbox `.jsonl` inventory URL. | NEVER fetch `.jsonl`! Keep engine in `/tmp/engine` & scratch in `/tmp/job`, copy ONLY 1–3 JPGs to `./`, and call `view_image` on their direct `Uploaded files` URLs! |
| Sandbox file missing after restart or `present` fails | Saved `/tmp` path directly (only the sandbox working directory (`./`) is saved/presented). | Always `tar -cf ./job_state.tar -C /tmp job` before `op=save`, `tar -xf ./job_state.tar -C /tmp` after `op=fetch`, and `cp` files into `./` before `present` or `artifact`! |
| Visually great anchor or shot flagged `HOLD` by metric | Heuristic tripped on mild bounce/reflection or benign motion. | Eyes win! Visually verify via `view_image`; if it looks clean, ACCEPT IT (use `--auto-scope` for anchors, `--diagnostic` if assembling a `HOLD` metric shot) — NEVER rerun a great output! |
| `Witness outside explicit permission` or numpy shape crash | Hand-built mask misaligned with `scope`. | Use `M dual-finish --target-mask ...` OR `M regions --from-target target.npy --protect-mask guard.npy --margin-px 28`! |
| Real visible 1–12 frame flicker / tint bleed on glass | Video model flickered tint onto pane for a few frames. | Do NOT regenerate video! Run `M heal-frames --from-audit out/audit.json --mode chroma --strict --archival` (or let `M dual-finish` auto-heal it) — 0 video credits, ~3 seconds! |
| Pilot shot loses original gestures / motion | Model drifted motion or prompt over-constrained pose. | STOP before Shots `2..N`! Tighten `P3` `PRESERVE` clause or switch Pilot to `ltx_2_5_shot_edit` / `seedance_2_6` / `seedance_2_5` / `wan_3_0_prime` with user confirmation. |
| `muse_video_2` returns `does not support video-to-video` | V2V not yet enabled in live session schema. | Check live tool schema BEFORE calling; switch immediately to `seedance_2_6` / `seedance_2_5` / `seedance_2_5_flash`+Topaz / `happywan_preview` / `ltx_2_5_shot_edit` (or `operation: rebuild`). |
| `MIXED_ENGINES` error in `M splice` | Different shots rendered on different video models. | Keep ONE engine per scene (or pass `--allow-mixed-engines` only when explicitly approved). |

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

All project state lives under `<run>` = `/miracle-soumya-deepta/<subject>-<4rand>` (object-keyed; media as `$state:/assets/<id>/url`, `save_to` on generations; never commit job media/links to Git):
- `<run>/about` (title, version, tier, status) · `<run>/input/{request, clip, references, answers/{preservation, generation}}`
- `<run>/setup/{release, canvas, image_model, brand}` · `<run>/source/{analysis, shot_map, metadata}`
- `<run>/brief/<shot>` · `<run>/route/<shot>` · `<run>/estimate/<shot>` · `<run>/cast/<id>`
- `<run>/layers/<shot>/recipe` · `<run>/locks/<shot>` · `<run>./<shot>/anchors/<frame>/<pass>`
- `<run>./<shot>/<take>/{roi_meta, video, dual_report}` · `<run>/qa/<shot>/<take>` · `<run>/repairs/<shot>/<attempt>`
- `<run>/review/<version>/{proxies, publications, feedback}` · `<run>/versions/<version>` (both `normal` & `locked` masters + manifests) · `<run>/out`
