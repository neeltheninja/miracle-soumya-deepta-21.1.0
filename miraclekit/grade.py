"""Non-destructive, ordered, named adjustment groups. Only data, never executable expressions.

Frame keys run on native shot indices. Apply a group's joint transform once through
its matte, in scene linear light. Optional clean plate: lift the correct radiance
*behind* the subject without doubling opacity or repainting the foreground.
"""

from __future__ import annotations

from pathlib import Path

import cv2 as cv
import numpy as np

from .common import clamp, gray, load, require, sha, smooth, u8
from .fields import field
from .integrity import check_scope, native_file
from .media import frames
from .motion import Stabilizer
from .optics import mix, tint
from .transfer import Color, decode, encode, luminance, oklab, srgb_hex

GROUP = {
    "name",
    "mask",
    "whole",
    "holdout",
    "plate",
    "normals",
    "span",
    "enabled",
    "opacity",
    "ops",
    "range",
    "required",
    "stabilize",
    "preserve_glints",
    "chroma_range",
    "hue_key",
    "edge_chroma_px",
}
OPS = {
    "hue": {"degrees", "chroma"},
    "tint": {"color", "reference_l", "amount"},
    "exposure": {"ev"},
    "shadow": {"ev"},
    "saturation": {"amount"},
    "balance": {"gains"},
    "contrast": {"amount", "pivot"},
    "light": {"position", "radius", "color", "ev", "direction", "strength", "add"},
    "filter": {"color", "amount"},
    "lift_gamma_gain": {"lift", "gamma", "gain"},
    "temperature": {"warmth", "tint"},
    "bloom": {"threshold", "radius", "intensity", "color"},
}
DEFAULTS = {
    "hue": {"chroma": 1.0},
    "range": None,
    "exposure": {},
    "shadow": {},
    "balance": {},
    "saturation": {},
    "contrast": {"pivot": 0.18},
    "filter": {"amount": 1.0},
    "tint": {"amount": 1.0},
    "light": {"color": "#FFFFFF", "ev": 0.5, "strength": 1.0, "add": 0.0},
    "lift_gamma_gain": {"lift": [0.0, 0.0, 0.0], "gamma": [1.0, 1.0, 1.0], "gain": [1.0, 1.0, 1.0]},
    "temperature": {"warmth": 0.0, "tint": 0.0},
    "bloom": {"threshold": 0.65, "radius": 18.0, "intensity": 0.45, "color": "#FFFFFF"},
}
RANGES = {
    "degrees": (-720.0, 720.0),
    "chroma": (0, 2),
    "ev": (-8, 8),
    "amount": (0, 4),
    "reference_l": (0.001, 1),
    "strength": (0, 1),
    "add": (0, 1),
    "opacity": (0, 1),
    "pivot": (0.001, 1),
    "gains": (0, 4),
    "position": (-2, 3),
    "radius": (0.001, 4),
    "direction": (-1, 1),
    "lift": (-0.5, 0.5),
    "gamma": (0.2, 4.0),
    "gain": (0.0, 4.0),
    "warmth": (-1.0, 1.0),
    "tint": (-1.0, 1.0),
    "threshold": (0.05, 1.0),
    "intensity": (0.0, 2.5),
}
VECTORS = {"position": 2, "radius": 2, "direction": 3, "gains": 3, "lift": 3, "gamma": 3, "gain": 3}


def _num(k, v):
    if k == "color":
        require(isinstance(v, str), "Use six sRGB digits")
        return srgb_hex(v)
    if k == "radius" and not isinstance(v, (list, tuple)):
        x = np.asarray(v)
        require(
            x.dtype.kind in "iuf" and x.ndim == 0 and np.isfinite(x) and 1.0 <= float(x) <= 96.0,
            "Bloom radius must be 1..96 px",
        )
        return float(x)
    lo, hi = RANGES[k]
    x = np.asarray(v)
    require(
        x.dtype.kind in "iuf"
        and x.shape == ((VECTORS[k],) if k in VECTORS else ())
        and np.isfinite(x).all()
        and np.all((lo <= x) & (x <= hi)),
        f"Bad {k}: supply finite scalar or specified vector in {lo}..{hi}",
    )
    return x.astype("f") if x.ndim else float(x)


def knots(k, v, n):
    if isinstance(v, dict):
        require(
            v and all(str(f).isdigit() and str(int(f)) == f and int(f) < n for f in v),
            "Animation keys are canonical zero-based source frame strings",
        )
        a = [(int(f), _num(k, v[f])) for f in sorted(v, key=int)]
    else:
        a = [(0, _num(k, v))]
    return a


def at(seq, i):
    if i <= seq[0][0]:
        return seq[0][1]
    for (f, a), (t, b) in zip(seq, seq[1:]):
        if i <= t:
            return a + (b - a) * ((i - f) / (t - f))
    return seq[-1][1]


def rotate(src, degrees, chroma):
    # Preserve OKLab lightness. Compress chroma radially instead of clipping one RGB channel.
    from .transfer import from_lab

    if degrees == 0 and chroma == 1:
        return src
    l = oklab(clamp(src))
    a, b = l[..., 1].copy(), l[..., 2].copy()
    theta = np.deg2rad(degrees)
    c, d = np.float32(chroma * np.cos(theta)), np.float32(chroma * np.sin(theta))
    l[..., 1] = c * a - d * b
    l[..., 2] = d * a + c * b
    res = from_lab(l, clip=False)
    bad = (res.min(axis=2) < 0) | (res.max(axis=2) > 1)
    if bad.any():
        t = l[bad].reshape(-1, 1, 3)
        uv = t[..., 1:].copy()
        lo = np.zeros(t.shape[:2], "f")
        hi = np.ones_like(lo)
        for _ in range(8):
            mid = (lo + hi) * 0.5
            t[..., 1:] = uv * mid[..., None]
            rgb = from_lab(t, clip=False)
            ok = ((rgb >= 0) & (rgb <= 1)).all(axis=2)
            lo = np.where(ok, mid, lo)
            hi = np.where(ok, hi, mid)
        t[..., 1:] = uv * lo[..., None]
        res[bad] = from_lab(t)[:, 0, :]
    return res


def _adjust(src, kind, param, normals, ref, cover):
    if kind == "hue":
        return rotate(src, param["degrees"], param["chroma"]), ref
    if kind == "exposure":
        return src * (2 ** param["ev"]), ref
    if kind == "shadow":
        return src * (2 ** (-abs(param["ev"]))), ref
    if kind == "balance":
        return src * param["gains"], ref
    if kind == "contrast":
        return param["pivot"] + (src - param["pivot"]) * param["amount"], ref
    if kind == "saturation":
        y = luminance(src)[..., None]
        return y + param["amount"] * (src - y), ref
    if kind == "filter":
        return mix(src, src * param["color"], param["amount"]), ref
    if kind == "lift_gamma_gain":
        # Linear CDL-style lift / gain / gamma strictly within valid domain.
        out = np.maximum(0.0, src * param["gain"] + param["lift"])
        return np.power(out, 1.0 / param["gamma"]), ref
    if kind == "temperature":
        w_s, t_s = param["warmth"], param["tint"]
        gains = np.array(
            [1.0 + 0.35 * w_s + 0.12 * t_s, 1.0 - 0.18 * t_s, 1.0 - 0.35 * w_s + 0.12 * t_s],
            dtype="f",
        )
        # Preserve overall luminance so warmth/tint shift never alters exposure.
        l_gain = float(0.2126 * gains[0] + 0.7152 * gains[1] + 0.0722 * gains[2])
        return np.maximum(0.0, src * (gains / max(0.25, l_gain))), ref
    if kind == "bloom":
        from .optics import blur

        lum = luminance(src)
        hi_mask = np.maximum(0.0, lum - param["threshold"]) / max(1e-4, 1.0 - param["threshold"])
        glow_src = src * (hi_mask * hi_mask)[..., None] * param["color"]
        rad = (
            float(param["radius"]) if np.ndim(param["radius"]) == 0 else float(np.mean(param["radius"]))
        )
        glow = blur(glow_src, max(1.0, rad * 0.5))
        return src + glow * float(param["intensity"]), ref
    if kind == "tint":
        # Color keys are interpolated in linear light. Keep the reference L fixed for this shot.
        if ref is None:
            ref = param.get("reference_l")
            if ref is None:
                visible = cover > 0.8
                require(
                    visible.sum() >= 12,
                    "Supply reference_l for thin, fractional or initially hidden material",
                )
                ref = float(np.median(oklab(src[visible].reshape(-1, 1, 3))[..., 0]))
        from .transfer import SRGB

        hx = "#" + bytes(u8(encode(param["color"], SRGB))).hex()
        return tint(clamp(src), np.full(cover.shape, param["amount"], "f"), hx, ref)[0], ref
    h, w = cover.shape
    falloff = 1.0
    if "position" in param:
        cx, cy = param["position"]
        rx, ry = param["radius"]
        d = ((np.arange(w, dtype="f") + 0.5) / w - cx) / rx
        e = ((np.arange(h, dtype="f") + 0.5) / h - cy) / ry
        falloff = 1 / (1 + d[None, :] ** 2 + e[:, None] ** 2)
    if "direction" in param:
        require(
            normals is not None and normals.ndim == 3 and normals.shape[-1] == 3,
            "Directional light needs registered RGB tangent-free normals",
        )
        vec = param["direction"]
        length = float(np.linalg.norm(vec))
        require(length > 0.01, "Zero light direction")
        norm = normals * 2.0 - 1.0
        l = np.linalg.norm(norm, axis=2)
        require((l[cover > 0.02] > 0.03).all(), "Zero normal on receiver")
        ndotl = np.maximum(0.0, np.einsum("ijk,k->ij", norm, vec / length) / np.maximum(l, 0.001))
        falloff = ndotl * falloff
    tint_color = param["color"]
    strength = param["strength"] * np.asarray(falloff, dtype="f")[..., None]
    # Signed stop adjustment + optional controlled additive emission. No blur of RGB.
    return src + strength * tint_color * (src * (2.0 ** param["ev"] - 1) + param["add"]), ref


def boundary_hue(src, matte, scope, guard, radius, angle, chroma):
    """Two-sided chroma unmixing, for a hue-only group on an opaque object.
    Keep original lightness. Do not propagate foreground color through glass,
    lettering, a second material or onto the rest of the supporting surface.
    """
    from .transfer import from_lab

    firm = (matte > 0.5).astype("uint8")
    if not firm.any() or firm.all():
        return None
    fg = cv.distanceTransform(firm, cv.DIST_L2, 5)
    bg = cv.distanceTransform(1 - firm, cv.DIST_L2, 5)
    band = (np.maximum(fg, bg) <= radius) & (scope > 0)
    if guard is not None:
        band &= guard < 0.02
    if not band.any():
        return None
    y, x = np.where(band)
    dist = fg - bg
    normal = cv.GaussianBlur(dist, (0, 0), 1.8)
    u = cv.Sobel(normal, cv.CV_32F, 1, 0)[y, x]
    v = cv.Sobel(normal, cv.CV_32F, 0, 1)[y, x]
    mag = np.maximum(0.001, np.hypot(u, v))
    u /= mag
    v /= mag
    sign = dist[y, x]
    offset = sign - np.sign(sign) * 0.5

    # Bound remap dimensions even for intricate contours. Only sampled points are filtered.
    def sample(d):
        dx = x.astype("f") + (d - offset) * u
        dy = y.astype("f") + (d - offset) * v
        points = np.stack((dx, dy), axis=1)
        values = np.concatenate(
            [
                cv.remap(src, chunk[:, None], None, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)
                for chunk in np.array_split(points, 1 + len(points) // 12000)
            ]
        )
        return oklab(values)[:, 0, 1:]

    front = 0.5 * (sample(radius + 1) + sample(radius + 3))
    back = 0.5 * (sample(-radius - 1) + sample(-radius - 3))
    current = oklab(src[y, x][:, None, :])
    uv = current[:, 0, 1:].copy()
    line = front - back
    length = np.linalg.norm(line, axis=1)
    diff = uv - back
    t = clamp(np.sum(diff * line, axis=1) / np.maximum(1e-6, length**2))
    # Project just the material's part. An edge with purely background chroma is unchanged.
    trust = smooth((length - 0.012) / 0.035) * smooth((np.linalg.norm(diff, axis=1) - 0.003) / 0.012)
    trust *= 1 - smooth((np.linalg.norm(diff - t[:, None] * line, axis=1) - 0.034) / 0.075)
    alpha = matte[y, x]
    f = smooth((radius + 0.5 - np.abs(offset)) / max(1.5, radius * 0.58))
    p = t * trust + alpha * (1 - trust)
    spill = uv - (1 - p[:, None]) * back
    theta = np.deg2rad(angle)
    cs, sn = np.float32(np.cos(theta)), np.float32(np.sin(theta))
    transformed = chroma * np.stack(
        (cs * spill[:, 0] - sn * spill[:, 1], sn * spill[:, 0] + cs * spill[:, 1]), axis=1
    )
    current[:, 0, 1:] = uv + (transformed - spill) * smooth(p / 0.23)[:, None]
    # Do not turn a neutral glint into a painted outline.
    wetness = smooth((np.linalg.norm(uv, axis=1) - 0.004) / 0.023)
    rgb = from_lab(current)[:, 0, :]
    delta = (rgb - src[y, x]) * wetness[:, None]
    return y, x, delta, f * trust


def _group(raw, n, hdr):
    require(isinstance(raw, dict) and not set(raw) - GROUP, "Unknown layer field")
    name = raw.get("name")
    require(isinstance(name, str) and name.strip(), "Each layer needs a name")
    for k in ("whole", "required", "preserve_glints", "enabled"):
        require(type(raw.get(k, False)) is bool, f"{k} must be boolean")
    require(
        bool(raw.get("mask")) != raw.get("whole", False),
        "Layer must use exactly one of mask or whole:true",
    )
    start, stop = raw.get("span", (0, n))
    require(
        type(start) == type(stop) == int and 0 <= start < stop <= n,
        "Span is [first,stop) in shot frames",
    )
    require(isinstance(raw.get("ops"), list) and raw["ops"], "No adjustment operators")
    layers = []
    for op in raw["ops"]:
        t = op["op"]
        require(t in OPS and not set(op) - OPS[t] - {"op"}, "Unknown adjustment or parameter")
        require(
            not hdr or t in ("exposure", "shadow", "contrast", "lift_gamma_gain"),
            "HDR/wide gamut: native linear exposure, shadow, contrast, and lift_gamma_gain only; no sRGB colors",
        )
        params = DEFAULTS[t] | {k: v for k, v in op.items() if k != "op"}
        needed = {
            "hue": "degrees",
            "exposure": "ev",
            "shadow": "ev",
            "balance": "gains",
            "saturation": "amount",
            "contrast": "amount",
            "filter": "color",
            "tint": "color",
        }
        require(t not in needed or needed[t] in params, "Missing operator parameter")
        if t == "light":
            require(
                ("position" in params) == ("radius" in params),
                "Specify light position and radius together",
            )
        require(
            "direction" not in params or raw.get("normals"),
            "Need measured normals for a directional light",
        )
        require(not isinstance(params.get("reference_l"), dict), "Use a fixed tint reference_l")
        curves = {k: knots(k, v, n) for k, v in params.items()}
        if t in ("tint", "filter"):
            require(all(v <= 1 for _, v in curves["amount"]), "Amount must be 0..1")
        if t == "shadow":
            require(all(v >= 0 for _, v in curves["ev"]), "Use positive stop loss for shadow")
        layers.append([t, curves, None])
    if "edge_chroma_px" in raw:
        require(
            type(raw["edge_chroma_px"]) == int
            and 2 <= raw["edge_chroma_px"] <= 10
            and len(layers) == 1
            and layers[0][0] == "hue"
            and not any(
                k in raw
                for k in (
                    "holdout",
                    "plate",
                    "hue_key",
                    "range",
                    "whole",
                    "chroma_range",
                    "preserve_glints",
                    "stabilize",
                )
            ),
            "Edge chroma is only for a single opaque hue layer with a fixed external permission",
        )
    if "chroma_range" in raw:
        lo, hi = raw["chroma_range"]
        require(0 <= lo < hi <= 1, "Chroma thresholds must rise from zero to full")
    if "hue_key" in raw:
        center, inner, outer = raw["hue_key"]
        require(
            0 <= center <= 360 and 0 <= inner < outer <= 180, "Hue key is OKLab [degrees,inner,outer]"
        )
    if hdr:
        require(
            not any(k in raw for k in ("hue_key", "chroma_range", "preserve_glints", "range")),
            "No uncalibrated hue, range or glint keys on HDR",
        )
    if "range" in raw:
        lo, a, b, hi = raw["range"]
        require(0 <= lo < a <= b < hi <= 1, "Use [black_start,black_end,white_start,white_end]")
    return dict(
        name=name,
        span=(start, stop),
        steps=layers,
        raw=raw,
        opacity=knots("opacity", raw.get("opacity", 1), n),
        stable=Stabilizer(raw.get("stabilize", 0.0)),
        count=0,
        peak=0.0,
        writes=0,
    )


def dependencies(path):
    p = Path(path).resolve()
    cfg = load(p)
    require(
        set(cfg) <= {"version", "frames", "source_sha256", "layers"} and cfg.get("version") == 1,
        "Use a version:1 layer document; no unknown fields",
    )
    require(
        isinstance(cfg.get("layers"), list) and 1 <= len(cfg["layers"]) <= 32,
        "Need 1..32 ordered layers",
    )
    files = {}
    for raw in cfg["layers"]:
        for key in ("mask", "holdout", "normals", "plate"):
            if key in raw:
                name = raw[key]
                require(isinstance(name, str) and name, "Use a file path")
                f = (p.parent / name).resolve()
                require(f.is_file(), f"Missing layer input {name}")
                files[name] = str(f)
    return cfg, files


def stamps(path):
    cfg, files = dependencies(path)
    return {"recipe": sha(path), "inputs": {k: sha(v) for k, v in files.items()}}


class Stack:
    def __init__(self, path, m, strict=False, allow_whole=False):
        cfg, files = dependencies(path)
        n = m["count"]
        self.path = path
        self.m = m
        self.strict = strict
        self.cs = Color.of(m)
        self.groups = []
        self.hashes = stamps(path)
        self.fields = {}
        names = set()
        require(
            cfg.get("frames", n) == n and cfg.get("source_sha256", m["sha256"]) == m["sha256"],
            "Recipe belongs to another source or clock",
        )
        for raw in cfg["layers"]:
            p = _group(raw, n, self.cs.hdr or self.cs.primaries != "bt709")
            require(p["name"] not in names, "Names must be unique")
            names.add(p["name"])
            if not raw.get("enabled", True):
                continue
            require(
                not raw.get("whole") or (allow_whole and not strict),
                "Global group requires Normal and --whole",
            )
            require(
                not raw.get("edge_chroma_px") or strict, "Edge chroma requires a verified hard scope"
            )
            self.groups.append(p)
            p["keys"] = {}
            for key, kind in [
                ("mask", "mask"),
                ("holdout", "mask"),
                ("plate", "plate"),
                ("normals", "transmission"),
            ]:
                if key in raw:
                    f = files[raw[key]]
                    if key in ("mask", "holdout"):
                        native_file(f, m, key)
                    if key in ("normals", "plate"):
                        require(
                            not m.get("is_hdr") or Path(f).suffix.lower() == ".npy",
                            "HDR plate must be a measured linear array",
                        )
                        if Path(f).suffix.lower() == ".npy":
                            arr = np.load(f, mmap_mode="r", allow_pickle=False)
                            require(
                                arr.shape
                                in ((m["height"], m["width"], 3), (n, m["height"], m["width"], 3)),
                                f"{key} needs native RGB shape and clock",
                            )
                        else:
                            native_file(f, m, key)
                    if (f, kind) not in self.fields:
                        self.fields[(f, kind)] = iter(field(f, m, kind))
                    p["keys"][key] = (f, kind)
        require(self.groups, "All layers disabled")

    def run(self, i, src, lum, scope=None, guard=None, hidden=False):
        x = src.copy()
        data = {k: next(v) for k, v in self.fields.items()}
        active = np.zeros(src.shape[:2], bool)
        for p in self.groups:
            raw = p["raw"]
            s, e = p["span"]
            opac = at(p["opacity"], i)
            if hidden or not s <= i < e or opac <= 0:
                p["stable"].reset()
                continue
            inputs = {k: data[v] for k, v in p["keys"].items()}
            matte = inputs.get("mask")
            cov = np.ones(active.shape, "f") if matte is None else p["stable"](lum, matte)
            # Opacity is applied exactly once to the joint group transform, not once per operator.
            cov = cov * opac
            if "holdout" in inputs:
                cov *= 1 - inputs["holdout"]
            if guard is not None:
                cov[guard >= 0.98] = 0
            if scope is not None:
                if self.strict:
                    require(
                        not ((cov > 0.01) & (scope == 0)).any(),
                        f"Layer {p['name']} extends outside approved scope at f{i}",
                    )
                cov *= scope
            if not np.any(cov > 0):
                p["stable"].reset()
                continue
            before = inputs.get("plate", x)
            if "chroma_range" in raw or "hue_key" in raw:
                # Select material from original, not a previous group's changed hue.
                lab = oklab(inputs.get("plate", src))
                a1, b1 = lab[..., 1], lab[..., 2]
                if "chroma_range" in raw:
                    lo, hi = raw["chroma_range"]
                    cov *= smooth((np.hypot(a1, b1) - lo) / (hi - lo))
                if "hue_key" in raw:
                    center, inner, outer = raw["hue_key"]
                    angle = np.rad2deg(np.arctan2(b1, a1))
                    distance = np.abs((angle - center + 180) % 360 - 180)
                    cov *= 1 - smooth((distance - inner) / (outer - inner))
            if "range" in raw:
                a, b, c, d = raw["range"]
                y = luminance(before)
                cov *= smooth((y - a) / (b - a)) * smooth((d - y) / (d - c))
            if raw.get("preserve_glints"):
                v = before.min(axis=2)
                cov *= 1 - smooth((v - 0.55) / 0.37)
            if not np.any(cov > 0):
                continue
            p["count"] += 1
            p["peak"] = max(p["peak"], float(cov.mean()))
            x0, y0, rw, rh = cv.boundingRect((cov > 0).astype("uint8"))
            crop = np.s_[y0 : y0 + rh, x0 : x0 + rw]
            local = all(z[0] not in ("light", "bloom") for z in p["steps"])
            ref = before[crop] if local else before
            for step in p["steps"]:
                kind, curves, level = step
                params = {k: at(curve, i) for k, curve in curves.items()}
                ref, step[2] = _adjust(
                    ref, kind, params, inputs.get("normals"), level, cov[crop] if local else cov
                )
            if local:
                delta = (ref - before[crop]) * cov[crop][..., None]
            else:
                delta = (ref - before) * cov[..., None]
            if "edge_chroma_px" in raw:
                patch = boundary_hue(
                    before,
                    matte,
                    scope,
                    guard,
                    raw["edge_chroma_px"],
                    params["degrees"],
                    params["chroma"],
                )
                if patch is not None:
                    iy, ix, target, amount = patch
                    full = np.zeros_like(x)
                    full[crop] = delta
                    full[iy, ix] += amount[:, None] * (target * opac - full[iy, ix])
                    active[iy, ix] |= amount > 0
                    delta = full
                    local = False
            # An explicit plate defines a signed lighting/material delta, not an opaque replacement.
            if local:
                x[crop] += delta
            else:
                x += delta
            if np.any(np.abs(delta) > 1e-6):
                p["writes"] += 1
            active |= cov > 0
        if guard is not None:
            x = mix(src, x, np.where(guard >= 0.98, 0, 1 - guard))
            active[guard >= 0.98] = False
        require(np.isfinite(x).all(), "Non-finite layer result")
        return clamp(x), active

    def report(self):
        require(self.hashes == stamps(self.path), "Recipe or layer input changed during processing")
        return dict(
            inputs=self.hashes,
            layers=[
                dict(
                    name=p["name"],
                    visible=p["count"],
                    effective=p["writes"],
                    peak=p["peak"],
                    reference_l=[x[2] for x in p["steps"] if x[0] == "tint"],
                )
                for p in self.groups
            ],
            missing=[
                p["name"] for p in self.groups if p["raw"].get("required", True) and not p["writes"]
            ],
        )


def render_stack(a, m, stats):
    from .common import ids

    require(
        a.recipe
        and not any(
            [
                a.mask,
                a.amodal_plate,
                a.new_bg,
                a.old_bg,
                a.candidate,
                a.decal_png,
                a.hex_color,
                a.ev,
                a.opacity != 1.0,
            ]
        ),
        "In layers mode use --recipe, not single-effect inputs",
    )
    stack = Stack(a.recipe, m, a.strict, a.whole)
    cs = stack.cs
    hidden = set(ids(a.hidden, m["count"]))
    stats["warnings"] = []
    stats["generation_calls"] = 0
    for i, (frame, scope, hold) in enumerate(
        zip(frames(a.source, m), field(a.scope_mask, m), field(a.protect_mask, m), strict=True)
    ):
        if a.strict:
            check_scope(scope)
        base = cs.rgb(frame)
        src = decode(base, cs.trc)
        out, allow = stack.run(i, src, u8(gray(base)), scope, hold, i in hidden)
        if not allow.any():
            yield frame
            continue
        result = encode(out, cs.trc)
        result[~allow] = base[~allow]
        fence = None
        if a.chroma_margin:
            require(a.strict and scope is not None, "Chroma margin requires an explicit approved scope")
            fence = (scope > 0) & (cv.dilate(allow.astype("uint8"), np.ones((5, 5), "uint8")) > 0)
            if hold is not None:
                fence &= hold < 0.98
        yield cs.planes(result, frame, base, allow, strict=True, chroma_fence=fence)
    stats["adjustments"] = stack.report()
    if stats["adjustments"]["missing"]:
        stats["warnings"].append("INACTIVE_REQUIRED_LAYER")
