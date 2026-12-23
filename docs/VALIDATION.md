> **22.0.0:** For real work start with [the operator contract](OPERATOR.md). The examples below describe individual low-level mechanisms or historical tests, not complete authorizations. In particular, separate hard binary permissions from soft coverage; use operate.sh, precision receipts, reviewed handoffs and matching archival splice audits. Do not treat historical counts as current.

# Verification record and boundaries

## 27.0.0 record

Known-truth clips (synthetic, hosted-style H.264 round trip) through the public command. Values are mean absolute RGB error out of 255 against the clean target.

| Trial | 26.0.0 | 27.0.0 Normal / Locked |
|---|---|---|
| 11-frame tint flip, mild | about 27 left in frames 15–24, reported as passed | 1.4 / 1.4 |
| 11-frame tint flip, strong | about 72 left, held | 1.1 / 1.1 |
| 97 frames returned for 87 | false hold | 1.7 / 1.9 |
| 72 frames returned for 80 | false hold | 1.8 / 1.9 |
| 24 fps returned for 30 fps | not measured | 2.1 / 2.2 |
| 480×270 take for a 640×360 master | refused | 2.7 / 2.7 |
| Hosted matte of another size and frame count | refused | 0.9 / 0.9 |
| No matte at all | not possible | 0.9 / 0.9 |
| Soft foreground edge, locked | 26.5 | 2.7 |

Replays of four existing source and take pairs with real trackers' mattes (no new generation): mug to crystal cup, laptop to yellow laptop, the same laptop out of focus behind a crossing head, and a wolfdog to a purple cat. 26.0.0 kept the original mug on all 126 frames of the first and switched between old and new laptop in the third. 27.0.0 carried the edit on every frame of all four, with no sample changed outside the measured region, and all four still anchors locked where 26.0.0 held two. They were inspected by the maintainer, not by an audience.

Time on a 4-core host, both results with checks and proxies: 72 frames at 1920×1080 in 26 s, 24 frames at 3840×2160 in 48 s. 26.0.0 needed 53.9 s for 24 frames at 1920×1080.

Not covered: no hosted model was benchmarked, the flicker trials use synthetic flips, and the replays are four clips.

## What was exercised

This is a postproduction toolkit and a proposed host-assisted skill, not a benchmark against a competitor. No fresh paid generation was requested or performed during this release. Existing candidate replays and synthetic tests are different sources of evidence.

The deterministic suite exercises color transfer, native YUV420p 8/10-bit encode/decode, full range, tagged PQ to SDR, variable presentation time, rotation, actual AAC and PCM tracks, multiple-audio-stream copying, locked clips, masks, crop paths, motion, thin objects, glass lookup, receiver mattes, soft compositing, overlapping and disjoint cases, print meshes, visible-region tests, cue sheets, preflight, window continuity, non-IDR splice fallback, manifest rollback, stale review marks and rejection behavior. See `tests/`. `selftest --fast` is a smaller CPU-only subset; run the full suite for a deployment candidate. Negative tests deliberately trigger invalid conditions. Check the separate release report for exact execution results.

The host reference environment used Python 3.12.10 with NumPy 2.5.5, OpenCV headless 5.1.0.95 and Pillow 13.0.0 resolved via uv. FFmpeg and FFprobe are external programs. Development runs used the host build 8.1.3 and checked a newer matching Linux binary pair from the FFmpeg development line, `N-130238-gbd505dec27-20261218`. The repo does not install experimental binaries. Runtime codec features and actual results take precedence over version labels. If dependencies are upgraded deliberately, regenerate the lock, test, review the diff, and only then issue a new manifest. Don't float a release in production.

### Controlled optical demonstrations

`bash run.sh lab ../demo --width 640 --frames 48` builds two synthetic, silent comparison pairs with independently supplied optical inputs. At 640 × 400 and 24 fps in this validation, the 48-frame lens test had mean absolute RGB difference **1.4271/255** vs the analytical, 4:2:0-sampled reference, worst frame mean **1.5242/255**. The 48-frame moving cloth test measured **0** maximum protected Y/UV sample error on the archival output. These are not measurements on arbitrary footage. The glass exercise supplies known old and new plates, transmission and backward refraction fields. The cloth exercise supplies a time-varying mesh and moving foreground coverage. No claim of automatic single-view optical inversion or learned virtual try-on is made.

### What the regression suite cannot certify

The review suite exercises publication version matching, stale and duplicate marks, changed data, clip digests, read-only behavior, and mapping back to the intended frame and shot. The browser harness uses a simulated host. It is not an end-to-end test of every Manto account, browser or device.

Editorial limits remain: a matching clock does not prove that faces or motion remained unchanged. A crop can still cross moving content, and a candidate may invent details on either side of an occlusion. Low outside error cannot excuse a broken object inside. Freeze or boundary warnings require inspection. This release contains no customer video, job records, artifact IDs or real media bindings. Technical verification is separate from creative approval.

## Model and deployment boundaries

Muse Video 2 preflight is tested as still-guided reconstruction, including rejection of conflicting sources and timing locks. Neither it nor any hosted editor was newly benchmarked in the release suite. The bridge leaves provider access, uploads, billing, consent, prompt execution and generation to the authorized host. The project has not been pushed to a user-owned remote. A local Git checkout and manifest replay is a deployment test, not proof a given GitHub account is reachable.

## Engineering references

- [FFmpeg filter reference](https://ffmpeg.org/ffmpeg-filters.html): transfer, tone-map, trim and optical signal handling.
- [OpenCV object tracking](https://docs.opencv.org/4.x/dc/d6b/group__video__track.html) and [Dense Inverse Search](https://docs.opencv.org/4.x/de/d4f/classcv_1_1DISOpticalFlow.html): geometric alignment and correspondence checks.
- [Transparent-object matting via refractive flow](https://openaccess.thecvf.com/content_cvpr_2018/papers/Chen_TOM-Net_Learning_Transparent_CVPR_2018_paper.pdf): motivation for separating transmission from coverage and displacement. This implementation uses supplied fields, not that model or weights.
- [MDN video-frame callbacks](https://developer.mozilla.org/en-US/docs/Web/API/HTMLVideoElement/requestVideoFrameCallback): browser presentation time is a viewing aid; use decoded frames for measurement.
