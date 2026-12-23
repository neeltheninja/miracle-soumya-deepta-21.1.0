# Command reference

Generated from the installed parser. Run from a job directory. Artifacts live outside the release. See FIELD_GUIDE.md for input contracts.

[doctor](#doctor) · [selftest](#selftest) · [probe](#probe) · [normalize](#normalize) · [plan](#plan) · [auto-roi](#auto-roi) · [last-frame](#last-frame) · [cut-windows](#cut-windows) · [stitch-windows](#stitch-windows) · [sketch](#sketch) · [isolate](#isolate) · [lock-kf](#lock-kf) · [fuse-keyframes](#fuse-keyframes) · [regions](#regions) · [track](#track) · [finish](#finish) · [smart-seam](#smart-seam) · [local-fx](#local-fx) · [heal-frames](#heal-frames) · [splice](#splice) · [mux-stems](#mux-stems) · [audit](#audit) · [review](#review) · [catalog](#catalog) · [intake](#intake) · [prep-batch](#prep-batch) · [dual-finish](#dual-finish) · [assemble-both](#assemble-both) · [batch](#batch) · [sheet](#sheet) · [retakes](#retakes)

## doctor

```text
usage: miracle doctor [-h] [--out-json OUT_JSON]

Inspect local media capabilities

options:
  -h, --help           show this help message and exit
  --out-json OUT_JSON
```

## selftest

```text
usage: miracle selftest [-h] [--fast] [--out-json OUT_JSON]

Run portable fixtures

options:
  -h, --help           show this help message and exit
  --fast
  --out-json OUT_JSON
```

## probe

```text
usage: miracle probe [-h] [--out-json OUT_JSON] [--cuts CUTS]
                     [--cut-ms CUT_MS] [--contact-sheet CONTACT_SHEET]
                     input

Measure presentation timestamps, color, tracks and propose cuts

positional arguments:
  input

options:
  -h, --help            show this help message and exit
  --out-json OUT_JSON
  --cuts CUTS
  --cut-ms CUT_MS
  --contact-sheet CONTACT_SHEET
```

## normalize

```text
usage: miracle normalize [-h] --output OUTPUT [--fps FPS] [--keep-10bit]
                         [--tone-map] [--audio {copy,none,aac}]
                         input

Bake orientation, square pixels and CFR. Tone mapping is explicit.

positional arguments:
  input

options:
  -h, --help            show this help message and exit
  --output OUTPUT
  --fps FPS
  --keep-10bit
  --tone-map
  --audio {copy,none,aac}
                        copy all tracks; never silently transcode
```

Defaults: `--audio copy`

## plan

```text
usage: miracle plan [-h] --source SOURCE --brief BRIEF [--roi-meta ROI_META]
                    [--out-json OUT_JSON] [--guides GUIDES [GUIDES ...]]
                    [--phase {survey,offer,dispatch}] [--lead LEAD]
                    [--recipe RECIPE] [--master MASTER] [--consent CONSENT]
                    [--mask MASK] [--witness-mask WITNESS_MASK]
                    [--scope-mask SCOPE_MASK] [--need-mask NEED_MASK]
                    [--effect-mask EFFECT_MASK] [--protect-mask PROTECT_MASK]
                    [--focus-mask FOCUS_MASK] [--board BOARD [BOARD ...]]
                    [--preview-dir PREVIEW_DIR]
                    [--preview-frames PREVIEW_FRAMES]

Validate one brief against one clip. This never sends media.

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --brief BRIEF
  --roi-meta ROI_META
  --out-json OUT_JSON
  --guides GUIDES [GUIDES ...]
  --phase {survey,offer,dispatch}
  --lead LEAD
  --recipe RECIPE
  --master MASTER
  --consent CONSENT
  --mask MASK
  --witness-mask WITNESS_MASK
  --scope-mask SCOPE_MASK
  --need-mask NEED_MASK
  --effect-mask EFFECT_MASK
  --protect-mask PROTECT_MASK
  --focus-mask FOCUS_MASK
  --board BOARD [BOARD ...]
  --preview-dir PREVIEW_DIR
  --preview-frames PREVIEW_FRAMES
```

Defaults: `--phase survey`

## auto-roi

```text
usage: miracle auto-roi [-h] --source SOURCE [--meta META] [--shots SHOTS]
                        [--from-mask FROM_MASK] [--context CONTEXT]
                        [--from-scout-orig FROM_SCOUT_ORIG]
                        [--from-scout-edit FROM_SCOUT_EDIT] [--window WINDOW]
                        [--force-ar FORCE_AR] [--pack-fps PACK_FPS]
                        [--anchor-frames ANCHOR_FRAMES] [--follow]
                        [--scout-only] [--full-frame] [--active-only]
                        [--keep-10bit] [--require-ltx] [--native]
                        [--n-anchors N_ANCHORS] [--max-short MAX_SHORT]
                        [--margin MARGIN] [--pad-min-s PAD_MIN_S]
                        [--out-dir OUT_DIR]

Cut editorial spans; build full shots, native regions or tracking crops

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --meta META
  --shots SHOTS
  --from-mask FROM_MASK
  --context CONTEXT
  --from-scout-orig FROM_SCOUT_ORIG
  --from-scout-edit FROM_SCOUT_EDIT
  --window WINDOW
  --force-ar FORCE_AR
  --pack-fps PACK_FPS
  --anchor-frames ANCHOR_FRAMES
  --follow
  --scout-only
  --full-frame
  --active-only
  --keep-10bit
  --require-ltx
  --native
  --n-anchors N_ANCHORS
  --max-short MAX_SHORT
  --margin MARGIN
  --pad-min-s PAD_MIN_S
  --out-dir OUT_DIR
```

Defaults: `--n-anchors 4`, `--max-short 720`, `--margin 112`, `--out-dir prep`

## last-frame

```text
usage: miracle last-frame [-h] --video VIDEO --output OUTPUT [--frame FRAME]

Read a zero-based index; negative values count from end

options:
  -h, --help       show this help message and exit
  --video VIDEO
  --output OUTPUT
  --frame FRAME
```

Defaults: `--frame -1`

## cut-windows

```text
usage: miracle cut-windows [-h] --source SOURCE
                           [--window-frames WINDOW_FRAMES] [--overlap OVERLAP]
                           [--out-dir OUT_DIR]

Balanced overlapping windows with exact correspondence

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --window-frames WINDOW_FRAMES
  --overlap OVERLAP
  --out-dir OUT_DIR
```

Defaults: `--window-frames 220`, `--overlap 12`, `--out-dir windows`

## stitch-windows

```text
usage: miracle stitch-windows [-h] --source SOURCE --windows-json WINDOWS_JSON
                              --output OUTPUT --clips CLIPS [CLIPS ...]
                              [--archival] [--keep-10bit]
                              [--window-audits WINDOW_AUDITS [WINDOW_AUDITS ...]]
                              [--scope-mask SCOPE_MASK]
                              [--protect-mask PROTECT_MASK]
                              [--need-mask NEED_MASK]
                              [--effect-mask EFFECT_MASK]
                              [--hard-frames HARD_FRAMES] [--report REPORT]
                              [--max-join MAX_JOIN] [--audio {copy,none,aac}]
                              [--join {cut,blend}]

Join aligned windows once at a low-cost matching instant

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --windows-json WINDOWS_JSON
  --output OUTPUT
  --clips CLIPS [CLIPS ...]
  --archival
  --keep-10bit
  --window-audits WINDOW_AUDITS [WINDOW_AUDITS ...]
  --scope-mask SCOPE_MASK
  --protect-mask PROTECT_MASK
  --need-mask NEED_MASK
  --effect-mask EFFECT_MASK
  --hard-frames HARD_FRAMES
  --report REPORT
  --max-join MAX_JOIN
  --audio {copy,none,aac}
                        copy all tracks; never silently transcode
  --join {cut,blend}
```

Defaults: `--max-join 12.0`, `--audio copy`, `--join cut`

## sketch

```text
usage: miracle sketch [-h] [--coords-out COORDS_OUT] [--sketch-out SKETCH_OUT]
                      [--sketch-spec SKETCH_SPEC] [--measure MEASURE]
                      [--out OUT]
                      src

Clean input, separate cue sheet, optional swatch measurements

positional arguments:
  src

options:
  -h, --help            show this help message and exit
  --coords-out COORDS_OUT
  --sketch-out SKETCH_OUT
  --sketch-spec SKETCH_SPEC
  --measure MEASURE
  --out OUT
```

## isolate

```text
usage: miracle isolate [-h] [--preview-jpg PREVIEW_JPG] [--box BOX]
                       [--match-aspect MATCH_ASPECT] [--keep-position]
                       [--alpha-thresh ALPHA_THRESH] [--t T]
                       [--mode {auto,scrub_rgba,flat_lay,crop_box}]
                       src out_rgba

Prepare a flat-lay, RGBA cutout or crop

positional arguments:
  src
  out_rgba

options:
  -h, --help            show this help message and exit
  --preview-jpg PREVIEW_JPG
  --box BOX
  --match-aspect MATCH_ASPECT
  --keep-position
  --alpha-thresh ALPHA_THRESH
  --t T
  --mode {auto,scrub_rgba,flat_lay,crop_box}
```

Defaults: `--alpha-thresh 2`, `--t 22.0`, `--mode auto`

## lock-kf

```text
usage: miracle lock-kf [-h] --output OUTPUT [--edited EDITED]
                       [--parent PARENT] [--lead LEAD]
                       [--focus-mask FOCUS_MASK] [--need-mask NEED_MASK]
                       [--recipe RECIPE] [--precision] [--auto-scope]
                       [--frame FRAME] [--base BASE] [--original ORIGINAL]
                       [--prev-mask PREV_MASK]
                       [--occluder-matte OCCLUDER_MATTE]
                       [--edit-mask EDIT_MASK] [--effect-mask EFFECT_MASK]
                       [--protect-mask PROTECT_MASK] [--roi-meta ROI_META]
                       [--config CONFIG] [--report REPORT]
                       [--mask-out MASK_OUT] [--zoom ZOOM] [--heatmap HEATMAP]
                       [--retinex-detail] [--mirror-reach] [--allow-identical]
                       [--mode {object,surface,lighting,quad,global}]

Check registration and write a measured, native-size keyframe

options:
  -h, --help            show this help message and exit
  --output OUTPUT
  --edited EDITED
  --parent PARENT
  --lead LEAD
  --focus-mask FOCUS_MASK
  --need-mask NEED_MASK
  --recipe RECIPE
  --precision
  --auto-scope
  --frame FRAME
  --base BASE
  --original ORIGINAL
  --prev-mask PREV_MASK
  --occluder-matte OCCLUDER_MATTE
  --edit-mask EDIT_MASK
  --effect-mask EFFECT_MASK
  --protect-mask PROTECT_MASK
  --roi-meta ROI_META
  --config CONFIG
  --report REPORT
  --mask-out MASK_OUT
  --zoom ZOOM
  --heatmap HEATMAP
  --retinex-detail
  --mirror-reach
  --allow-identical
  --mode {object,surface,lighting,quad,global}
```

Defaults: `--mode object`

## fuse-keyframes

```text
usage: miracle fuse-keyframes [-h] --base BASE --output OUTPUT
                              [--mask-out MASK_OUT] [--report REPORT] --edits
                              EDITS [EDITS ...] [--masks MASKS [MASKS ...]]

Join non-overlapping locked PNG layers

options:
  -h, --help            show this help message and exit
  --base BASE
  --output OUTPUT
  --mask-out MASK_OUT
  --report REPORT
  --edits EDITS [EDITS ...]
  --masks MASKS [MASKS ...]
```

## regions

```text
usage: miracle regions [-h] --source SOURCE --output OUTPUT [--spec SPEC]
                       [--project-mask PROJECT_MASK] [--roi-meta ROI_META]
                       [--from-target FROM_TARGET]
                       [--protect-mask PROTECT_MASK] [--margin-px MARGIN_PX]
                       [--focus-px FOCUS_PX] [--erode-px ERODE_PX]
                       [--report REPORT] [--preview PREVIEW]
                       [--hard-frames HARD_FRAMES] [--binary]
                       [--scope-mask SCOPE_MASK] [--snap-radius SNAP_RADIUS]
                       [--reference-frame REFERENCE_FRAME]
                       [--edge-width EDGE_WIDTH]

Make an independent editable region or witness track from authored keys

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --output OUTPUT
  --spec SPEC
  --project-mask PROJECT_MASK
  --roi-meta ROI_META
  --from-target FROM_TARGET
  --protect-mask PROTECT_MASK
  --margin-px MARGIN_PX
  --focus-px FOCUS_PX
  --erode-px ERODE_PX
  --report REPORT
  --preview PREVIEW
  --hard-frames HARD_FRAMES
  --binary
  --scope-mask SCOPE_MASK
  --snap-radius SNAP_RADIUS
  --reference-frame REFERENCE_FRAME
  --edge-width EDGE_WIDTH
```

Defaults: `--margin-px 28`, `--focus-px 10`, `--erode-px 4`, `--edge-width 1.35`

## track

```text
usage: miracle track [-h] --source SOURCE --seeds SEEDS --output OUTPUT
                     [--report REPORT] [--hidden HIDDEN]
                     [--scope-mask SCOPE_MASK] [--protect-mask PROTECT_MASK]
                     [--native] [--max-gap MAX_GAP] [--side SIDE]

Bidirectional soft mask propagation from short-interval anchor mattes

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --seeds SEEDS
  --output OUTPUT
  --report REPORT
  --hidden HIDDEN
  --scope-mask SCOPE_MASK
  --protect-mask PROTECT_MASK
  --native
  --max-gap MAX_GAP
  --side SIDE
```

Defaults: `--max-gap 24`, `--side 720`

## finish

```text
usage: miracle finish [-h] --source SOURCE --out-dir OUT_DIR
                      [--audio {copy,none,aac}] [--scope-mask SCOPE_MASK]
                      [--need-mask NEED_MASK] [--effect-mask EFFECT_MASK]
                      [--protect-mask PROTECT_MASK]
                      [--hard-frames HARD_FRAMES] [--ticket TICKET] [--quick]
                      [--archival] [--keep-10bit] [--strict] [--compare]
                      [--overwrite] [--albedo-mode] [--crf CRF]
                      [--temporal TEMPORAL] [--restore-detail RESTORE_DETAIL]
                      [--max-drift MAX_DRIFT] [--min-change MIN_CHANGE]
                      --candidate CANDIDATE [--roi-meta ROI_META] [--roi ROI]
                      [--active-span ACTIVE_SPAN] [--anchor ANCHOR]
                      [--extra EXTRA [EXTRA ...]] [--mode {direct,window}]
                      [--witness-mask WITNESS_MASK] [--focus-mask FOCUS_MASK]
                      [--candidate-record CANDIDATE_RECORD] [--global-restyle]
                      [--match-grade] [--retinex-detail] [--mirror-reach]
                      [--full-frame-cand] [--preserve-text] [--no-ecc]
                      [--candidate-as-source] [--localize] [--no-grade]
                      [--allow-resize] [--no-harmonize]
                      [--caption-band CAPTION_BAND]
                      [--scope-taper SCOPE_TAPER] [--trim-pad TRIM_PAD]
                      [--minimum MINIMUM] [--split-min-frac SPLIT_MIN_FRAC]
                      [--feather FEATHER] [--push PUSH] [--reach REACH]
                      [--taper TAPER] [--seam-limit SEAM_LIMIT]
                      [--change-threshold CHANGE_THRESHOLD]
                      [--timing {auto,exact,uniform,stretch,content}]

Conform a candidate without a moving silhouette seam

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --out-dir OUT_DIR
  --audio {copy,none,aac}
                        copy all tracks; never silently transcode
  --scope-mask SCOPE_MASK
  --need-mask NEED_MASK
  --effect-mask EFFECT_MASK
  --protect-mask PROTECT_MASK
  --hard-frames HARD_FRAMES
  --ticket TICKET
  --quick
  --archival
  --keep-10bit
  --strict
  --compare
  --overwrite
  --albedo-mode
  --crf CRF
  --temporal TEMPORAL
  --restore-detail RESTORE_DETAIL
  --max-drift MAX_DRIFT
  --min-change MIN_CHANGE
  --candidate CANDIDATE
  --roi-meta ROI_META
  --roi ROI
  --active-span ACTIVE_SPAN
  --anchor ANCHOR
  --extra EXTRA [EXTRA ...]
  --mode {direct,window}
  --witness-mask WITNESS_MASK
  --focus-mask FOCUS_MASK
  --candidate-record CANDIDATE_RECORD
  --global-restyle
  --match-grade
  --retinex-detail
  --mirror-reach
  --full-frame-cand
  --preserve-text
  --no-ecc
  --candidate-as-source
  --localize
  --no-grade
  --allow-resize
  --no-harmonize
  --caption-band CAPTION_BAND
  --scope-taper SCOPE_TAPER
  --trim-pad TRIM_PAD
  --minimum MINIMUM
  --split-min-frac SPLIT_MIN_FRAC
  --feather FEATHER
  --push PUSH
  --reach REACH
  --taper TAPER
  --seam-limit SEAM_LIMIT
  --change-threshold CHANGE_THRESHOLD
  --timing {auto,exact,uniform,stretch,content}
```

Defaults: `--audio copy`, `--crf 14`, `--temporal 0.4`, `--restore-detail 0.5`, `--max-drift 12.0`, `--min-change 3.0`, `--caption-band (0.62, 1.0)`, `--minimum 6`, `--feather 56`, `--push 18`, `--reach 32`, `--taper 22`, `--seam-limit 18.0`, `--timing auto`

## smart-seam

```text
usage: miracle smart-seam [-h] --source SOURCE --out-dir OUT_DIR
                          [--audio {copy,none,aac}] [--scope-mask SCOPE_MASK]
                          [--need-mask NEED_MASK] [--effect-mask EFFECT_MASK]
                          [--protect-mask PROTECT_MASK]
                          [--hard-frames HARD_FRAMES] [--ticket TICKET]
                          [--quick] [--archival] [--keep-10bit] [--strict]
                          [--compare] [--overwrite] [--albedo-mode]
                          [--crf CRF] [--temporal TEMPORAL]
                          [--restore-detail RESTORE_DETAIL]
                          [--max-drift MAX_DRIFT] [--min-change MIN_CHANGE]
                          --candidate CANDIDATE [--roi-meta ROI_META]
                          [--roi ROI] [--active-span ACTIVE_SPAN]
                          [--anchor ANCHOR] [--extra EXTRA [EXTRA ...]]
                          [--mode {direct,window}]
                          [--witness-mask WITNESS_MASK]
                          [--focus-mask FOCUS_MASK]
                          [--candidate-record CANDIDATE_RECORD]
                          [--global-restyle] [--match-grade]
                          [--retinex-detail] [--mirror-reach]
                          [--full-frame-cand] [--preserve-text] [--no-ecc]
                          [--candidate-as-source] [--localize] [--no-grade]
                          [--allow-resize] [--no-harmonize]
                          [--caption-band CAPTION_BAND]
                          [--scope-taper SCOPE_TAPER] [--trim-pad TRIM_PAD]
                          [--minimum MINIMUM]
                          [--split-min-frac SPLIT_MIN_FRAC]
                          [--feather FEATHER] [--push PUSH] [--reach REACH]
                          [--taper TAPER] [--seam-limit SEAM_LIMIT]
                          [--change-threshold CHANGE_THRESHOLD]
                          [--timing {auto,exact,uniform,stretch,content}]

Blend outward on stable material; optional native protected areas

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --out-dir OUT_DIR
  --audio {copy,none,aac}
                        copy all tracks; never silently transcode
  --scope-mask SCOPE_MASK
  --need-mask NEED_MASK
  --effect-mask EFFECT_MASK
  --protect-mask PROTECT_MASK
  --hard-frames HARD_FRAMES
  --ticket TICKET
  --quick
  --archival
  --keep-10bit
  --strict
  --compare
  --overwrite
  --albedo-mode
  --crf CRF
  --temporal TEMPORAL
  --restore-detail RESTORE_DETAIL
  --max-drift MAX_DRIFT
  --min-change MIN_CHANGE
  --candidate CANDIDATE
  --roi-meta ROI_META
  --roi ROI
  --active-span ACTIVE_SPAN
  --anchor ANCHOR
  --extra EXTRA [EXTRA ...]
  --mode {direct,window}
  --witness-mask WITNESS_MASK
  --focus-mask FOCUS_MASK
  --candidate-record CANDIDATE_RECORD
  --global-restyle
  --match-grade
  --retinex-detail
  --mirror-reach
  --full-frame-cand
  --preserve-text
  --no-ecc
  --candidate-as-source
  --localize
  --no-grade
  --allow-resize
  --no-harmonize
  --caption-band CAPTION_BAND
  --scope-taper SCOPE_TAPER
  --trim-pad TRIM_PAD
  --minimum MINIMUM
  --split-min-frac SPLIT_MIN_FRAC
  --feather FEATHER
  --push PUSH
  --reach REACH
  --taper TAPER
  --seam-limit SEAM_LIMIT
  --change-threshold CHANGE_THRESHOLD
  --timing {auto,exact,uniform,stretch,content}
```

Defaults: `--audio copy`, `--crf 14`, `--temporal 0.4`, `--restore-detail 0.5`, `--max-drift 12.0`, `--min-change 3.0`, `--caption-band (0.62, 1.0)`, `--minimum 6`, `--feather 56`, `--push 18`, `--reach 32`, `--taper 22`, `--seam-limit 18.0`, `--timing auto`

## local-fx

```text
usage: miracle local-fx [-h] --source SOURCE --out-dir OUT_DIR
                        [--audio {copy,none,aac}] [--scope-mask SCOPE_MASK]
                        [--need-mask NEED_MASK] [--effect-mask EFFECT_MASK]
                        [--protect-mask PROTECT_MASK]
                        [--hard-frames HARD_FRAMES] [--ticket TICKET]
                        [--quick] [--archival] [--keep-10bit] [--strict]
                        [--compare] [--overwrite] [--albedo-mode] [--crf CRF]
                        [--temporal TEMPORAL]
                        [--restore-detail RESTORE_DETAIL]
                        [--max-drift MAX_DRIFT] [--min-change MIN_CHANGE]
                        --mode
                        {bg,cleanplate,decal,gain,garment,glass,layers,reflection,relight-gloss,shadow,tint}
                        [--recipe RECIPE] [--chroma-margin] [--mask MASK]
                        [--new-bg NEW_BG] [--old-bg OLD_BG]
                        [--amodal-plate AMODAL_PLATE] [--candidate CANDIDATE]
                        [--hex-color HEX_COLOR] [--decal-png DECAL_PNG]
                        [--quad QUAD] [--quad-track QUAD_TRACK] [--mesh MESH]
                        [--source-quad SOURCE_QUAD] [--refraction REFRACTION]
                        [--transmission TRANSMISSION]
                        [--transmission-map TRANSMISSION_MAP]
                        [--hidden HIDDEN] [--whole] [--preserve-steam]
                        [--track-quad] [--shading] [--static-plate]
                        [--straight] [--glass-only] [--flat-glass] [--ev EV]
                        [--wrap WRAP] [--decontam DECONTAM]
                        [--roughness ROUGHNESS] [--strength STRENGTH]
                        [--refine REFINE] [--softness SOFTNESS]
                        [--opacity OPACITY] [--reference-l REFERENCE_L]

Linear operators for color, garments, glass, shadows and registered plates

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --out-dir OUT_DIR
  --audio {copy,none,aac}
                        copy all tracks; never silently transcode
  --scope-mask SCOPE_MASK
  --need-mask NEED_MASK
  --effect-mask EFFECT_MASK
  --protect-mask PROTECT_MASK
  --hard-frames HARD_FRAMES
  --ticket TICKET
  --quick
  --archival
  --keep-10bit
  --strict
  --compare
  --overwrite
  --albedo-mode
  --crf CRF
  --temporal TEMPORAL
  --restore-detail RESTORE_DETAIL
  --max-drift MAX_DRIFT
  --min-change MIN_CHANGE
  --mode {bg,cleanplate,decal,gain,garment,glass,layers,reflection,relight-gloss,shadow,tint}
  --recipe RECIPE
  --chroma-margin
  --mask MASK
  --new-bg NEW_BG
  --old-bg OLD_BG
  --amodal-plate AMODAL_PLATE
  --candidate CANDIDATE
  --hex-color HEX_COLOR
  --decal-png DECAL_PNG
  --quad QUAD
  --quad-track QUAD_TRACK
  --mesh MESH
  --source-quad SOURCE_QUAD
  --refraction REFRACTION
  --transmission TRANSMISSION
  --transmission-map TRANSMISSION_MAP
  --hidden HIDDEN
  --whole
  --preserve-steam
  --track-quad
  --shading
  --static-plate
  --straight
  --glass-only
  --flat-glass
  --ev EV
  --wrap WRAP
  --decontam DECONTAM
  --roughness ROUGHNESS
  --strength STRENGTH
  --refine REFINE
  --softness SOFTNESS
  --opacity OPACITY
  --reference-l REFERENCE_L
```

Defaults: `--audio copy`, `--crf 14`, `--temporal 0.4`, `--restore-detail 0.5`, `--max-drift 12.0`, `--min-change 3.0`, `--decontam 0.45`, `--roughness 2.0`, `--strength 0.4`, `--opacity 1.0`

## heal-frames

```text
usage: miracle heal-frames [-h] --source SOURCE --out-dir OUT_DIR
                           [--audio {copy,none,aac}] [--scope-mask SCOPE_MASK]
                           [--need-mask NEED_MASK] [--effect-mask EFFECT_MASK]
                           [--protect-mask PROTECT_MASK]
                           [--hard-frames HARD_FRAMES] [--ticket TICKET]
                           [--quick] [--archival] [--keep-10bit] [--strict]
                           [--compare] [--overwrite] [--albedo-mode]
                           [--crf CRF] [--temporal TEMPORAL]
                           [--restore-detail RESTORE_DETAIL]
                           [--max-drift MAX_DRIFT] [--min-change MIN_CHANGE]
                           --candidate CANDIDATE [--frames FRAMES]
                           [--from-audit FROM_AUDIT] [--mode {chroma,full}]
                           [--strength STRENGTH]

Zero-credit motion-compensated temporal spike & tint-bleed repair inside
approved scope

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --out-dir OUT_DIR
  --audio {copy,none,aac}
                        copy all tracks; never silently transcode
  --scope-mask SCOPE_MASK
  --need-mask NEED_MASK
  --effect-mask EFFECT_MASK
  --protect-mask PROTECT_MASK
  --hard-frames HARD_FRAMES
  --ticket TICKET
  --quick
  --archival
  --keep-10bit
  --strict
  --compare
  --overwrite
  --albedo-mode
  --crf CRF
  --temporal TEMPORAL
  --restore-detail RESTORE_DETAIL
  --max-drift MAX_DRIFT
  --min-change MIN_CHANGE
  --candidate CANDIDATE
  --frames FRAMES
  --from-audit FROM_AUDIT
  --mode {chroma,full}
  --strength STRENGTH
```

Defaults: `--audio copy`, `--crf 14`, `--temporal 0.4`, `--restore-detail 0.5`, `--max-drift 12.0`, `--min-change 3.0`, `--mode chroma`, `--strength 1.0`

## splice

```text
usage: miracle splice [-h] --source SOURCE --meta META --output OUTPUT
                      [--manifest MANIFEST] [--save-manifest SAVE_MANIFEST]
                      [--report REPORT]
                      [--shot-audits SHOT_AUDITS [SHOT_AUDITS ...]]
                      [--edits EDITS [EDITS ...]] [--archival]
                      [--force-render] [--convert] [--diagnostic]
                      [--allow-mixed-engines] [--crf CRF]
                      [--audio {copy,none,aac}]

Build a new version or replace selected shot IDs

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --meta META
  --output OUTPUT
  --manifest MANIFEST
  --save-manifest SAVE_MANIFEST
  --report REPORT
  --shot-audits SHOT_AUDITS [SHOT_AUDITS ...]
  --edits EDITS [EDITS ...]
  --archival
  --force-render
  --convert
  --diagnostic
  --allow-mixed-engines
  --crf CRF
  --audio {copy,none,aac}
                        copy all tracks; never silently transcode
```

Defaults: `--crf 14`, `--audio copy`

## mux-stems

```text
usage: miracle mux-stems [-h] --video VIDEO --voice VOICE --output OUTPUT
                         [--background BACKGROUND] [--voice-gain VOICE_GAIN]
                         [--bg-gain BG_GAIN] [--offset-ms OFFSET_MS]

Mix an intended replacement voice and optional bed while copying picture

options:
  -h, --help            show this help message and exit
  --video VIDEO
  --voice VOICE
  --output OUTPUT
  --background BACKGROUND
  --voice-gain VOICE_GAIN
  --bg-gain BG_GAIN
  --offset-ms OFFSET_MS
```

Defaults: `--voice-gain 1.0`, `--bg-gain 1.0`

## audit

```text
usage: miracle audit [-h] --source SOURCE --candidate CANDIDATE --out-dir
                     OUT_DIR [--hard-frames HARD_FRAMES]
                     [--scope-mask SCOPE_MASK] [--need-mask NEED_MASK]
                     [--effect-mask EFFECT_MASK] [--protect-mask PROTECT_MASK]
                     [--quick] [--exact] [--local]
                     [--transition-report TRANSITION_REPORT]
                     [--decisions DECISIONS] [--audio {copy,none,aac}]
                     [--max-drift MAX_DRIFT] [--min-change MIN_CHANGE]

Inspect decoded delivery with independent witnesses

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --candidate CANDIDATE
  --out-dir OUT_DIR
  --hard-frames HARD_FRAMES
  --scope-mask SCOPE_MASK
  --need-mask NEED_MASK
  --effect-mask EFFECT_MASK
  --protect-mask PROTECT_MASK
  --quick
  --exact
  --local
  --transition-report TRANSITION_REPORT
  --decisions DECISIONS
  --audio {copy,none,aac}
                        copy all tracks; never silently transcode
  --max-drift MAX_DRIFT
  --min-change MIN_CHANGE
```

Defaults: `--audio copy`, `--max-drift 12.0`, `--min-change 3.0`

## review

```text
usage: miracle review [-h] --source SOURCE --candidate CANDIDATE --out-dir
                      OUT_DIR [--side SIDE] [--hard-frames HARD_FRAMES]
                      [--audit AUDIT] [--meta META] [--webm] [--label LABEL]
                      [--id ID] [--revision REVISION] [--variant VARIANT]
                      [--pair PAIR] [--master-audit MASTER_AUDIT]

Prepare a single-clock proxy for Manto Artifacts

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --candidate CANDIDATE
  --out-dir OUT_DIR
  --side SIDE
  --hard-frames HARD_FRAMES
  --audit AUDIT
  --meta META
  --webm
  --label LABEL
  --id ID
  --revision REVISION
  --variant VARIANT
  --pair PAIR
  --master-audit MASTER_AUDIT
```

Defaults: `--side 960`, `--label Shot comparison`, `--id shot-1`, `--revision v1`

## catalog

```text
usage: miracle catalog [-h] --clips CLIPS --urls URLS --output OUTPUT
                       [--heading HEADING]

Bind portable review descriptions to hosted proxy URLs

options:
  -h, --help         show this help message and exit
  --clips CLIPS
  --urls URLS
  --output OUTPUT
  --heading HEADING
```

Defaults: `--heading Shot review`

## intake

```text
usage: miracle intake [-h] --input INPUT [--cuts CUTS] [--cut-ms CUT_MS]
                      [--normalize {auto,keep-10bit,tone-map,none}]
                      [--out-dir OUT_DIR] [--audio {copy,none,aac}]

One-command ingest: probe, optional SDR normalize, canonical cut sheet, scouts
grid & Gate 1 CSV

options:
  -h, --help            show this help message and exit
  --input INPUT
  --cuts CUTS
  --cut-ms CUT_MS
  --normalize {auto,keep-10bit,tone-map,none}
  --out-dir OUT_DIR
  --audio {copy,none,aac}
                        copy all tracks; never silently transcode
```

Defaults: `--normalize auto`, `--out-dir intake`, `--audio copy`

## prep-batch

```text
usage: miracle prep-batch [-h] --source SOURCE --meta META --shots SHOTS
                          [--mode {full-frame,window}]
                          [--masks MASKS [MASKS ...]]
                          [--protects PROTECTS [PROTECTS ...]]
                          [--effects EFFECTS [EFFECTS ...]]
                          [--refs REFS [REFS ...]] [--force-ar FORCE_AR]
                          [--pack-fps PACK_FPS] [--follow] [--require-ltx]
                          [--native] [--n-anchors N_ANCHORS]
                          [--max-short MAX_SHORT] [--margin MARGIN]
                          [--pad-min-s PAD_MIN_S] [--margin-px MARGIN_PX]
                          [--focus-px FOCUS_PX] [--erode-px ERODE_PX]
                          [--out-dir OUT_DIR]

One-command batch prep: isolate refs, auto-roi, aligned masks & projected
anchor masks

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --meta META
  --shots SHOTS
  --mode {full-frame,window}
  --masks MASKS [MASKS ...]
  --protects PROTECTS [PROTECTS ...]
  --effects EFFECTS [EFFECTS ...]
  --refs REFS [REFS ...]
  --force-ar FORCE_AR
  --pack-fps PACK_FPS
  --follow
  --require-ltx
  --native
  --n-anchors N_ANCHORS
  --max-short MAX_SHORT
  --margin MARGIN
  --pad-min-s PAD_MIN_S
  --margin-px MARGIN_PX
  --focus-px FOCUS_PX
  --erode-px ERODE_PX
  --out-dir OUT_DIR
```

Defaults: `--mode full-frame`, `--n-anchors 4`, `--max-short 720`, `--margin 112`, `--margin-px 28`, `--focus-px 10`, `--erode-px 4`, `--out-dir prep`

## dual-finish

```text
usage: miracle dual-finish [-h] --source SOURCE --out-dir OUT_DIR
                           [--audio {copy,none,aac}] [--scope-mask SCOPE_MASK]
                           [--need-mask NEED_MASK] [--effect-mask EFFECT_MASK]
                           [--protect-mask PROTECT_MASK]
                           [--hard-frames HARD_FRAMES] [--ticket TICKET]
                           [--quick] [--archival] [--keep-10bit] [--strict]
                           [--compare] [--overwrite] [--albedo-mode]
                           [--crf CRF] [--temporal TEMPORAL]
                           [--restore-detail RESTORE_DETAIL]
                           [--max-drift MAX_DRIFT] [--min-change MIN_CHANGE]
                           --candidate CANDIDATE [--roi-meta ROI_META]
                           [--witness-mask WITNESS_MASK]
                           [--focus-mask FOCUS_MASK]
                           [--candidate-record CANDIDATE_RECORD]
                           [--target-mask TARGET_MASK]
                           [--mode {direct,window}]
                           [--timing {auto,exact,uniform,content}]
                           [--no-grade] [--match-grade] [--preserve-text]
                           [--mirror-reach] [--full-frame-cand]
                           [--retinex-detail] [--allow-resize]
                           [--no-harmonize] [--no-auto-heal] [--classic]
                           [--no-bend] [--no-texture] [--workers WORKERS]
                           [--max-grow MAX_GROW] [--model MODEL] [--mend MEND]
                           [--caption-band CAPTION_BAND] [--feather FEATHER]
                           [--push PUSH] [--reach REACH] [--taper TAPER]
                           [--scope-taper SCOPE_TAPER]
                           [--seam-limit SEAM_LIMIT] [--minimum MINIMUM]
                           [--trim-pad TRIM_PAD] [--anchor-mix ANCHOR_MIX]
                           [--margin-px MARGIN_PX]
                           [--change-threshold CHANGE_THRESHOLD] [--id ID]
                           [--label LABEL] [--revision REVISION]

Render BOTH Normal AND Pixel-Locked outputs from one candidate + auto 0-credit
heal + paired Artifact review

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --out-dir OUT_DIR
  --audio {copy,none,aac}
                        copy all tracks; never silently transcode
  --scope-mask SCOPE_MASK
  --need-mask NEED_MASK
  --effect-mask EFFECT_MASK
  --protect-mask PROTECT_MASK
  --hard-frames HARD_FRAMES
  --ticket TICKET
  --quick
  --archival
  --keep-10bit
  --strict
  --compare
  --overwrite
  --albedo-mode
  --crf CRF
  --temporal TEMPORAL
  --restore-detail RESTORE_DETAIL
  --max-drift MAX_DRIFT
  --min-change MIN_CHANGE
  --candidate CANDIDATE
  --roi-meta ROI_META
  --witness-mask WITNESS_MASK
  --focus-mask FOCUS_MASK
  --candidate-record CANDIDATE_RECORD
  --target-mask TARGET_MASK
  --mode {direct,window}
  --timing {auto,exact,uniform,content}
  --no-grade
  --match-grade
  --preserve-text
  --mirror-reach
  --full-frame-cand
  --retinex-detail
  --allow-resize
  --no-harmonize
  --no-auto-heal
  --classic
  --no-bend
  --no-texture
  --workers WORKERS
  --max-grow MAX_GROW
  --model MODEL
  --mend MEND
  --caption-band CAPTION_BAND
  --feather FEATHER
  --push PUSH
  --reach REACH
  --taper TAPER
  --scope-taper SCOPE_TAPER
  --seam-limit SEAM_LIMIT
  --minimum MINIMUM
  --trim-pad TRIM_PAD
  --anchor-mix ANCHOR_MIX
  --margin-px MARGIN_PX
  --change-threshold CHANGE_THRESHOLD
  --id ID
  --label LABEL
  --revision REVISION
```

Defaults: `--audio copy`, `--crf 14`, `--temporal 0.4`, `--restore-detail 0.5`, `--max-drift 12.0`, `--min-change 3.0`, `--mode direct`, `--timing auto`, `--caption-band (0.62, 0.96)`, `--feather 56`, `--push 18`, `--reach 32`, `--taper 20`, `--seam-limit 18.0`, `--minimum 28`, `--margin-px 28`, `--id shot-1`, `--label Shot 1`, `--revision v1`

## assemble-both

```text
usage: miracle assemble-both [-h] --source SOURCE --meta META --shots-json
                             SHOTS_JSON [--revision REVISION] [--label LABEL]
                             [--out-dir OUT_DIR] [--allow-mixed-engines]
                             [--audio {copy,none,aac}]

Splice BOTH Normal AND Pixel-Locked full cuts (with diagnostic fallback) +
paired Artifact catalog inputs

options:
  -h, --help            show this help message and exit
  --source SOURCE
  --meta META
  --shots-json SHOTS_JSON
  --revision REVISION
  --label LABEL
  --out-dir OUT_DIR
  --allow-mixed-engines
  --audio {copy,none,aac}
                        copy all tracks; never silently transcode
```

Defaults: `--revision v1`, `--label Full Cut`, `--out-dir final`, `--audio copy`

## batch

```text
usage: miracle batch [-h] --recipe RECIPE --report REPORT [--check-only]

Run a local recipe, stopping at the first rejected stage

options:
  -h, --help       show this help message and exit
  --recipe RECIPE
  --report REPORT
  --check-only
```

## sheet

```text
usage: miracle sheet [-h] --clips CLIPS --urls URLS --output OUTPUT
                     [--heading HEADING]

Build a Manto review sheet payload for shots and stills

options:
  -h, --help         show this help message and exit
  --clips CLIPS
  --urls URLS
  --output OUTPUT
  --heading HEADING
```

Defaults: `--heading Miracle Edit · Shot review`

## retakes

```text
usage: miracle retakes [-h] --catalog CATALOG --answers ANSWERS --output
                       OUTPUT --artifact-id ARTIFACT_ID --catalog-sha256
                       CATALOG_SHA256 --version VERSION

Validate selected shot revisions; no automatic generation

options:
  -h, --help            show this help message and exit
  --catalog CATALOG
  --answers ANSWERS
  --output OUTPUT
  --artifact-id ARTIFACT_ID
  --catalog-sha256 CATALOG_SHA256
  --version VERSION
```

The shell runner additionally supports `bash run.sh lab OUTPUT [--case glass|cloth|both] [--width 640] [--frames 48]`.
