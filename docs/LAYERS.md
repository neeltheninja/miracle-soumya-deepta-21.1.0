# Editable light and color, without synthesizing video

## A complete local path

Use this first when the geometry and source performance must remain and the requested result can be obtained by changing measured source material. No video generator, image model, paid segmentation or AI upscale is needed if the user supplies sufficient footage and local controls. The dependency environment is pinned and the kit makes no model calls. Processing, storage and assistant time are not free by implication. The workflow remains equally explicit on a three-second shot or a longer sequence.

Keep the native shot beside `brief.json`, `grade.json`, `scope.npy`, `need.npy`, `sleeves.npy`, `hands.npy` and `wall.npy`. Use shot-local fields, review them before binding, and adapt the illustrative keys to actual motion. Make all paths relative to the recipe. The two groups below deliberately have independent masks. They are editable numerical adjustments, not separately flattened H.264 passes.

```json
{"operation":"layers","target":"wool coat and rear wall","change":"teal dyed coat, warm wall practical","preserve":"hand, strap, person, lamp hardware, camera and sound","generation":"code_only","preservation":"pixel_locked","risks":["hand"],"reviewed_scope":true,"hard_frames":[0,12,23]}
```

```json
{
  "version":1,
  "layers":[
    {"name":"Dye the two panels together","mask":"sleeves.npy","preserve_glints":true,
     "ops":[{"op":"tint","color":"#176C69","reference_l":0.48},{"op":"contrast","amount":1.04,"pivot":0.18}]},
    {"name":"Warm practical on the wall","mask":"wall.npy","opacity":0.64,
     "ops":[{"op":"light","position":{"0":[0.27,0.38],"23":[0.42,0.4]},"radius":[0.2,0.36],"ev":{"0":0.12,"12":0.47,"23":0.25},"color":"#FFE1B8"}]}
  ]
}
```

```sh
M plan --phase offer --source shot.mp4 --brief brief.json --recipe grade.json --scope-mask scope.npy --need-mask need.npy --protect-mask hands.npy --preview-dir proof1 --preview-frames 0,12,23 --out-json offer.json
```

Inspect full `look_*.png` and close crops for the approved color target, both panels, wall and foreground. The preview runs the same ordered recipe on the source clock including temporal state. It is not a promise that uninspected frames are correct. Show Gate 2 and record the actual decision. For an explicitly changing receiver use `--effect-mask` on both plan phases and execution. For the above two primary targets place separate positive sample patches on each in `need.npy`. Do not use overlapping anti-aliased fields as hard permission. A single control image cannot follow a moving body.

```sh
M plan --phase dispatch --source shot.mp4 --brief brief.json --recipe grade.json --scope-mask scope.npy --need-mask need.npy --protect-mask hands.npy --consent consent.json --out-json ticket.json
M local-fx --mode layers --source shot.mp4 --recipe grade.json --scope-mask scope.npy --need-mask need.npy --protect-mask hands.npy --ticket ticket.json --strict --archival --hard-frames 0,12,23 --out-dir render1
```

For **Normal local work**, record `preservation: normal`, omit `--strict` and `--scope-mask` from the equivalent plan and render, but retain `--archival` and requested masks. A deliberate whole-frame exposure uses a group with `whole:true` in place of its mask, `whole:true` in the brief and `--whole` on the render. Do not make everything global because one matte could not be produced. For a standalone still with no hosted edit set single-frame keys only. Example: `M lock-kf --precision --original photo.png --base photo.png --recipe still.json --mode surface --edit-mask permission.png --need-mask logo.png --output version.png --mask-out cumulative.png --heatmap heat.png --zoom zoom.jpg --report still-report.json`. A still uses its own source SHA, not the SHA of a video from which it was taken. For a uniform whole-image local grade use `--mode global` and omit local masks.

## Group data model

- Root: `version:1`, `layers` an ordered list of 1–32 groups, optional exact `frames` and `source_sha256` for explicit binding. Include a unique `name`, `mask` or `whole:true`, and nonempty `ops` in each group. Use `enabled:false` to mute while retaining the original recipe. A missing required input is never treated as a global adjustment. Keep all referenced files with the recipe. `required` defaults to true; a required group that makes no effective change is a hold. Add a positive witness for each intended visible effect. Controls are real artwork/measurements, not URLs or executable snippets. Public examples are schematic and contain no customer assets.
- `span:[start,stop]` uses native local frames, stop exclusive. `opacity` in 0..1. Put multiple adjustments inside one group if they operate on a single partially visible source layer. The group applies its combined delta once. Do not multiply an alpha three times by placing identical holdouts at nested levels. A separate group is evaluated on the result of the previous group unless explicitly given a reference `plate`. Unchanged pixels originate in the source, not an RGB round trip through the whole image. Save a fresh JSON version for each creative revision and rerun from the approved master. `stabilize` in 0..1 admits bounded motion-compensated uncertainty correction, not temporal averaging of picture samples. Never span a cut or a full occlusion. For full reset use span-separated groups and fresh measurements.
- Use a scalar or a JSON object with explicit zero-based frame keys. Scalars and vectors interpolate linearly and hold nearest endpoint outside the keyed range. Colors interpolate in linear light. Use `span` and key opacity to zero if the effect must be absent before the first visible frame or after the last. Hue travels along the specified signed degrees; choose the intended direction across 360. The shape of each vector must be consistent. Keys outside the source are refused. Key `reference_l` is intentionally constant: a per-frame white point would pump as the hand passes. If automatic sampling is unsuitable choose an approved opaque patch under representative lighting and use its median OKLab L. Avoid auto sampling tiny occluded material.
- `holdout` removes only a foreground visibility contribution, not a region known to be behind the surface. `plate` is registered, lit RGB color in the same coordinates at that instant; use a still only for genuinely stationary content. With a calibrated plate, add the signed light or material change times measured coverage to the photographed result. This can change what is behind a soft foreground without copying the foreground twice. It cannot recover a hidden background without evidence. An approximate plate causes doubled motion and a colored rim. Compare against the original on a null-change pass before relying on it. Measure receiver and occluder independently.
- `range:[black_start,black_end,white_start,white_end]` is a soft scene-linear luminance key. `chroma_range:[lo,hi]` selects increasingly chromatic material. `hue_key:[center_degrees,inner_degrees,outer_degrees]` isolates an OKLab hue with inner pass and outer rolloff. These two keys derive from original material, not the previous edit's new hue. Use with a properly scoped matte; alone, a hue key can recolor skin or subtitles. `preserve_glints:true` reduces the change on near-white glints. This is not a specular decomposition. On a white dress, reduce or disable the glint guard if it cancels intended fabric color.
- For a naturally shifting solid object prefer `hue` over a flat target replacement. For a fixed client color choose `tint` and compare the same patch at similar exposure, noting shadows and glints. If a narrow old-material fringe survives, a **single** opaque `hue` group may set `edge_chroma_px` (integer 2–10). No extra internal filters, soft plate, matte stabilization, global group or automatic scope expansion in this treatment. It reads both sides of the source contour, estimates a local chroma mixture and rotates the material contribution without copying old geometry. It can misinterpret reflections and very narrow lines. Inspect low-evidence glass and high-contrast joins. For a controlled two-pixel UV margin inside permission, opt in via `chroma_margin:true` in the brief and `--chroma-margin` on the strict layers render only. The operative scope and guard still win. Do not use as generic spill suppression on hands, smoke or transparent cloth.

## Operators and reliable inputs

| Operator | Required values and options | Examples and limits |
|---|---|---|
| `tint` | `color` in sRGB hex, optional `amount` 0..1 and fixed `reference_l` | OKLab brightness response for a known matte material; maintain weave instead of a flat color fill. Not an exact hex value in every pixel. |
| `hue` | `degrees` −720..720, optional `chroma` 0..2 | Rotation of existing variation with gamut compression; lightness stays approximately fixed. Not an opaque overpaint. |
| `exposure` | `ev` −8..8 | Multiply light by two to that power. 1 doubles, −1 halves. A clipped source cannot reveal lost texture. |
| `shadow` | `ev` positive stop loss 0..8 | Use a separate keyed receiver, contact shape and direction. This darkens a measured shadow, not automatic 3D ray tracing. |
| `balance` | `gains` three linear coefficients 0..4 | Warm or cool a zone without moving it. Verify neutral objects and skin separately. |
| `contrast` | `amount` 0..4 and optional `pivot` in (0,1] | Contrast around a chosen linear reference. Keep the order intentional with exposure and clipping. |
| `saturation` | `amount` 0..4 | Scale color around brightness; 0 is neutral, 1 unchanged. |
| `filter` | `color`, optional `amount` 0..1 | Multiplicative gel; never a recovery of real transmittance. |
| `light` | `color`, `ev`, `strength`, `add`; optional paired `position:[x,y]` and `radius:[rx,ry]` in frame fractions | Localized smooth reciprocal falloff. Use a separate mask for walls, spill and blockers. Key center and warmth instead of changing global auto-exposure. |
| `light` with direction | Group `normals` and operator `direction:[x,y,z]` | Normal map RGB encodes a common coordinate frame: signed normal = 2×RGB−1. Use registered 0..1 data and normalized nonzero light directions. This is an approximate diffuse modulation, not a BRDF solver. Never pass a depth map as normals. |

**Color management:** the stack transforms through the native transfer function. The guard limits HDR/wide gamut to measured exposure, shadow and contrast. Use native 10-bit tags and a separately verified SDR sibling for viewing. No uncalibrated sRGB hex operations on PQ/HLG. Ordinary precision stills are decoded RGB at photo resolution, not a color-managed EXR workflow. Preserve the original high-depth asset, embedded camera metadata, gamut, transfer and range wherever required; refuse unsupported finishing rather than silently flatten it. The exact comparison always names the working master. Confirm any conversion that changes the reference. HDR relighting and adding objects to real glass are distinct problems; a pleasing approximation must not be advertised as recovered scene physics.

## Other local operators

Match the brief's `operation` to the local mode and include every non-default treatment value in `local_args` with underscore keys (e.g. `{"hex_color":"#216556","preserve_steam":true}`). Include `--mask` in both phases and execution for a single masked local operation. Paths inside `local_args` match the actual command paths. Use `--mode layers` with `--recipe` instead of `local_args` for the stack. Refer to `docs/CLI.md` for argument names. Do not substitute a generated background for a missing plate in Code only.

- `tint`: quote `--hex-color '#216556'`. `--reference-l` fixes the reference. `--preserve-steam` is an optional heuristic for bright low-chroma wisps, not true alpha. For a dark-to-light change test whether detail exists; a black patch clipped in-camera is not reconstructible by gain.
- `gain`: `--ev`, with visible coverage or an explicitly Normal `--whole`. `shadow`: measured receiver, `--ev` and optional `--softness`. Softness changes the coverage field, not the underlying RGB. Never shadow through the foreground.
- `bg`: supply a real continuous foreground and registered `--new-bg`, preferably `--old-bg`. Subtract the old premultiplied background contribution before adding the new one. A true straight foreground is a different input convention. Verify wisps against dark and light backgrounds; inspect semiopaque motion blur. Light wrap must not lift the entire foreground or paint inside solid alpha.
- `glass`: supply old/new backplates and transmission (coefficient or `--transmission-map`), and `--refraction` backward native-pixel offsets or explicitly choose `--flat-glass` if justified. For a glass-only scope request `--glass-only`. Preserve specular surface light, rim, silhouette and refraction. If a refracted view is not measured, ask for a plate or change the plan; do not hallucinate a vector field from grayscale depth. `reflection`: map old and new light deltas through a tracked receiving plane, preserving the source's environmental texture. Nonplanar mirrors, water and moving chrome need real fields or a generative route with permission.
- `cleanplate`: use actual registered clear views; fail closed where no frame shows the revealed surface, or supply an aligned `--amodal-plate`. Evaluate occlusion and parallax manually. `--static-plate` is only for fixed geometry. `relight-gloss`: transfer detail from a source to an already matched relit plate, not an autonomous lighting solver.
- `decal`: measured quad keyed over time or a measured initial quad and deliberate tracking. `garment`: track a coherent mesh across wrinkles and apply an approved graphic; a folded or flipped grid is not a valid smooth warp. Use actual RGBA art for exact type, compare counters and spacing on each angle. Do not rely on a video model to spell a legal mark. Separate the hand from the shirt. A decal cannot invent a new hanging hem.

## Decision examples

- A product with a red handle and a strap crossing it: isolate both panels and inside handle, subtract its aperture, separate guard for strap. Color-only: code-only plus Pixel locked; true design change: use a measured generated route only after gate approval. Approval of a dye color is not approval to replace metal fittings.
- A motion-blurred pet changing species: same source trajectory, actor scale, occlusion, feet and visible intervals. Normal full frame is usually safer than a tight old-animal mask. For a lock measure both ears, tail, reflected appearance and revealed wall, with visible positive samples before and after the crossing. If the editor shifts the ground or duplicates paws, stop before extending that take.
- A faraway actor passing behind a pole: native moving window retaining pole and shadow. Make a pole holdout only for the front intervals. Inspect frame-before, first overlap, peak overlap, first clear and last visible. Do not train the tracker across an entirely hidden interval. If the source has too few true pixels for the requested detail, explain that before attempting a crop.
- A practical lamp in a glossy room: separate filament, shade, local wall pool, reflection, table bounce and foreground. Lock camera exposure. For a dimmer pass animate the emitting and receiving zones consistently, leaving unrelated sources stable. For new cast shadow geometry or a moving specular missing from the source, request new evidence or offer a Normal generative preview.
- A sleeve crossing a logo and a subtitle: do not rely on a detector finding only white letters. Track the actual glyphs, their colored shadow, foreground folds and timing as distinct pieces. A hard guard preserves the literal old background embedded in antialiasing; prefer a clean supplied title alpha if it must recompose against a changed backdrop. Never hide a shifted letter by blurring the footage.
