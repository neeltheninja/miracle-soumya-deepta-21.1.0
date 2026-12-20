"""Two procedural benchmarks, made entirely from equations and the CLI.

Run this file from the repository root: uv run --locked python examples/studio_lab.py demo
It creates temporary coverage maps and comparison proxies. No models or downloads.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miraclekit.cli import parser
from miraclekit.common import clamp, require, save, u8
from miraclekit.media import export, frames, inspect_media
from miraclekit.optics import mix
from miraclekit.transfer import SRGB, Color, decode, encode


def cli(*args):
    opt = parser().parse_args([str(s) for s in args])
    result = opt.func(opt)
    require(result.get("status") != "HOLD", f"Fixture rejected: {result}")
    return result


def swatch(code):
    return decode(np.float32(list(bytes.fromhex(code))) / 255, SRGB)


def scene(w, h, n):
    return dict(width=w, height=h, count=n, fps=24, rate="24", duration=n / 24, has_audio=False)


def panel(w, h, cold):
    # Geometric printed backdrop. A continuous gradient, fine bands, small targets and a sharp disk.
    y, x = np.mgrid[:h, :w].astype("f")
    y /= h
    x /= w
    ink, bright, mid, deep = [
        swatch(k)
        for k in (
            ("0F3340", "EAF691", "52DCCA", "1849CA")
            if cold
            else ("562D45", "FFF4BF", "FF744E", "B92E53")
        )
    ]
    z = mix(mid, deep, clamp(0.12 + y * 0.88 + 0.14 * x))
    r = np.hypot((x - 0.22) * w / h, y - 0.42)
    z = mix(z, bright, clamp((0.31 - r) * h))
    z = mix(z, ink, clamp((0.162 - r) * h))
    stripes = (np.sin((x - 0.16 * y + 0.025 * np.cos(y * 5)) * np.pi * 36) > 0.17).astype("f")
    stripe_color = mix(ink, bright if cold else mid, stripes)
    # A key measurable change, not the same palette swapped by a LUT.
    z = mix(z, stripe_color, clamp((x + 0.42 * y - (0.84 if cold else 0.90)) * w))
    r2 = np.hypot((x - 0.748) * w / h, y - 0.65)
    z = mix(z, deep if cold else bright, clamp((0.25 - r2) * h))
    z = mix(z, mid, clamp((0.124 - r2) * h))
    z = mix(z, ink, clamp((y - (0.845 + 0.065 * np.sin(6 * x))) * h))
    z = mix(z, bright, clamp((0.015 - np.abs(y - 0.853 - 0.065 * np.sin(6 * x))) * h))
    z *= np.clip(0.96 + 0.05 * x - 0.11 * (y - 0.4) ** 2, 0, 1)[..., None]
    return clamp(cv.GaussianBlur(z, (3, 3), 0.55)).astype("f")


def glass_scene(folder, w, h, n):
    folder.mkdir(parents=True, exist_ok=True)
    spec = Color()
    m = scene(w, h, n)
    old, new = panel(w, h, False), panel(w, h, True)
    np.save(folder / "old.npy", old)
    np.save(folder / "new.npy", new)
    flow = np.lib.format.open_memmap(folder / "xy.npy", mode="w+", dtype="float32", shape=(n, h, w, 2))
    masks = np.lib.format.open_memmap(folder / "lens.npy", mode="w+", dtype="float32", shape=(n, h, w))
    trans = np.lib.format.open_memmap(folder / "tau.npy", mode="w+", dtype="float32", shape=(n, h, w))
    yy, xx = np.mgrid[:h, :w].astype("f")
    radius = h * 0.368

    # A separate forward image formation function; the edit never receives the reference output.
    def model(k, plate, record):
        t = 2 * np.pi * k / n
        x = (xx - w * (0.5 + 0.14 * np.sin(t))) / radius
        y = (yy - h * (0.492 + 0.049 * np.sin(t * 2))) / radius
        r = np.hypot(x, y)
        z = clamp(1 - r * r) ** 0.5
        a = clamp((1 - r) * radius + 0.5)
        theta = np.arctan2(y, x)
        # Simulate magnification, a thickness-varying rim, and highlights fixed to the curved surface.
        power = radius * (0.22 + 0.38 * (1 - z) ** 2 + 0.045 * np.sin(18 * r))
        dx, dy = -x * power, -y * power
        delta = np.stack([dx, dy], axis=-1).astype("f")
        tau = 0.82 * (0.62 + 0.38 * z) * (1 - 0.55 * np.exp(-(((r - 0.91) / 0.015) ** 2)))

        def ring(rad, thick):
            return np.exp(-(((r - rad) / thick) ** 2))

        specular = (
            0.10 * ring(0.84, 0.028)
            + 0.78 * ring(0.974, 0.013)
            + 0.08 * ring(0.948, 0.016)
            + 0.22 * ring(0.91, 0.007)
        )
        specular += (
            np.exp(
                -((((x + 0.43) * 1.6 + (y + 0.49)) / 0.37) ** 2)
                - (((x + 0.43) - (y + 0.49) * 1.6) / 0.11) ** 2
            )
            * 0.96
        )
        specular += (
            ring(0.865, 0.018) * clamp(np.cos(theta + 2.16) * 7 - 5) * 0.7
            + ring(0.936, 0.023) * clamp(np.cos(theta - 0.98) * 9 - 7) * 0.85
        )
        specular += 0.30 * np.exp(-(((x - 0.56) / 0.15) ** 2) - ((y - 0.57) / 0.095) ** 2)
        sample = cv.remap(
            plate,
            np.float32(xx + dx),
            np.float32(yy + dy),
            cv.INTER_LINEAR,
            borderMode=cv.BORDER_REPLICATE,
        )
        highlight = clamp(specular)[..., None] * np.float32([0.88, 0.96, 1.0])
        if record:
            flow[k] = delta
            masks[k] = a
            trans[k] = tau
        return clamp(mix(plate, sample * tau[..., None] + highlight, a))

    base = folder / "source.mp4"
    with export(base, m, spec, lossless=True) as (write, receipt):
        for k in range(n):
            write(spec.planes(encode(model(k, old, True))))
    flow.flush()
    masks.flush()
    trans.flush()
    f = folder / "render"
    receipt = cli(
        "local-fx",
        "--source",
        base,
        "--mode",
        "glass",
        "--mask",
        folder / "lens.npy",
        "--transmission-map",
        folder / "tau.npy",
        "--old-bg",
        folder / "old.npy",
        "--new-bg",
        folder / "new.npy",
        "--refraction",
        folder / "xy.npy",
        "--temporal",
        0,
        "--archival",
        "--quick",
        "--out-dir",
        f,
        "--crf",
        12,
    )
    video = receipt["delivery_lossless"]
    actual = inspect_media(video)
    err = []
    for i, q in enumerate(frames(video, actual)):
        truth = spec.rgb(spec.planes(encode(model(i, new, False))))
        err.append(float(np.mean(np.abs(spec.rgb(q) - truth)) * 255))
    result = dict(
        frames=n,
        rgb_mae_255=round(float(np.mean(err)), 4),
        worst_frame_mae=round(max(err), 4),
        formula="matched 4:2:0 reference rendered from original geometric fields",
        perceptual_test=False,
    )
    require(result["rgb_mae_255"] < 4, "Glass test exceeded its average reconstruction tolerance")
    save(folder / "comparison.json", result)
    return base, receipt, result


def cloth_scene(folder, w, h, n):
    folder.mkdir(parents=True, exist_ok=True)
    spec = Color()
    m = scene(w, h, n)
    # A moving fabric swatch with repeatable bent grid keys; not a learned virtual try-on.
    keys = {}
    yy, xx = np.mgrid[:h, :w].astype("f")
    x, y = xx / w, yy / h
    fabric = swatch("175246")
    seed = np.random.default_rng(4)
    fuzz = seed.standard_normal((h, w), dtype="f") * 0.013
    hold = np.lib.format.open_memmap(folder / "hold.npy", mode="w+", dtype="uint8", shape=(n, h, w))
    base = folder / "source.mp4"
    mask = clamp((0.45 - np.abs(x - 0.5)) * w) * clamp((0.43 - np.abs(y - 0.5)) * h)
    Image.fromarray(u8(mask)).save(folder / "cover.png")
    Image.fromarray((mask > 0).astype("uint8") * 255).save(folder / "permission.png")
    with export(base, m, spec, lossless=True) as (write, raw):
        for i in range(n):
            phase = 2 * np.pi * i / n
            u = x + 0.03 * np.sin(phase + y * 5) + 0.014 * np.sin(x * 8 - y * 3 + phase)
            v = y + 0.027 * np.cos(phase + x * 10)
            warp = np.sin(2 * np.pi * (u * 3.3 + 0.15 * v) + phase * 0.86)
            ripple = 0.66 + 0.37 * warp + 0.15 * np.sin(2 * np.pi * (6 * u - v * 0.45) + phase * 2)
            grain = 0.055 * np.sin(2 * np.pi * (xx * 0.31 + warp)) + 0.032 * np.sin(yy * 2.2) + fuzz
            swatch_img = (
                fabric * (ripple + grain + 0.22)[..., None] + 0.062 * clamp(warp - 0.1)[..., None] ** 3
            )
            for edge in (0.072, 0.928):
                s = np.exp(-(((x - edge) * w / 1.6) ** 2)) * (np.cos(y * 110) > 0.1)
                swatch_img += s[..., None] * 0.11
            img = mix(swatch("182126") + np.zeros_like(swatch_img), swatch_img, mask)
            # Crossing strap in the foreground, independent of the art texture.
            pos = 0.55 + 0.235 * np.sin(phase) + 0.13 * (y - 0.5)
            d = np.abs(x - pos)
            strap = clamp((0.039 - d) * w + 0.5)
            hold[i] = u8(strap)
            img = img * (1 - 0.53 * np.exp(-(((x - pos - 0.022) / 0.043) ** 2)))[..., None]
            braid = (
                swatch("E89757")
                * (0.86 + 0.1 * np.cos(d * 54) + 0.06 * np.sin((xx + yy) * 2.1))[..., None]
            )
            braid += np.exp(-(((d - 0.031) * w / 1.25) ** 2))[..., None] * 0.28
            img = mix(img, braid, strap)
            write(spec.planes(encode(clamp(img))))
            grid = []
            for gy in np.linspace(0.17, 0.83, 6):
                row = []
                for gx in np.linspace(0.23, 0.77, 8):
                    row.append(
                        [
                            (
                                gx
                                - 0.03 * math.sin(phase + gy * 5)
                                - 0.014 * math.sin(gx * 8 - gy * 3 + phase)
                            )
                            * w,
                            (gy - 0.027 * math.cos(phase + gx * 10)) * h,
                        ]
                    )
                grid.append(row)
            keys[str(i)] = grid
    hold.flush()
    del hold
    design = Image.new("RGBA", (900, 620))
    draw = ImageDraw.Draw(design)
    for j in range(8):
        x0 = 70 + j * 78
        draw.arc([x0, 72, x0 + 255, 554], 50, 307, fill=("#F8EDBD" if j % 3 else "#ACEDE0"), width=31)
    draw.ellipse([360, 176, 604, 420], fill="#F3663D")
    draw.ellipse([433, 249, 531, 347], fill="#FEF4D4")
    design.save(folder / "art.png")
    save(folder / "mesh.json", keys)
    f = folder / "render"
    receipt = cli(
        "local-fx",
        "--source",
        base,
        "--mode",
        "garment",
        "--mesh",
        folder / "mesh.json",
        "--mask",
        folder / "cover.png",
        "--decal-png",
        folder / "art.png",
        "--protect-mask",
        folder / "hold.npy",
        "--scope-mask",
        folder / "permission.png",
        "--temporal",
        0,
        "--strict",
        "--archival",
        "--quick",
        "--out-dir",
        f,
        "--crf",
        11,
    )
    require(receipt["protected_worst"] == 0, "Front strap was modified in the archival output")
    return (
        base,
        receipt,
        {
            "protected_native_max": receipt["protected_worst"],
            "frames": n,
            "shape": "procedural fabric test with known moving mesh and strap matte",
        },
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("output", type=Path)
    ap.add_argument("--frames", type=int, default=48)
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--case", choices=("glass", "cloth", "both"), default="both")
    o = ap.parse_args()
    require(
        o.width % 16 == 0 and 256 <= o.width <= 1600 and 8 <= o.frames <= 144,
        "Use width 256..1600 in steps of 16; 8..144 frames",
    )
    cv.setNumThreads(2)
    n = o.frames
    w = o.width
    h = (round(w * 0.625) // 2) * 2
    for name, label, procedure in [
        ("glass", "Glass lens · Synthetic optics", glass_scene),
        ("cloth", "Cloth print · Synthetic motion", cloth_scene),
    ]:
        if o.case not in ("both", name):
            continue
        d = o.output / name
        src, rec, report = procedure(d, w, h, n)
        save(d / "metrics.json", report)
        print(name, report, flush=True)
        path = rec["delivery_web"]
        audit = d / "render" / "web-qc" / "audit.json"
        if not audit.exists():
            audit = d / "render" / "audit.json"
        cli(
            "review",
            "--id",
            name,
            "--source",
            src,
            "--candidate",
            path,
            "--out-dir",
            d / "view",
            "--label",
            label,
            "--side",
            w,
            "--hard-frames",
            f"{n // 4},{n // 2},{3 * n // 4}",
            "--revision",
            "Lab 01",
            "--audit",
            audit,
        )
        print("For Manto review, bind", d / "view" / "comparison.mp4", "with", d / "view" / "clip.json")


if __name__ == "__main__":
    main()
