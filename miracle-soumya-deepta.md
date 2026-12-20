# miracle-soumya-deepta

Miracle Edit 24.0.0 · Complete Verified GitHub-Backed Manto Command for Selective Video & Still Editing Across 15 Verticals: 1-Command Turbo Pipelines (`M intake`, `M prep-batch`, `M dual-finish`, `M assemble-both`), **Dual Delivery (Both Normal AND Pixel-Locked Results from One Candidate at Zero Extra Video Credits)**, Code-Only Linear-Light Color & Lighting Layers (Zero Video Generation), Precision Image Keyframe Anchors (`--auto-scope` Zero-Box + Harmonized Scoped Snapback), Zero-Credit Motion-Compensated Flicker Repair (`M heal-frames`), Future-Ready `muse_video_2` V2V + Full Live Model Lineup, Single-Shot Pilot Gating, and Playwright-Verified Dual-Variant Manto Artifact Comparison Studio.

GITHUB_URL: AUTO

GIT_COMMIT: AUTO

MANIFEST_SHA256: 83602e2a22c785bb28a20f285c9cdab200aeac9af41496448f5aefc48056c46c

---

## 0. Non-Negotiable Execution Contract (12 Hard Rules)

1. **Rely 100% on the Verified GitHub Engine (`bash engine/operate.sh`, abbreviated `M`) and Its 4 Ready-Made Turbo Commands (`M intake`, `M prep-batch`, `M dual-finish`, `M assemble-both`).** NEVER write ad-hoc FFmpeg/OpenCV compositing, retiming, mask-building, or muxing scripts. Ad-hoc `ffmpeg -shortest` truncates audio and ad-hoc `setpts` speed-ramps cause cut jumps. Only `M` writes deliverables. **NEVER claim "original audio unchanged" unless `audit.json` / `splice` literally reports `"exact_audio_match": true`.**
2. **ONE Canonical Shot Map BEFORE Gate 1 (`M intake`):** Run `video_audio_analysis(detect_shots=true)` FIRST, then immediately pass its measured `start_ms` cut timestamps into **`M intake --input job/raw.mp4 --cut-ms "<ms,...>" --normalize auto --out-dir job/intake`** in Sandbox 1. This ONE command probes, normalizes 8-bit SDR (or safely pauses with `HDR_DECISION_REQUIRED` on HDR/`depth > 8`), reconciles cuts, renders `cuts_check.jpg` + `scouts_grid.jpg` (inspect ALL shots in 1–2 `view_image` calls!), and writes `gate1_shots.csv` + `meta.json`. Shot numbering and durations never disagree!
3. **NEVER Guess Ambiguous Model Names or Blind-Probe Unsupported Endpoints:**
   - **Common User Shorthands → Exact Manto IDs (ALWAYS confirm in Gate 1!):**
     - *"seedream 2.5 flash"* / *"seedance flash"* → Video: **`seedance_2_5_flash`** (720p V2V + `topaz_proteus_video_upscale`) vs Image: **`seedream-5-5`**.
     - *"muse image 2"* / *"muse video 2"* → Image: **`muse-image-2`** vs Video: **`muse_video_2`**.
     - *"Happywan"* / *"Happywan 3"* → **`happywan_preview`** (standard) vs **`happywan_prime`** (higher tier).
     - *"LTX"* / *"LTX shot edit"* → **`ltx_2_5_shot_edit`** (appearance keyframes) vs `ltx_2_5_compositing` / `ltx_2_3_retake` / `ltx_2_3_extend` / `ltx_2_5_reframe`.
   - **Future-Ready `muse_video_2` V2V Live-Schema Check:** Before calling `video_create_edit(model_name="muse_video_2", reference_video_urls=[...])`, check YOUR OWN live `video_create_edit` tool schema description for `muse_video_2`!
     - **If the live schema supports V2V / `reference_video_urls` on `muse_video_2`:** plan with `muse_v2v: true` in `brief.json` and run full V2V + `M dual-finish` directly!
     - **If the live schema still lists `muse_video_2` as still-only (no V2V yet):** state that plainly BEFORE calling the API (zero wasted failed calls!), and offer immediate live V2V (`seedance_2_5_flash` + Topaz, `seedance_2_5`, `seedance_2_6`, `happywan_preview`/`happywan_prime`, `wan_3_0`/`wan_3_0_prime`, or `ltx_2_5_shot_edit`) OR a separate `muse_video_2` still-guided reconstruction (`operation: "rebuild"`).
   - **BANNED for source-locked V2V:** `minimax_h3`, `minimax_h3_max`, `manto_h3`, `kling_4.0`, `magi_2`. **BANNED upscaler:** `byteplus_video_upscale_standard`.
4. **Deliver BOTH Normal AND Pixel-Locked Results From ONE Candidate (`M dual-finish` + `M assemble-both`):** Whenever a generated edit has masks (`scope.npy`, `need.npy`, `focus.npy`), running **`M dual-finish`** produces BOTH the seamless zero-mask **Normal** output AND the exact `0/255` **Pixel-Locked** archival master (plus automatic 0-credit temporal flicker healing via `M heal-frames` if a 1–24 frame tint spike occurs!) at **ZERO extra video generation credits**! Both variants load together into ONE Manto Artifact (`ui/studio.html`) with a **1-click same-frame Normal ↔ Pixel-Locked switcher** (`#swapVariant`), real **4× amplified Difference view**, and exact verification badges!
5. **Enforce ALL 4 Mandatory Approval Gates (NEVER skip or auto-approve):**
   - **Gate 1 (Before ANY paid work):** Post ONE fenced `csv` block read from state (`gate1_shots.csv` enriched with plan) + ONE bundled `AskUserQuestion` (up to 4 independent questions, recommended first with `(Recommended)`): **(Q1) Preservation & Delivery** (`Both Normal + Pixel-Locked (Recommended)` vs `Normal only` vs `Pixel-Locked only` vs `Decide by shot`, explaining exact tradeoffs plainly!), **(Q2) Generation ceiling** (`Code only` vs `No generated video` vs `Allow video editing`), **(Q3) Engine / Duration / Aspect / Audio / HDR** (`10-bit HEVC --keep-10bit` vs `8-bit SDR --tone-map` if HDR/`depth > 8`), **(Q4) Any target/cast/model ambiguity**. Include live `credits(op="estimate")` with 1 retry + sandbox headroom.
   - **Gate 2 (Before Video Spend):** Approve Lead Shot's precision-locked `peak` still (or `M plan --preview-dir` code-only layer stills) via Manto `review_sheet` + fenced `csv` block (`Shot,What it shows,Image`) + `AskUserQuestion` BEFORE chaining Shots `2..N` or calling `video_create_edit`!
   - **Gate 3 (Playwright-Verified Dual-Variant Manto Artifact Review):** Publish EVERY review as a Manto Artifact (`M catalog` + `ui/studio.html` for frame-accurate A/B + Normal↔Locked switching; `M sheet` + `review_sheet` for stills/cast) + fenced `csv` block. If any locked shot remains `HOLD`, `M assemble-both` (or `M splice --diagnostic`) automatically builds a clearly labeled non-deliverable `diagnostic_locked_v1.mp4` alongside the clean `final_normal_v1.mp4` so the user ALWAYS gets playable full cuts!
   - **Gate 4 (Max 2 Local Repairs):** Allow at most 2 targeted 0-video-credit repairs per failed span (`M heal-frames` for 1–24 frame spikes, expanding tight scope per `expand_scope_px`, or adjusting harmonization/layers). Never tighten a polygon onto a mismatched silhouette, never lower thresholds, and never silently drop a lock — stop with visual proof and call `AskUserQuestion`.
6. **Mandatory Single-Shot Pilot Gate on Multi-Shot Video Edits (2+ Shots):** NEVER batch-generate Shots `1..N` blindly! Generate **ONE Pilot Shot first**, run `M dual-finish` (or inspect automatic analysis + frames), and verify BOTH visual look AND original gesture/motion fidelity + seam quality BEFORE generating Shots `2..N`. If gestures or motion drifted, STOP and fix the engine/prompt on that ONE shot. **Never mix video models across shots of one scene** (`M splice` refuses `MIXED_ENGINES` unless `--allow-mixed-engines` is explicitly approved).
7. **2-Sandbox Turbo Speed & Credit Discipline:**
   - **Sandbox 1 (CPU):** Verified Checkout → `M intake` (stop if waiting on Gate 1, OR after Gate 1 run `M prep-batch` in ONE call) → `sandbox(op="save", project="<run_slug>")` → **STOP Sandbox 1 immediately**!
   - **Micro-Sandbox (only if locking keyframes before video):** restore `<run_slug>`, batch `M lock-kf --precision` + `M plan --phase offer/dispatch --guides ...` in ONE script, save, **STOP immediately**!
   - **Sandbox 2 (CPU):** Verified Checkout → restore `<run_slug>` → fetch candidates → ONE script running `M dual-finish` per shot (auto-healing any temporal spikes!) + `M assemble-both` → present comparison proxies to `raw_group` → run `M catalog` → publish Manto Artifact → after approval present ONLY clean deliverables → save → **STOP Sandbox 2 immediately**!
   - Report real total spend via `credits(op="usage")` when summarizing.
8. **Honest Archival Master vs Browser Preview Disclosure:** Exact `0/255` protected pixel preservation (`protected_worst == 0`, `exact_decoder_rgb_max_255 == 0`) holds on `delivery_lossless.mp4`. Browser-playable `delivery_web.mp4` carries ~3–8/255 H.264/HEVC codec quantization variance — always state this plainly.
9. **Precision Image Anchors (`M lock-kf --precision`) — Never Chain Raw Outputs:** Use `--auto-scope` for fast zero-box snapback (standalone stills / Normal guides), or explicit binary `--edit-mask` + harmonic boundary matching (`harmonize: true` default) + geodesic smooth corridor + guarded 3-level Laplacian for strict pixel-locked guides. `zoom.jpg` and `heatmap.png` are ALWAYS written even on `HOLD`. If `SEAM_DISAGREEMENT` reports `SCOPE_TOO_TIGHT`, **EXPAND** scope on the named `expand_scope_px` sides!
10. **Guaranteed-Aligned Masks (`M prep-batch` / `M regions --from-target`):** Builds aligned `scope.npy`, `need.npy`, and `focus.npy` in one call with zero witness-outside-scope crashes and clean occluded-frame tracking (a moving head/jaw hiding the target never crashes the engine or triggers false disocclusion spikes!). Never use coarse rectangular DWPose `face-hand-mask` over overlapping/behind-target hands.
11. **Zero-Credit Local First for Color/Lighting (`M local-fx --mode layers`):** Always check whether measured linear-light `layers` (`tint`, `hue`, `exposure`, `shadow`, `balance`, `contrast`, `saturation`, `filter`, `light` + `normals`) can solve the edit in 0 video credits before offering video generation!
12. **Zero-Clutter Canvas Hygiene:** Run `canvas_read({})` in Step 1; save `<run>/setup/canvas` (`placement_kind`, `group`, `raw_group`). Quarantine ALL intermediates (ROI clips, raw stills, masks, raw V2V takes, upscales, comparison proxies) to `placement_kind: "output"`, `placement_group: "$state:<run>/setup/canvas/raw_group"`. **NEVER put internal QC files (`cuts_check.jpg`, `scouts_grid.jpg`, `dual_triage.jpg`, `qa_triage.jpg`, `zoom.jpg`, `heatmap.png`, `audit.json`) in `sandbox present`** — inspect via `view_image` on sandbox file-inventory URLs! Present ONLY approved final deliverables into `<run>/setup/canvas`.

---

## 1. Verified Engine Checkout (Run Once Per Fresh CPU Sandbox)

Place this in a script file (never a shell heredoc) and invoke with the literal `GITHUB_URL`, `GIT_COMMIT`, and `MANIFEST_SHA256` above. If any field is `AUTO`, stop and ask for a bound release.

```sh
set -eu
REPO=$1; COMMIT=$2; LOCK=$3
case "$REPO" in https://github.com/*/*.git) ;; *) exit 2;; esac
printf '%s\n' "$COMMIT" | grep -Eq '^[0-9a-f]{40}$'
printf '%s\n' "$LOCK" | grep -Eq '^[0-9a-f]{64}$'
if [ ! -e engine ]; then
  GIT_TERMINAL_PROMPT=0 git clone --no-checkout --no-tags -- "$REPO" engine
  git -C engine checkout --detach "$COMMIT"
fi
(
  cd engine
  test "$(git remote get-url origin)" = "$REPO"
  test "$(git rev-parse HEAD)" = "$COMMIT"
  printf '%s  MANIFEST.sha256\n' "$LOCK" | sha256sum -c -
  sha256sum -c --strict --quiet MANIFEST.sha256
  python3 -I -B -S tools/verify.py --expect "$LOCK"
)
mkdir -p job
bash engine/operate.sh doctor --out-json job/runtime.json
bash engine/operate.sh selftest --fast
```

Define `M() { bash engine/operate.sh "$@"; }`. Keep all job data outside `engine/`. Full reference manuals live inside `engine/docs/`: `TURBO_RECIPES.md`, `OPERATOR.md`, `LAYERS.md`, `CLI.md`, `MANTO.md`, `ROUTES.md`, `FIELD_GUIDE.md`, `METHODS.md`.

---

## 2. Full Live Model Lineup, Disambiguation & Hard Caps

Always price with live `credits(op="estimate")` — never hard-code rates. Confirm every model in Gate 1.

### Video Source Editors & Specialized Video Tools
- **`seedance_2_5_flash` (FAST BUDGET DEFAULT — 4–30 s, 480p/720p only, ≤10 image refs, ≤5 clips; pair with `topaz_proteus_video_upscale` 1080p/2K when master >720p):** Fast, economical moving-object/animal/reveal/reflection V2V route when user selects it or wants the fastest budget pass (clarify if user writes *"seedream 2.5 flash"*!).
- **`seedance_2_5` (HERO NATIVE DEFAULT — 4–30 s, 480p/720p/1080p/2160p 4K, ≤30 image refs, ≤10 clips):** Best overall native 1080p/4K source editor for moving subjects, reveals, reflections, and multi-actor remakes. Source ≥4 s (use `seedance_2_0` or `wan_3_0` for <4 s instead of forced padding when possible).
- **`seedance_2_6` (OPT-IN FLAGSHIP — 4–30 s, 720p/1080p/2160p 4K, ≤30 image refs; no 480p/drafts):** Validate directly as `model: "seedance_2_6"` when selected by user or picker.
- **`seedance_2_0` (1.8–15.2 s source, 4–15 s output, 480p/720p/1080p/2160p 4K, ≤9 image refs, 16:9/9:16/1:1):** Ideal for <4 s clips or keeping V2V source audio. (`seedance_2_0_fast`/`mini` cap at 720p.)
- **`happywan_preview` & `happywan_prime` (2–45 s unbroken, 480p/720p/1080p, ≤50 image refs, 24–60 fps exact — re-encode 23.976→24 fps; OMIT `aspect_ratio` on V2V):** Strong long-duration native 1080p V2V editors. Always clarify `happywan_preview` vs `happywan_prime` and keep ONE engine across all shots of a scene!
- **`wan_3_0` & `wan_3_0_prime` (1–15 s source, source + output ≤30 s, 480p/720p/1080p, ≤10 image refs):** Strong native 1080p on short 1–4 s moving shots, hands, and faces.
- **`ltx_2_5_shot_edit` (KEYFRAME PROPAGATION — ≤241 f / ≤10 s, 20–30 fps, ≤1920×1080, 1–10 locked PNGs ≤14.5 MB within 1% aspect; OMIT `aspect_ratio`/`resolution`/`duration`):** Sharpest native 1080p or ≤720p zoom-crop propagation on stable shots, text, and static/gentle props. Never invent `effect_strength`. Single guide must be at `0s`; use 2+ visible guides for reveals.
- **`muse_video_2` (DUAL-MODE — V2V Edit When Live in Schema, OR Still Reconstruction Today!):**
  - **V2V Source Edit Mode (`muse_v2v: true`, 4–30 s, 720p/1080p, ≤20 image refs `@Image1..@Image20`, works with `M dual-finish`):** FIRST inspect your live `video_create_edit` schema description for `muse_video_2`. If V2V / `reference_video_urls` is listed as supported, call `video_create_edit(model_name="muse_video_2", reference_video_urls=[sK_roi.mp4], reference_image_urls=[locked anchors], ...)` directly! If V2V is NOT yet listed in the live schema, tell the user immediately before calling the API and switch to a live V2V engine or Reconstruction Mode below.
  - **Still-Guided Reconstruction Mode (`operation: "rebuild"`, `accept_new_motion: true`, 4–30 s, 720p, audio always on):** Pass EITHER 1 `first_frame_url` (OMIT `aspect_ratio`) OR 1–20 ordered `reference_image_urls` (`@Image1..@ImageN`, SET `aspect_ratio`). NEVER pass `reference_video_urls` or splice as a source-locked replacement!
- **`ltx_2_5_compositing` (≤720p short edge, ≤20 s, 20–60 fps; OMIT `prompt`/`aspect_ratio`/`resolution`/`duration`):** Blends rough 2D/3D/Blender composites into real lighting, shadows, and reflections.
- **`ltx_2_3_retake`** (redo end 2–20 s), **`ltx_2_3_extend`** (extend start/end 2–20 s), **`ltx_2_5_reframe`** (zero-crop outpaint ≤60 s, 720p/1080p): dedicated timeline/reframe routes.
- **`gemini-omni-1.2-flash` (3–15 s, 720p/1080p/2160p 4K, ≤6 refs; OMIT `aspect_ratio` on V2V):** STRICTLY 16:9 or 9:16 **global** relight/restyle ONLY. NEVER `1:1` or local source-locked swaps!
- **`kling_4.5` / `flux_3_max`:** Opt-in new T2V/I2V takes only; no V2V.
- **BANNED for source-locked V2V:** `minimax_h3`, `minimax_h3_max`, `manto_h3`, `kling_4.0`, `magi_2`.
- **ALWAYS set `generate_audio: false` on visual source edits** (original audio is preserved by `M`).

### Image Anchors, Upscalers, Extractions & Audio
- **Image Keyframe & Plate Models:**
  - `nano-banana-3` (**DEFAULT** — 1K/2K/4K, ≤14 refs, OMIT `quality`): required for `P_CAST`, `P_SKETCH`, `P_MASK`, `P_OCC` transparent RGBA shields, `P_WRAP`, hex anchoring, glass & animals.
  - `seedream-5-5` (FAST BUDGET — 1K/2K/4K, ≤10 refs, OMIT `quality`): matte surface reskins, clean removals & relights (no RGBA).
  - `ideogram-v4.6` (TYPOGRAPHY — 1K/2K/4K, `low`/`mid`/`high` `quality`, ≤5 refs): dense curved signage, posters & logos (`P4`).
  - Named alternatives: `openai-gpt-image-2.6-sunburst` / `openai-gpt-image-2.6-flare`, `openai-gpt-image-2.5-sunburst` (`low`/`mid`/`high` `quality`, supports `4:5` & `2:1`), `kling-image-4.0` (2K/4K, ≤10 refs, OMIT `quality`), `minimax-h3-image` (1K/2K/4K, ≤14 refs, OMIT `quality`), `muse-image-2` (1K/2K, ≤10 refs, OMIT `quality`).
  - Resolution tiers: `1K` masks/solid `P_OCC`; `2K` standard anchors & lighting/recolor passes (even on 4K with `--retinex-detail`); `4K` only on >2720px masters inventing large geometry or `<24px` text.
- **Video Upscalers:** `topaz_proteus_video_upscale` (**DEFAULT**), `seedvr2_video_upscale` (>60 fps), `topaz_video_upscale` (>2560×1440 input), `topaz_astra_2_video_upscale` (creative prompted detail). **BANNED:** `byteplus_video_upscale_standard`. Image upscalers: `seedvr2_image_upscale`, `clarity_image_upscale`.
- **`media_extract`:** `segmentation` (SAM 3.1, 1–3 word noun), `alpha` (**HARD CAP ≤1080p**, continuous grayscale + ProRes 4444 — never binarize!), `depth` (`VDA-Large`), `pose` (non-overlapping subjects only), `hdr` (10-bit HEVC + 16-bit EXR), `audio_separation` (48 kHz voice + background WAVs).
- **`lipsync`:** `sync-3` default; ALWAYS call `operation: "identify_faces"` first on multi-person video and pass `active_speaker_detection`.

---

## 3. Gate 1 — Mandatory Bundled User Choices (Preservation + Generation + Engine)

Post ONE fenced `csv` block read from state (`job/intake/gate1_shots.csv` + plan columns):
`Shot,Target,Change,Preserve,Hard moments,Delivery mode,Tradeoff,Generation,Engine,Duration,Aspect,Audio,Estimate`

Immediately call ONE bundled `AskUserQuestion` (up to 4 independent questions, recommended first with `(Recommended)`):

1. **“Which delivery mode(s) do you want?”**
   - **Both Normal + Pixel-Locked (`dual`, Recommended on local edits):** Runs `M dual-finish` from ONE generated take (0 extra video credits!) — delivers seamless zero-mask **Normal** AND `0/255` exact **Pixel-Locked** archival master side-by-side in one Manto Artifact with 1-click same-frame switching!
   - **Normal only (`normal`):** Best for big silhouette swaps, fast motion, shallow bokeh, or full-scene restyles; zero mask seams, slight background/face/light drift possible (monitored with `--witness-mask`).
   - **Pixel-Locked only (`pixel_locked`):** Exact `0/255` native samples outside approved `--scope-mask` and inside foreground `--protect-mask` on `delivery_lossless.mp4` (~3–8/255 codec variance on `delivery_web.mp4`). Full-frame changes cannot be pixel-locked.
   - **Decide by shot:** For mixed sequences.
2. **“What may be generated?”**
   - **Code only (`code_only`):** Local linear-light `layers` (`tint`/`hue`/`exposure`/`shadow`/`balance`/`contrast`/`light`+`normals`) and deterministic operators (`decal`/`garment`/`bg`/`glass`/`reflection`/`cleanplate`) — zero model generation credits!
   - **No generated video (`no_video`):** Approved image plates/masks + local compositing/tracking only; no video generation or video upscale.
   - **Allow video editing (`generate`):** Run the confirmed video engine (1-shot Pilot first on multi-shot jobs!).
3. **Engine, Format & HDR Confirmation:** Confirm video model + image model + `duration`, `aspect_ratio`, `generate_audio` (and `10-bit HEVC --keep-10bit` vs `8-bit SDR --tone-map` if `hdr_choice_required: true`).
4. **Disambiguation (when needed):** Resolve any ambiguous target, cast tag, or model shorthand.

---

## 4. Seven Size, Aspect-Ratio & Multi-Frame / Multi-Shot Consistency Locks

Enforce ALL 7 locks on every multi-anchor or multi-shot edit:
1. **Inherit Exact `@Image1` Aspect:** Always pass the unmodified source frame (`sK_roi_peak.png`, etc.) as `image_urls[0]` (`@Image1`) and **OMIT `aspect_ratio`** on `image_create_edit`.
2. **Pre-Pad External References (`M prep-batch --refs` / `M isolate --match-aspect <W>x<H>`):** Match `packed_dims` before feeding external products, garments, props, or logos into `image_create_edit`.
3. **Lead-Peak → Chained Identity Lock (`P1` → `P2`):** Edit Lead Shot's clearest `peak` frame FIRST (`P1`), lock with `M lock-kf --precision`, inspect `zoom.jpg` + `heatmap.png`, and pass **Gate 2** BEFORE chaining that locked `peak` as `@Image2` (`P2`) into remaining anchors (`entry`, `early`/`reentry`, `exit`) and Shots `2..N`. Copy ONLY identity, material, markings, and outfit from `@Image2` — ZERO pose, angle, blur, lighting, or background! Never daisy-chain a descendant of a descendant.
4. **Reveal-Safe Anchors (`M prep-batch` / `M auto-roi`):** 1–4 visible anchors (`entry >=12%` vis, `early`/`reentry` after longest occlusion gap, sharpest `peak`, `exit`). Never anchor on an empty pre-reveal or occluded blur.
5. **Precision Keyframe Snapback (`M lock-kf --precision`):**
   - **Zero-Box Mode (Normal / standalone stills):** `M lock-kf --precision --auto-scope --original orig.png --base orig.png --edited raw.png --mode <object|surface|lighting> [--retinex-detail] [--occluder-matte occ.png] --mask-out cum.png --zoom zoom.jpg --heatmap heat.png --output locked.png --report rep.json`
   - **Strict Scoped Mode (Pixel-Locked / Dual):** Include `--frame <roi_frame> --roi-meta sK_roi_meta.json --edit-mask scope_f.png --need-mask need_f.png --focus-mask focus_f.png [--protect-mask guard_f.png] [--effect-mask fx_f.png]`. Uses **harmonic boundary matching + geodesic smooth corridor + guarded 3-level Laplacian** (`outside_max_diff == 0`, `permission_max_diff == 0`, `cumulative_outside_max_diff == 0`, `occluder_solid_max_diff == 0`, `ssim_aligned >= 0.65`, PNG `<=14.5 MB`). `zoom.jpg` and `heatmap.png` ALWAYS write even on `HOLD`! On `SCOPE_TOO_TIGHT`, **EXPAND** scope per `expand_scope_px`!
   - **Staged Pass 2 at Same Instant:** `--base locked_p1.png --original orig.png --parent p1.json --prev-mask cum_p1.png`. Cross-time anchors use their own `--original` & `--base` + `--lead peak.json`.
6. **Pre-Video Cryptographic Guide Check (`M plan --phase offer/dispatch --guides ...`):** Re-decodes every anchor from `sK_roi.mp4`, verifies exact `original_sha256`, `packed_dims`, `<=14.5 MB`, ascending `keyframe_times`, and canonical `--lead`.
7. **Matched Resolution & Same-Instant Windowing:** Upscale 720p candidates to match a 1080p/1440p+ master via approved `topaz_proteus_video_upscale` BEFORE `M dual-finish` / `M finish` (and let `M` conform minor duration differences via `--timing auto`, NEVER ad-hoc `setpts`!). On `M cut-windows`, extract `anchor_from_prev` via `M last-frame` as the exact continuation moment.

---

## 5. Code-Only Layered Color & Lighting (`M local-fx --mode layers`, 0 Video Credits!)

Always check this FIRST when geometry and acting stay fixed and only color, tint, or local lighting change! Build a versioned JSON recipe (`version: 1`, 1–32 ordered groups, relative mask paths) and preview key frames before full render:

```json
{
  "version": 1,
  "layers": [
    {"name": "Coat recolor", "mask": "coat.npy", "preserve_glints": true,
     "ops": [{"op": "tint", "color": "#176C69", "reference_l": 0.48}, {"op": "contrast", "amount": 1.04, "pivot": 0.18}]},
    {"name": "Warm wall practical", "mask": "wall.npy", "opacity": 0.65,
     "ops": [{"op": "light", "position": {"0": [0.27, 0.38], "23": [0.42, 0.40]}, "radius": [0.20, 0.36], "ev": {"0": 0.12, "23": 0.45}, "color": "#FFE1B8"}]}
  ]
}
```

- **Operators:** `tint` (`color`, opt `amount`, fixed `reference_l`), `hue` (`degrees` ±720, opt `chroma` 0–2 — preserves source hue transitions!), `exposure` (`ev` ±8), `shadow` (`ev` 0–8), `balance` (`gains` [r,g,b]), `contrast` (`amount`, `pivot`), `saturation` (`amount`), `filter` (`color`, `amount`), `light` (`color`, `ev`, `strength`, `add`, paired `position`+`radius`, optional `direction` with registered `normals` RGB).
- **Group Controls:** `mask` OR `whole: true` (Normal + `--whole` only), `holdout`, `plate` (signed delta behind soft foreground), `span: [start, stop]`, `opacity` (keyable), `stabilize`, `range`, `chroma_range`, `hue_key`, `preserve_glints`, `edge_chroma_px` (2–10 on single opaque `hue` group to clean narrow edge fringes), and `chroma_margin: true` + `--chroma-margin` on strict renders. HDR restricts to `exposure`, `shadow`, `contrast`.
- **Preview → Gate 2 → Render:** `M plan --phase offer --source s1.mp4 --brief brief.json --recipe grade.json --scope-mask scope.npy --need-mask need.npy --protect-mask hands.npy --preview-dir proof --preview-frames 0,12,23 --out-json offer.json` → inspect `proof/look_*.png` → Gate 2 → `M plan --phase dispatch ... --consent consent.json --out-json ticket.json` → `M local-fx --mode layers ... --ticket ticket.json --strict --archival --out-dir out_s1`. (Single-frame still: pass `--recipe` to `M lock-kf --precision`!)

---

## 6. Viggle Remake Mode (All 5 Capabilities Built In)

1. **Canonical Cast Sheets + Unique Visible Tags (`<run>/cast/<id>`):** One 2×2 `P_CAST` sheet (`nano-banana-3` 2K) per recurring actor; tag every actor by ONE permanent visible attribute identically across every still & video prompt.
2. **Staged Multi-Person Painting + `M fuse-keyframes`:** Overlapping actors: paint A → lock → paint B onto A's locked result (`--parent`/`--prev-mask`). Disjoint actors: paint in parallel, lock each, merge via `M fuse-keyframes --base orig.png --edits a.png b.png --masks ma.png mb.png --output fused.png` and re-certify with `M lock-kf --precision`.
3. **Long-Form Windowing (1–5 Min) + Same-Instant Join:** Parallelize independent cuts on the SAME engine; split unbroken >10 s (LTX) or >30 s (Seedance) takes via `M cut-windows` → `M last-frame --frame <anchor_from_prev>` → `M stitch-windows --window-audits ... --archival`.
4. **Global Restyle / Previs Bypass:** `M finish --global-restyle` keeps 100% candidate pixels (Normal) and remuxes exact verified original audio.
5. **Versioned Shot Manifests (`<run>/versions/v<N>`):** `M splice --save-manifest versions/v1.json --shot-audits ... --archival`; single-shot retake/rollback via `--manifest versions/v1.json --edits 4=...` + all current `--shot-audits`. Stack multi-turn edits on `delivery_lossless.mp4` (`--archival`), never web copies.

---

## 7. Turbo 2-Sandbox Execution Playbook (Fastest Path to Perfection)

### Step 1 — Claim Run + Analyze + One-Command `M intake` + **Gate 1** (`Sandbox 1`, Part A)
1. Run `state ls /miracle-soumya-deepta` + `canvas_read({})`. Claim `<run>` = `/miracle-soumya-deepta/<subject>-<4rand>`, save `<run>/setup/canvas` (`placement_kind`, `group`, `raw_group`) and `<run>/input`.
2. Run `video_audio_analysis(detect_shots=true)` on video/audio (or `view_image` on stills). Extract exact PySceneDetect `start_ms` values.
3. In **Sandbox 1 (CPU)**, run the Verified Checkout Block + **`M intake --input job/raw.mp4 --cut-ms "<start_ms,...>" --normalize auto --out-dir job/intake`**.
4. Inspect `job/intake/cuts_check.jpg` and `job/intake/scouts_grid.jpg` (`view_image`, `high`/`max`) via file-inventory URLs — ALL cuts and ALL shots checked in 2 calls! Save `<run>/source/shot_map` & `<run>/brief/<shot>`, call `credits(op="estimate")`, **STOP Sandbox 1**, and run **Gate 1**!

### Step 2 — One-Command `M prep-batch` + Precision Anchors + **Gate 2** (`Sandbox 1`, Part B)
1. **Code-only `layers`:** Author/derive masks (`M regions` / `M regions --from-target` / `M track --native`), run `M plan --phase offer --preview-dir job/proof`, inspect `proof/look_*.png`, run **Gate 2**, then dispatch + render directly in Sandbox 1 — skip Step 3!
2. **Generated routes (Normal, Pixel-Locked, or Dual):** Run any approved `media_extract(segmentation)` / `alpha` (≤1080p) in `raw_group`, then in ONE Sandbox 1 call run:
   `M prep-batch --source job/intake/master.mp4 --meta job/intake/meta.json --shots <list> --mode <full-frame|window> [--masks K=...] [--protects K=...] [--effects K=...] [--refs ...] --n-anchors 4 --out-dir job/prep`
   Present ONLY `sK_roi.mp4` + `sK_roi_*.png` (and isolated refs) to `raw_group`. Save `<run_slug>` and **STOP Sandbox 1**.
3. Generate Lead Shot's `peak` still FIRST (`P1`, OMIT `aspect_ratio`, `raw_group`) + optional `P_OCC` RGBA shield. Lock with `M lock-kf --precision` (using `--auto-scope` for Normal-only or projected `key_scope`/`key_need`/`key_focus` for Locked/Dual), inspect `zoom.jpg` + `heatmap.png` via file-inventory URLs, and pass **Gate 2** before chaining locked `peak` as `@Image2` (`P2`) into remaining anchors! Batch-lock remaining anchors + `M plan --phase offer/dispatch --guides ...` in one quick script, present ONLY `locked_*.png` in `raw_group`, and **STOP** before video generation!

### Step 3 — Single-Shot Pilot Gate → Remaining Shots (Parallel, Same Engine!) + Optional Topaz Upscale
1. **Multi-shot jobs (2+ shots): Generate ONE Pilot Shot FIRST** (`video_create_edit`, `generate_audio: false`, `raw_group`). Inspect look, gesture/motion fidelity, timing, and resolution. If motion drifted or failed, STOP and fix on that ONE shot before generating Shots `2..N`!
2. Once Pilot passes, fire remaining shots IN PARALLEL on the **EXACT SAME video model** (`raw_group`). If 720p output feeds a 1080p/1440p+ master, run approved parallel `upscale(type="video", model="topaz_proteus_video_upscale")` right after!

### Step 4 — One-Command `M dual-finish` + `M assemble-both` + **Gate 3 Manto Artifact Review** (`Sandbox 2`)
1. Open **Sandbox 2 (CPU)**, run Verified Checkout Block, `sandbox(op="fetch", source={"project": "<run_slug>"})`, fetch candidates, write `takeK.json` receipts (`take`, `model`, `decision_sha256`, `packed_sha256`, `guide_sha256`, `candidate_sha256`), and run ONE batched script:
   - **Dual Delivery (Both Normal + Pixel-Locked — Recommended!):**
     `M dual-finish --source job/prep/sK/sK.mp4 --candidate job/gen_sK.mp4 --candidate-record job/takeK.json --roi-meta job/prep/sK/sK_roi_meta.json --ticket job/ticketK.json --scope-mask job/prep/sK/masks/scope.npy --need-mask job/prep/sK/masks/need.npy --focus-mask job/prep/sK/masks/focus.npy [--protect-mask ...] [--effect-mask ...] --id s0K --label "Shot K" --revision v1 --out-dir job/dual_sK`
     *(Automatically runs 0-credit bilateral Retinex `heal-frames` if any locked shot hits a 1–24 frame temporal flicker/tint spike, and renders 3-way `dual_triage.jpg` + paired `review_normal`/`review_locked` proxies!)*
   - **Single-Mode Fallback:** Use `M finish --mode direct|window [--global-restyle]` (Normal only) or `M smart-seam --strict --archival` + optional `M heal-frames` (Locked only).
   - **Dual Full-Cut Assembly:** Write `job/dual_shots.json` (`{"1": "job/dual_s1/dual_report.json", ...}`) and run:
     `M assemble-both --source job/intake/master.mp4 --meta job/intake/meta.json --shots-json job/dual_shots.json --revision v1 --label "<Subject>" --out-dir job/final`
     *(Splices BOTH `final_normal_v1.mp4` AND `final_locked_v1.mp4` + `final_locked_lossless_v1.mp4` — or clearly labeled `diagnostic_locked_v1.mp4` if any locked shot is still `HOLD` — with exact verified original audio and ready-made `clips.json` + `proxies.json`!)*
2. Inspect `dual_triage.jpg` (`view_image`, `high`) via file-inventory URLs. Confirm `exact_audio_match: true`, `protected_worst == 0`, `exact_decoder_rgb_max_255 == 0`, clean edges, and smooth cuts.
3. **Gate 3 (Dual-Variant Manto Artifact Review):** Load `artifact-page-guide`, present ONLY the comparison proxies from `job/final/proxies.json` to `raw_group`, bind their resolved URLs via `sandbox files` (`assets`) into `bindings.json`, run `M catalog --clips job/final/clips.json --urls job/final/bindings.json --heading "<Subject> · Normal vs Pixel-Locked" --output job/final/artifact/data.json`, and publish `job/final/artifact/studio.html` + `data.json` via `artifact` in the next turn! Post the fenced `csv` block (`Clip,What it shows,Length,Video`). Users can flip between **Normal** and **Pixel-Locked** on the exact same frame (`#swapVariant`), inspect **4× amplified Difference**, zoom up to 8×, and flag specific frames (`view_document` + `M retakes`).
4. **Spotless Delivery & Shutdown:** Present approved deliverable(s) (`final_normal_v1.mp4` and/or `final_locked_v1.mp4` + `final_locked_lossless_v1.mp4` clearly labeled) into `<run>/setup/canvas`, run ONE `video_audio_analysis` verification on the final cut, save `<run>/versions/v1` & `<run>/out`, call `credits(op="usage")` for exact spend transparency, save project, and **STOP Sandbox 2 immediately**.

---

## 8. Complete 15-Vertical Routing Table

Apply Gate 1 choices first; model names below are eligible options, never automatic selection.

| Vertical | Preferred Route | Finisher |
|---|---|---|
| **1. Moving Objects / Animals / Reveals / Big Swaps** | `M intake` → `M prep-batch --mode full-frame` → NB3 2K (`P1`→`P2`, `M lock-kf --precision`) → Pilot then Batch on `seedance_2_5` / `seedance_2_5_flash`+Topaz / `seedance_2_6` / `happywan_preview` / `wan_3_0` / live-schema `muse_video_2` V2V | **`M dual-finish`** (Normal + Pixel-Locked!) |
| **2. Viggle Multi-Person Remake (2–10 Actors)** | `P_CAST` 2×2 sheets + Unique Tags (+ `M sketch`) → staged / `M fuse-keyframes` → `seedance_2_5` / `seedance_2_5_flash`+Topaz / `ltx_2_5_shot_edit` | `M dual-finish` / `M finish --mode direct` |
| **3. Static/Gentle Object, Wardrobe or Garment Print** | Recolor: `M local-fx --mode layers` or `tint` (0 video cr). Folding print: `M local-fx --mode garment --mesh` (0 video cr). New drape ≤10 s: `M prep-batch --refs` + NB3/`seedream-5-5` + `M lock-kf --precision` → `ltx_2_5_shot_edit` | `M local-fx` / `M dual-finish` |
| **4. Faraway / Tiny Target in Wide or 4K Shot** | `M prep-batch --mode window --follow --margin 112 --max-short 720 --force-ar 16:9` → NB3 2K (`M lock-kf --precision`) → `ltx_2_5_shot_edit` 720p | `M dual-finish --mode window` / `M finish --mode window --feather 56` |
| **5. Burned-In Subtitles / UI / Foreground Hands** | `M prep-batch --masks --protects` → NB3 2K (`M lock-kf --precision [--occluder-matte]`) → `ltx_2_5_shot_edit` / `seedance_2_5` | `M dual-finish` (auto-protects foreground!) |
| **6. Previs-to-Live-Action / Anime / Global Restyle** | `P_CAST`/`P7` → `M prep-batch --mode full-frame` → `seedance_2_5`/`happywan_preview`/`ltx_2_5_shot_edit` (or 16:9/9:16 `gemini-omni-1.2-flash`; opt-in `muse_video_2` rebuild for brand-new performance!) | `M finish --global-restyle` (separate take for Muse rebuild) |
| **7. Long-Form (1–5 Min) & >30 s Unbroken Takes** | Parallel cut-aligned shots (same engine!) OR `M cut-windows` → `M last-frame --frame <anchor_from_prev>` → `M stitch-windows --window-audits` | `M assemble-both` + verified exact audio |
| **8. Glass / Transparency / Mirrors / Reflections / Shadows** | Measured glass: `M local-fx --mode glass --transmission-map --refraction` (0 video cr). Planar mirror: `--mode reflection`. Shadow: `--mode shadow`. Dynamic glass swap: generous scope (`--margin-px 28..40`) + `P1`/`P3` → `seedance_2_5`/`happywan_preview`/`seedance_2_5_flash`+Topaz → **`M dual-finish`** (auto harmonic boundary match + 0-credit `heal-frames` on tint bleed!) | `M local-fx` / `M dual-finish` |
| **9. Object Removal (+ Shadows & Reflections)** | Planar static: NB3 `P5` + `M local-fx --mode cleanplate` (0 video cr). Dynamic: clean KFs → `seedance_2_5` / `ltx_2_5_shot_edit` | `M local-fx` / `M dual-finish` |
| **10. Move / Drag / Insert 2D or 3D Object / 3D Text** | Level-2 `M sketch` dashed-circle+arrow (`P_SKETCH`) OR SAM + `P5` / Blender (`gpu`) rough paste ≤720p → `ltx_2_5_compositing` (NO prompt!) | `M finish --mode direct` / `--mode window` |
| **11. Exact Text / Logos / 3D Curved Packaging / Localize** | Planar: `M sketch --coords-out` + RGBA + `M local-fx --mode decal --track-quad` (0 video cr). Curved/packaging: NB3 (`P_WRAP`) or `ideogram-v4.6` (`P4`) + `M lock-kf --precision` → `ltx_2_5_shot_edit` | `M local-fx` / `M dual-finish` |
| **12. Target `#RRGGBB` Matte / Practical Light / Relight** | Code-only `M local-fx --mode layers` (`tint`/`hue`/`light`/`exposure`, 0 video cr) FIRST! Glossy/practical change: NB3 `P_LIGHT` + `M lock-kf --precision --mode lighting` → `ltx_2_5_shot_edit`/`seedance_2_5` (or 16:9/9:16 `gemini-omni-1.2-flash` + `relight-gloss`) | `M local-fx --mode layers` / `M finish [--retinex-detail]` |
| **13. Background Replace / Set Extension** | `media_extract(alpha)` (**≤1080p**) + NB3 `P6` → `M local-fx --mode bg --old-bg --new-bg --wrap 0.16` (0 video cr, continuous float32 alpha; opt ≤720p `ltx_2_5_compositing`) | Continuous float32 alpha |
| **14. Redo Ending, Extend, Reframe & Lip-Sync** | `ltx_2_3_retake` · `ltx_2_3_extend` · `ltx_2_5_reframe` · `media_extract(audio_separation)` + TTS/`seed_audio_1_5` + `lipsync` (`sync-3`; `identify_faces` on multi-person!) + `M mux-stems` | Separate timeline + preserved M&E stems |
| **15. Versioned Retakes, Stacked Edits & 10-Bit/HDR** | `M splice --manifest versions/v<N>.json --shot-audits` (single-shot swap/rollback). Stacked edits: `--archival` lossless parent. HDR: `M intake --normalize keep-10bit` (`libx265`) or `media_extract(hdr)` (+ SDR viewing sibling). | Reuse lossless baseline; verify exact audio |

---

## 9. Precision Prompting Discipline (6 Locks) & All 14 Prompt Templates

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

## 10. State Layout

All project state lives under `<run>` = `/miracle-soumya-deepta/<subject>-<4rand>` (object-keyed; media as `$state:/assets/<id>/url`, `save_to` on generations; never commit job media/links to Git):
- `<run>/about` (title, version, status) · `<run>/input/{request, clip, references, answers/{preservation, generation}}`
- `<run>/setup/{release, canvas, image_model}` · `<run>/source/{analysis, shot_map, metadata}`
- `<run>/brief/<shot>` · `<run>/route/<shot>` · `<run>/estimate/<shot>` · `<run>/cast/<id>`
- `<run>/layers/<shot>/recipe` · `<run>/locks/<shot>` · `<run>/plan/<shot>/{survey, offer, consent, ticket}`
- `<run>/work/<shot>/anchors/<frame>/<pass>` · `<run>/work/<shot>/<take>/{roi_meta, candidate_record, video, dual_report}`
- `<run>/qa/<shot>/<take>` · `<run>/repairs/<shot>/<attempt>` · `<run>/review/<version>/{entries, publications, feedback}`
- `<run>/versions/<version>` (both `normal` & `locked` masters + manifests) · `<run>/out`
