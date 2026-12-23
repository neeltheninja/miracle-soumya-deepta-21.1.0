# Turbo One-Command Recipes (`Miracle Edit 24.0.0`)

Use these four ready-made orchestrators instead of running 15 tiny commands manually. Every orchestrator enforces the exact same native clocks, cryptographic digests, and decoded readback as the low-level commands.

## 1. One-Command Intake (Replaces `probe` + `normalize` + `cut-ms` + `auto-roi --scout-only`)

```sh
M intake --input job/raw.mp4 --cut-ms "3333,7500,11125,20875,24500" --normalize auto --out-dir job/intake
```

Outputs:
- `job/intake/master.mp4` (normalized working master for 8-bit SDR; pauses with `HDR_DECISION_REQUIRED` if HDR/`depth > 8`)
- `job/intake/meta.json` (canonical shot map reconciled from `video_audio_analysis` + luma diff)
- `job/intake/cuts_check.jpg` (side-by-side boundary pairs for every cut)
- `job/intake/scouts_grid.jpg` (all shots in ONE contact sheet — 1 `view_image` call!)
- `job/intake/gate1_shots.csv` & `job/intake/intake.json`

## 2. One-Command Batch Prep (Replaces `isolate` + per-shot `auto-roi` + `regions --from-target` + `project-mask`)

```sh
M prep-batch --source job/intake/master.mp4 --meta job/intake/meta.json --shots 1,2,3,4,5 --mode full-frame --masks 1=job/sam1.mp4 2=job/sam2.mp4 --protects 3=job/guard3.npy --refs job/product.png --n-anchors 4 --out-dir job/prep
```

Outputs `job/prep/prep_manifest.json` with every shot's `roi_video`, `heroes`, `keyframe_times`, `packed_dims`, aligned `scope/need/focus` `.npy` masks, projected keyframe PNG masks (`key_scope/f0000XX.png`), and aspect-matched isolated references.

## 3. One-Command Dual Finish (Normal + Pixel-Locked From ONE Take)

```sh
M dual-finish --source job/s3.mp4 --candidate job/gen_s3.mp4 --id s03 --label "Shot 3" --revision v1 --out-dir job/dual_s3
```

Optional: `--target-mask` and `--protect-mask` take a hosted matte of any size, rate or slightly different frame count, `--roi-meta` places a cropped take, then `--mirror-reach`, `--max-grow`, `--mend A-B`, `--preserve-text`, `--change-threshold`. See [FUSION.md](FUSION.md).

Outputs:
- `normal/` and `locked/`, each with `delivery_web.mp4`, `delivery_lossless.mp4`, `audit.json`, `frames.json`
- `closeups.jpg` (native crops at the riskiest frames) and `dual_triage.jpg`
- `review_normal/` and `review_locked/` with paired `clip.json` and `comparison.mp4`, plus `clips.json` and `proxies.json` for `catalog`
- `dual_report.json` with `status`, `look_at` hints and the full `analysis`

`--classic` runs the 26.0 two-pass route.

## 4. One-Command Dual Assembly + Artifact Packaging

```sh
M assemble-both --source job/intake/master.mp4 --meta job/intake/meta.json --shots-json job/dual_shots.json --revision v1 --label "Glass Laptop Cut" --out-dir job/final
```

Outputs BOTH `final_normal_v1.mp4` (+ lossless + exact audio) AND `final_locked_v1.mp4` / `final_locked_lossless_v1.mp4` (or clearly labeled `diagnostic_locked_v1.mp4` if any locked shot is still `HOLD`), plus `clips.json` & `proxies.json` ready for instant `M catalog` → Manto Artifact publication!
