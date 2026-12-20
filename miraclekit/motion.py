"""Constrained image registration, confidence-gated mask transport and manual reseeding."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np

from .common import atomic, clamp, ensure_output, gray, ids, load, require, save
from .fields import guided, matte_image, remap
from .media import frames, inspect_media, ready
from .transfer import Color


def feature_fit(src, dst, mask=None, *, projective=False, minimum=12):
    """Map src coordinates into dst. Check spatial support, not just match count."""
    cl = cv.createCLAHE(clipLimit=2, tileGridSize=(8, 8))
    detector = cv.SIFT_create(3500)
    ka, da = detector.detectAndCompute(
        cl.apply(src), None if mask is None else mask.astype("uint8") * 255
    )
    kb, db = detector.detectAndCompute(cl.apply(dst), None)
    if da is None or db is None or min(len(ka), len(kb)) < minimum:
        return None, 0
    good = [
        mn[0]
        for mn in cv.BFMatcher().knnMatch(da, db, k=2)
        if len(mn) == 2 and mn[0].distance < 0.74 * mn[1].distance
    ]
    if len(good) < minimum:
        return None, len(good)
    a = np.float32([ka[k.queryIdx].pt for k in good])
    b = np.float32([kb[k.trainIdx].pt for k in good])
    if projective:
        mat, inl = cv.findHomography(a, b, getattr(cv, "USAC_MAGSAC", cv.RANSAC), 2.25)
    else:
        mat, inl = cv.estimateAffinePartial2D(a, b, method=cv.RANSAC, ransacReprojThreshold=1.7)
        if mat is not None:
            mat = np.vstack([mat, [0.0, 0.0, 1.0]])
    cnt = int(inl.sum()) if inl is not None else 0
    if mat is None or cnt < minimum or cnt < 0.35 * len(a):
        return None, cnt
    hull = cv.convexHull(a[inl.ravel() > 0])
    if cv.contourArea(hull) < 0.025 * (np.count_nonzero(mask) if mask is not None else src.size):
        return None, cnt
    return mat, cnt


def plausible(H, w, h, limit=0.025):
    if H is None or not np.isfinite(H).all():
        return False
    pts = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1], [w / 2, h / 2]])
    corners = cv.perspectiveTransform(pts[None], H)[0]
    d = np.max(np.abs(corners - pts) / np.float32([w, h]))
    return bool(
        d <= limit and 0.91 < np.linalg.det(H[:2, :2]) < 1.09 and cv.isContourConvex(corners[:4])
    )


def apply_fit(x, H, size=None, *, alpha=False):
    w, h = size or (x.shape[1], x.shape[0])
    if x.shape[:2] == (h, w) and np.allclose(H, np.eye(3), atol=1e-5):
        return x.copy()
    return cv.warpPerspective(
        x,
        H,
        (w, h),
        flags=cv.INTER_LINEAR if alpha else cv.INTER_CUBIC,
        borderMode=cv.BORDER_CONSTANT if alpha else cv.BORDER_REPLICATE,
    )


def fit(base, raw, method="still", mask=None, max_size=None):
    """Both images already share one raster. Return a forward raw -> base map."""
    h, w = base.shape[:2]
    require(base.shape == raw.shape, "Register at a common aspect-correct size")
    scale = min(1.0, (max_size or (1536 if method == "still" else 448)) / max(w, h))
    sw, sh = max(16, round(scale * w)), max(16, round(scale * h))

    def view(x):
        return cv.resize(gray(x), (sw, sh), interpolation=cv.INTER_AREA)

    a, b = view(raw), view(base)
    ident = np.eye(3)
    permit = (
        np.ones((sh, sw), bool)
        if mask is None
        else cv.resize(mask.astype("uint8"), (sw, sh), interpolation=cv.INTER_NEAREST) > 0
    )
    if permit.mean() < 0.06:
        return ident, {"ok": False, "method": "too_little_background"}

    def corrected(x):
        # Median offset and robust scale are used only for fitting, not to paint the edit.
        f = x.astype("f")
        g = b.astype("f")
        ma, mb = np.median(f[permit]), np.median(g[permit])
        f += np.clip(mb - ma, -36, 36)
        return np.clip(f, 0, 255).astype("uint8")

    aa = corrected(a)
    bb = cv.GaussianBlur(b, (3, 3), 0.6)
    if method == "motion" and mask is None:
        # Independently reject coarse changed tiles when estimating exposure and camera registration.
        raw_d = cv.absdiff(a, b)
        tiles = cv.resize(raw_d, (12, 8), interpolation=cv.INTER_AREA)
        stable = tiles <= max(6.0, min(15.0, float(np.percentile(tiles, 48)) + 2))
        if 0.22 < stable.mean() < 0.9:
            permit = cv.resize(stable.astype("uint8"), (sw, sh), interpolation=cv.INTER_NEAREST) > 0
            aa = corrected(a)

    def residual(k):
        return cv.absdiff(cv.GaussianBlur(k, (3, 3), 0.6), bb)

    d = residual(aa)
    quiet = (d < 12) & permit

    def score(v):
        return float(np.mean(np.minimum(v[permit], 22)))

    before = score(d)
    if (d[permit] <= 1).mean() > 0.80 or np.array_equal(a[permit], b[permit]):
        return ident, dict(ok=True, method="identity", quiet=float(quiet.mean()), residual=before)
    candidates = []
    mm = np.diag([sw / w, sh / h, 1.0])
    lim = 0.025 if method == "still" else 0.015

    def consider(M, kind, num):
        if not plausible(M, sw, sh, lim):
            return None
        mapped = apply_fit(aa, M)
        delta = residual(mapped)
        val = score(delta)
        if val <= before + 0.12:
            candidates.append((val, kind, num, M))
        return (delta < 12) & permit

    if method == "still":
        for proj in (False, True):
            minimum = 20 if proj else 15
            F, n = feature_fit(a, b, projective=proj, minimum=minimum)
            bg = consider(F, "sift", n)
            if bg is not None and bg.mean() > 0.15:
                stable = apply_fit(bg.astype("uint8"), np.linalg.inv(F), alpha=True) > 0
                G, k = feature_fit(a, b, stable, projective=proj, minimum=minimum)
                consider(G, "sift_refined_h" if proj else "sift_refined", k)
            if candidates and min(v[0] for v in candidates) < 1.6:
                break
    q = cv.erode(quiet.astype("uint8"), np.ones((3, 3), "uint8"))
    if q.mean() > 0.08 and float(a[permit].std()) > 3:
        try:
            cc, warp = cv.findTransformECC(
                b,
                aa,
                np.eye(2, 3, dtype="f"),
                cv.MOTION_TRANSLATION if method != "still" else cv.MOTION_AFFINE,
                (cv.TERM_CRITERIA_COUNT | cv.TERM_CRITERIA_EPS, 25, 1e-5),
                q * 255,
                3,
            )
            if cc >= 0.8:
                consider(np.linalg.inv(np.vstack([warp, [0, 0, 1]])), "ecc", float(cc))
        except (cv.error, np.linalg.LinAlgError):
            pass
    best = min(candidates, key=lambda x: x[0]) if candidates else None
    if best is None:
        ok = (d[permit] < 5).mean() > 0.64
        return ident, dict(
            ok=bool(ok), method="quiet_identity" if ok else "unregistered", residual=before
        )
    val, kind, n, M = best
    if before - val < 0.07 and (d[permit] < 6).mean() > 0.6:
        M = ident
        kind = "identity_verified"
    return np.linalg.inv(mm) @ M @ mm, dict(ok=True, method=kind, support=n, before=before, residual=val)


def track_plane(a, b, region=None):
    """More freedom than a still snapback, but no identity fallback on a lost moving surface."""
    h, w = a.shape[:2]
    A = gray(a)
    B = gray(b)
    if np.mean(cv.absdiff(A, B)[region] if region is not None else cv.absdiff(A, B)) < 1:
        return np.eye(3)
    k, _ = feature_fit(A, B, region, projective=True, minimum=9)
    if k is None:
        k, _ = feature_fit(A, B, region, minimum=8)
    require(
        plausible(k, w, h, 0.30),
        "Planar track lost. Add measured quad keys or a registered moving plate.",
    )
    return k


def flow(prev, curr):
    """curr -> prev backward map with photometric, bounds and round-trip tests."""
    h, w = prev.shape
    require(prev.shape == curr.shape, "Flow size mismatch")

    def estimate(a, b):
        if min(w, h) >= 32 and hasattr(cv, "DISOpticalFlow_create"):
            engine = cv.DISOpticalFlow_create(1)
            engine.setFinestScale(0)
            return engine.calc(a, b, None)
        return cv.calcOpticalFlowFarneback(a, b, None, 0.5, 4, 17, 3, 5, 1.2, 0)

    rev = estimate(curr, prev)
    fwd = estimate(prev, curr)
    consistency = np.linalg.norm(rev + remap(fwd, rev), axis=2)
    photometric = cv.absdiff(remap(prev, rev), curr).astype("f")
    xx = np.arange(w)[None, :] + rev[..., 0]
    yy = np.arange(h)[:, None] + rev[..., 1]
    inside = (xx >= 0) & (xx <= w - 1) & (yy >= 0) & (yy <= h - 1)
    return rev, (
        np.exp(-0.5 * (consistency / 1.7) ** 2 - 0.5 * (photometric / 18) ** 2) * inside
    ).astype("f")


class Stabilizer:
    """Only matte uncertainty is stabilized; current object cores and clean zeros win."""

    def __init__(self, amount=0.55, side=576):
        require(0 <= amount <= 1, "Invalid temporal strength")
        self.prev = None
        self.amount = amount
        self.side = side

    def reset(self):
        self.prev = None

    def __call__(self, g, matte):
        if not self.amount:
            return matte
        h, w = g.shape
        f = min(1, self.side / max(h, w))
        size = max(8, round(w * f)), max(8, round(h * f))
        g = cv.resize(g, size, interpolation=cv.INTER_AREA)
        m = cv.resize(matte, size, interpolation=cv.INTER_AREA)
        out = matte
        if self.prev is not None and m.max() > 0.005 and self.prev[0].shape == g.shape:
            p, a = self.prev
            if a.max() > 0.005 and cv.absdiff(p, g).mean() < 38:
                d, c = flow(p, g)
                prior = remap(a, d, black=True)
                # Never transfer the old edge across a reveal. Stabilize fractional edge noise only.
                v = c * np.exp(-(((prior - m) / 0.19) ** 2)) * self.amount
                delta = cv.resize((prior - m) * v, (w, h), interpolation=cv.INTER_LINEAR)
                out = clamp(matte + delta * 4 * matte * (1 - matte))
        self.prev = (g, m)
        return out


def propagate(a):
    """Disk-backed bidirectional propagation for short gaps; diagnostic, not semantic segmentation."""
    m = ready(inspect_media(a.source))
    n = m["count"]
    H, W = m["height"], m["width"]
    from .common import sha
    from .fields import field
    from .integrity import check_scope, native_file

    spec = load(a.seeds)
    require(
        isinstance(spec, dict) and all(x.isdecimal() and str(int(x)) == x for x in spec),
        "Use canonical zero-based seed indices",
    )
    require(0 < a.max_gap <= 120 and a.side >= 64, "Invalid propagation gap or resolution")
    require(a.native or not (a.scope_mask or a.protect_mask), "Use native for protected tracking")
    if a.native:
        native_file(a.scope_mask, m, "scope")
        native_file(a.protect_mask, m, "protect")
    seeds = {int(i): Path(a.seeds).parent / p for i, p in spec.items()}
    require(seeds and all(0 <= i < n for i in seeds), "Invalid seed indices")
    require(Path(a.output).suffix == ".npy", "Float matte output must be .npy")
    ensure_output(a.output, a.source, a.seeds, a.scope_mask, a.protect_mask, *seeds.values())
    if a.native:
        for path in seeds.values():
            native_file(path, m, "seed")
    hidden = set(ids(a.hidden, n))
    require(not hidden.intersection(seeds), "An anchor frame cannot be hidden")
    ratio = min(1, max(64, a.side) / max(H, W))
    w, h = round(W * ratio), round(H * ratio)
    require(min(w, h) >= 16, "Tracking proxy too small")
    cold = []
    scores = []
    avg = Color.of(m)
    with TemporaryDirectory() as td, atomic(a.output) as out:
        graycache = np.memmap(Path(td) / "luma", dtype="uint8", mode="w+", shape=(n, h, w))
        weights = np.memmap(Path(td) / "forward", dtype="float16", mode="w+", shape=(n, h, w, 2))
        for i, q in enumerate(frames(a.source, m)):
            graycache[i] = cv.resize(
                (q[0] >> (avg.depth - 8)).astype("uint8"), (w, h), interpolation=cv.INTER_AREA
            )
        dst = np.lib.format.open_memmap(
            out, mode="w+", dtype="float32", shape=(n, H, W) if a.native else (n, h, w)
        )
        if a.native:
            combined = np.memmap(Path(td) / "merged", mode="w+", dtype="float32", shape=(n, h, w))
        else:
            combined = dst

        def pass_dir(direction, graycache=graycache):
            mask = None
            conf = None
            gap = 0
            for i in range(n) if direction == 1 else range(n - 1, -1, -1):
                if i in hidden:
                    mask = None
                elif i in seeds:
                    mask = matte_image(seeds[i], w, h)
                    conf = np.ones_like(mask)
                    gap = 0
                    require(mask.max() > 0.01, "An anchor matte was empty")
                elif mask is not None:
                    gap += 1
                    prev, cur = graycache[i - direction], graycache[i]
                    if gap > a.max_gap or cv.absdiff(prev, cur).mean() > 42:
                        mask = None
                    else:
                        delta, ok = flow(prev, cur)
                        conf = remap(conf, delta, black=True) * (0.8 + 0.2 * ok) * 0.985
                        mask = remap(mask, delta, black=True) * clamp(ok * 4)
                if mask is None:
                    yield i, np.zeros((h, w), "f"), np.zeros((h, w), "f")
                else:
                    yield i, mask, conf

        for i, mask, c in pass_dir(1):
            weights[i, :, :, 0] = mask
            weights[i, :, :, 1] = c
        for i, back, cb in pass_dir(-1):
            f, cf = np.moveaxis(weights[i].astype("f"), -1, 0)
            v = np.where(
                np.abs(back - f) > 0.35,
                np.where(cf >= cb, f, back),
                (f * cf + back * cb) / np.maximum(cf + cb, 1e-5),
            )
            have = v > 0.08
            score = float(np.maximum(cf, cb)[have].mean()) if have.any() else 0.0
            disagree = float(
                np.count_nonzero((np.abs(f - back) > 0.4) & (np.minimum(cf, cb) > 0.1))
                / max(1, have.sum())
            )
            if i not in hidden and (score < 0.34 or disagree > 0.33):
                cold.append(i)
            combined[i] = (
                v
                if i in seeds
                else clamp(0.75 * v + 0.25 * guided(graycache[i].astype("f") / 255, v, 3))
            )
            scores.append(
                {"frame": i, "confidence": round(score, 3), "disagreement": round(disagree, 3)}
            )
        if a.native:
            for i, (q, scope, protect) in enumerate(
                zip(frames(a.source, m), field(a.scope_mask, m), field(a.protect_mask, m), strict=True)
            ):
                if scope is not None:
                    check_scope(scope)
                if i in hidden:
                    dst[i] = 0
                    continue
                if i in seeds:
                    v = matte_image(seeds[i], W, H)
                else:
                    v = cv.resize(combined[i], (W, H), interpolation=cv.INTER_LINEAR)
                    lo = q[0].astype("f") / avg.peak
                    # Refine unknown transition values only. Preserve fractional alpha and disconnect holes.
                    fine = guided(lo, v, r=min(8, max(2, round(2 / ratio))))
                    v = clamp(v + (fine - v) * (0.35 * 4 * v * (1 - v)))
                if scope is not None:
                    if float(v[scope == 0].sum()) > max(1, float(v.sum()) * 0.02):
                        cold.append(i)
                    v = v * scope
                if protect is not None:
                    v = v * (1 - protect)
                    v[protect >= 0.98] = 0
                if not np.any(v > 0.01):
                    cold.append(i)
                dst[i] = v
        dst.flush()
        del dst, weights, graycache, combined
    return save(
        a.report,
        dict(
            status="HOLD" if cold else "REVIEW",
            frames=n,
            add_keyframes=sorted(set(cold)),
            native=a.native,
            source_sha256=sha(a.source),
            mask_sha256=sha(a.output),
            mask=a.output,
            proxy=[w, h],
            measurements=scores[::-1],
        ),
    )
