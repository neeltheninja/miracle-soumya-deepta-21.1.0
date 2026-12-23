# The fusion finish

`M dual-finish --source SHOT --candidate TAKE --out-dir OUT` turns one generated take into two deliverables.

- **Normal**: the take's own frame, conformed to the master's size, clock, colour description and sound.
- **Pixel-Locked**: the master's own samples everywhere except the connected region that really changed.

No model runs here. A matte is optional.

## What is measured, once, on small proxies

1. **Clock.** Every master frame gets a fractional position in the take. Real time, a stretched span and small offsets compete by content; the worst tenth of the frames has no vote. Fractional positions are motion-compensated, and the nearer frame wins where the two disagree.
2. **Geometry.** Dense flow on unchanged picture gives one affine map per frame with a confidence. Weak frames borrow from their neighbours. They never fall back to the unedited picture.
3. **Tone.** Robust gain and offset per channel, plus a slow regional drift field that is extended under the edit.
4. **Region.** Permission grows only through change that is connected to the target, up to `--max-grow` (default 11 percent of the long edge), and the report says how much was used. Lost or half-lost tracker frames are bridged only where the frame really changed. A protection matte that covers the replaced object by mistake is overruled there and listed.
5. **Flicker.** Colour steps are followed along the master's own motion, compared with the shade that also falls on the master, and must agree across the surface. A step with a matching return is repaired as a whole run in both results. A step that never returns is only reported.

## What is rendered at native size

Each pixel of the take is resampled once: scale, global fit and seam fit together. One smooth seam runs outside the changed region. The difference seen along the seam is spread inward as a smooth field that ends where the new object begins. Detail and grain are matched on picture that both clips share.

In front of the edit, `C = pF + (1-p)B`. A new background therefore adds `(1-p)(B' - B)`. That difference is visible only beside the foreground, so it is extended under the soft edge. Coverage `p` is rebuilt from the picture's own colour line, so a hard tracker matte and a soft one end at the same edge.

## Status

`HOLD` is reserved for a wrong file: `LOCK_LEAK`, `EDIT_NOT_APPLIED`, `NO_MEASURABLE_CHANGE`. `look_at` lists frames worth opening. The leak check runs in the workers on the finished planes, with every shared chroma sample expanded to the pixels it can influence, and the lossless file is decoded and hashed against what was written.

## Report keys

`analysis.clock`, `geometry`, `tone`, `regional_drift`, `edit_area`, `peak_edit_area`, `reaches_limit`, `wide_drift`, `bridged_mask_frames`, `protect_overruled`, `flicker_runs`, `colour_jumps`, `mended_frames`, `detail_gain`, `grain`, `enlarged_from`, `mattes`, `only_with_classic`; `locked.seam`, `locked.edit_carried`, `locked.protected_worst`, `exact_audio_match`.

## Limits

- The take decides the content. A wrong hand or a morph in Normal is not repaired here.
- One continuous shot per call. Split at cuts first.
- Global relight and restyle have no unchanged picture to lock to: use `finish --global-restyle`.
- Without a matte, the strongest coherent change is taken as the target. Add a matte when the take redrew something large elsewhere.
- Master and take must share SDR or the same HDR transfer.
- `--classic` runs the previous two-pass route; `analysis.only_with_classic` names controls that only it reads.
