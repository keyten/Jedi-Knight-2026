"""Blind light recovery (stage 3 of the plan): stock BSP only -> light list -> compiler bake -> score.

The solver never reads the Raven sources. They are used only at the end, to score.

Model: forward.py (q3map2's light stage, patch shadows and the lightmap filter included).
Background: compiler bakes of an empty light list (shader lights, sky, _minlight floor).
Candidates:
  point   - grid points in free space
  spot    - lamp positions around every surviving spot target (named info_null nobody references);
            the cone follows from the lamp-target distance (radius 64, as Raven almost always left it)
  flare   - MST_FLARE surfaces: the exact position of a light the mapper gave a flare
  sun     - directions over the upper hemisphere, zenith included; up to three per map
Fit: greedy sparse non-negative RGB fit, a light is accepted while it removes more than `lam` of the
starting error; then position refinement, merging and pruning; then bakes with q3map2 and
multiplicative corrections of the amplitudes.

Modes: free (everything), notrace (points and suns only), fixtures (points near visible fixtures only).
"""
import json
import re
import struct
import sys
import time
from pathlib import Path

import numpy as np

from tools.rend2.relight_probe import bgcache, forward
from tools.rend2.relight_probe.bspdata import Bsp, ROOT, trace_segments
from tools.rend2.relight_probe.compare import baked_values, compare
from tools.rend2.relight_probe.controls import grid_compare
from tools.rend2.relight_probe.fixtures import classify, surface_samples
from tools.rend2.relight_probe.oracle import bake, strip_minlight, RAVEN_OPTS, PAIRS

EMPTY = '{\n"classname" "worldspawn"\n}\n'
CUT = 0.0035               # drop responses below this many codes per unit of light value
SPOT_DISTS = (24.0, 32.0, 48.0, 64.0, 96.0, 128.0, 192.0, 256.0, 384.0)
POINT, SPOT, SUN, FLARE = 0, 1, 2, 3
KIND = {POINT: "point", SPOT: "spot", SUN: "sun", FLARE: "flare"}


# ---- clues in the BSP ---------------------------------------------------------------------------------

def fixture_points(b):
    pts = []
    for s in range(b.world_first, b.world_first + b.world_surface_count):
        if classify(b, b.surfs[s]["shader"]) is None:
            continue
        ss = surface_samples(b, s)
        if ss is not None:
            tri = ss[0]
            pts.append(tri.mean(1))
            pts.append(tri.reshape(-1, 3))
    return np.concatenate(pts) if pts else np.zeros((0, 3))


def near(points, ref, r):
    if not len(ref):
        return np.zeros(len(points), bool)
    cells = {tuple(c) for c in np.floor(ref / r).astype(int)}
    k = np.floor(points / r).astype(int)
    offs = [(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)]
    return np.array([any((a + o[0], b_ + o[1], c + o[2]) in cells for o in offs) for a, b_, c in k])


def spot_targets(b, classes=("info_null",)):
    """Named info_null that no surviving entity references: a light target in 1,354 of 1,357 known cases.
    classes: Raven also aimed spots at target_position (ffa5: 12 of its 15 spots; 12 of 12 unreferenced ones
    on the source maps are light targets) and target_location (t2_rancor: 6 of 7)."""
    ents = [e["keys"] for e in b.entities]
    refs = set()
    for e in ents:
        for k, v in e.items():
            kl = k.lower()
            if (kl.startswith("target") and kl != "targetname") or kl in ("killtarget", "paintarget", "opentarget", "closetarget", "fxfile"):
                refs.add(v)
    out = {}
    for e in ents:
        if e.get("classname") in classes and e.get("targetname") and e["targetname"] not in refs and "origin" in e \
                and not (e.get("classname") == "target_location" and e.get("message")):
            out.setdefault(e["targetname"], np.array([float(x) for x in e["origin"].split()[:3]]))
    return out


def flare_points(b):
    """Origins of MST_FLARE surfaces (the light's own origin, to within a unit)."""
    m = b.surfs["type"] == 4
    return b.surfs["lmorigin"][m].astype(np.float64)


def sphere_dirs(n=42):
    k = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * k / n)
    th = np.pi * (1 + 5 ** 0.5) * k
    return np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], 1)


def unit_light(kind, origin, target=None, radius=64.0):
    """A light of value 1 for the forward model."""
    L = dict(kind="point", origin=np.asarray(origin, float), color=np.ones(3), photons=forward.POINT_SCALE)
    if kind == SPOT:
        n = np.asarray(target, float) - L["origin"]
        dist = float(np.linalg.norm(n))
        L.update(kind="spot", normal=n / max(dist, 1e-6), radius_by_dist=(radius + 16.0) / max(dist, 1e-6))
    return L


# ---- fit ----------------------------------------------------------------------------------------------

def unpack_floor(floor):
    """floor < 0 marks a luxel the compiler clipped (see censor_luxel in solve): floor is -(floor + 1) there."""
    cens = floor < 0
    return np.where(cens, -floor - 1.0, floor), cens


SAT = [250.0]       # a channel at or above this is a lower bound; inf when the rows are weighted (cens marks them)


def resid(P, y, floor):
    """Residual and active mask. Lit luxels must be reproduced; luxels at the _minlight floor only cap the sum.
    A saturated channel, or every channel of a luxel marked clipped, is only a lower bound."""
    floor, cens = unpack_floor(floor)
    lit = y > floor + 1.0
    r = np.where(lit, y - P, -np.maximum(P - floor, 0.0))
    sat = lit & ((y >= SAT[0]) | cens) & (P > y)
    r[sat] = 0.0
    act = np.where(lit, ~sat, P > floor)
    return r, act


KEEP = set()        # columns the pruning never drops (grid suns with their light from the stock grid)
# Per-column amplitude bounds (lo, hi RGB) of the solve in progress: grid suns whose light the stock lightgrid
# gives (solve(grid_suns=True, grid_sun_light=True)). Set at the start of every solve().
BOUNDS = {}


CAP = [np.inf]      # upper bound on every amplitude (solve(max_light=...))


def bound(c, v):
    b = BOUNDS.get(c)
    v = np.minimum(v, CAP[0])
    return v if b is None else np.minimum(np.maximum(v, b[0]), b[1])


FITN = [None, set()]  # (row count, columns): these columns' amplitudes are fitted on rows < row count only


def residual_seeds(pos, nrm, r, scene, k=150, heights=(8.0, 16.0, 24.0, 40.0, 64.0), radius=48.0, sep=64.0,
                   min_lum=2.0, cos_min=0.7, **_):
    """Lamp candidates where the fit leaves light unexplained (solve(resid_seeds=...)).

    A point lamp at height h over a wall lights it most at the foot of the perpendicular, so a pool the fit
    has not reproduced has a lamp above its brightest luxel, along that luxel's normal. Peaks: luxels whose
    residual luminance (weighted, as the fit sees it) is at least min_lum and the largest among luxels of the
    same facing (normal dot >= cos_min) within `radius`; the k largest, kept `sep` apart. Candidates at
    `heights` above each peak, inside the world."""
    lum = r @ np.array([0.3, 0.59, 0.11])
    cand = np.flatnonzero(lum >= float(min_lum))
    if not len(cand):
        return np.zeros((0, 3))
    cand = cand[np.argsort(-lum[cand])][:20 * int(k)]
    peaks = []
    for c0 in range(0, len(cand), 512):        # local maxima by brute force (a crop has about 10^4 luxels)
        cc = cand[c0:c0 + 512]
        d2 = ((pos[cc, None, :] - pos[None, :, :]) ** 2).sum(-1)
        near_ = (d2 <= radius * radius) & ((nrm[cc] @ nrm.T) >= cos_min)
        peaks += [int(c) for c, m in zip(cc, near_) if lum[c] >= lum[m].max()]
    peaks.sort(key=lambda i: -lum[i])
    keep = []
    for i in peaks:
        if all(np.sum((pos[i] - pos[j]) ** 2) >= sep * sep for j in keep):
            keep.append(i)
            if len(keep) >= int(k):
                break
    if not keep:
        return np.zeros((0, 3))
    keep = np.array(keep)
    pts = (pos[keep, None, :] + nrm[keep, None, :] * np.array(heights, float)[None, :, None]).reshape(-1, 3)
    return pts[scene.valid(pts)]


def ext_module(name):
    """Extension module ext_<name>.py (solve(ext_rows=..., ext_cands=...)). Contract:
    rows(ctx, **kw) -> dict(pos, nrm, rgb, bg0, bg1, weight=None or per-row array, post=None, post_sun=None)
        extra observation rows; scene.append(pos, nrm, rgb) is done by solve. post(scene, lights, out) and
        post_sun(scene, dirs, out) may rewrite the responses (forward.responses / sun_responses) on these rows;
        they get scene.row_groups[name] = (start, end) for the row range.
    candidates(ctx, **kw) -> (positions N x 3, bonus N): extra point lamp candidates and their greedy bonus.
    ctx: dict(stock, scene, roi, slot, seed, n_real, log, lo, hi, in_reach, tag)."""
    import importlib
    return importlib.import_module("tools.rend2.relight_probe.ext_" + name)


def cd(G, a, y, floor, P, cols, sweeps):
    """Coordinate descent on non-negative RGB amplitudes of the given columns; P is updated in place."""
    for _ in range(sweeps):
        for c in cols:
            g = G[:, c]
            nz = np.flatnonzero(g)
            if not len(nz):
                continue
            nf = nz[nz < FITN[0]] if FITN[0] is not None and c in FITN[1] else nz
            if not len(nf):
                nf = nz
            r, act = resid(P[nf], y[nf], floor[nf])
            num = (g[nf, None] * r).sum(0)
            den = (g[nf, None] ** 2 * act).sum(0) + 1e-9
            new = bound(c, np.maximum(a[c] + num / den, 0))
            P[nz] += g[nz, None] * (new - a[c])[None]
            a[c] = new
    return a, P


def sse_of(P, y, floor):
    return float((resid(P, y, floor)[0] ** 2).sum())


def r2_of(P, y, floor):
    lit = y > unpack_floor(floor)[0] + 1.0
    ref = np.where(lit, y, 0.0)
    return 1 - sse_of(P, y, floor) / float((ref ** 2).sum())


def swap_cost(g, g0, a_j, Pw, y, floor, j=None):
    """Error change when a light's response g0 is replaced by g (amplitude refitted); Pw is the sum without it.
    j: the column, for its BOUNDS."""
    nz = np.flatnonzero(g)
    if len(nz) < 8:
        return np.inf, None
    am = a_j.copy()
    Pn = Pw[nz] + g[nz, None] * am[None]
    for _ in range(3):
        r, act = resid(Pn, y[nz], floor[nz])
        new = bound(j, np.maximum(am + (g[nz, None] * r).sum(0) / ((g[nz, None] ** 2 * act).sum(0) + 1e-9), 0))
        Pn += g[nz, None] * (new - am)[None]
        am = new
    u = np.union1d(nz, np.flatnonzero(g0))
    Pu = Pw[u] + g[u, None] * am[None]
    return float((resid(Pu, y[u], floor[u])[0] ** 2).sum()) - float((resid(Pw[u], y[u], floor[u])[0] ** 2).sum()), am


def dense_sun_responses(scene, dirs, tag):
    n = len(scene.T["pos"])
    out = []
    for i, g in forward.sun_responses(scene, dirs, tag):
        i, g = forward.to_sampled(scene, i, g)
        d = np.zeros(n)
        d[i] = g
        out.append(d)
    return out


def _tangent(d):
    u = np.cross(d, [0.0, 0.0, 1.0] if abs(d[2]) < 0.9 else [1.0, 0.0, 0.0])
    u /= np.linalg.norm(u)
    return u, np.cross(d, u)


def refine_suns(scene, sel, G, a, P, y, floor, tag, log, steps=(8.0, 4.0, 2.0, 1.0), pool=None, scan=None, cone=None):
    """Directions of the directional lights with everything else fixed.

    pool = (dirs, dense responses): first every sun in turn tries every direction of the coarse grid
    (Gauss-Seidel), then a local search refines all of them (Jacobi passes). Greedy selection tends to
    pick one compromise direction between two real suns; this moves it off.

    scan = (half width, step) in degrees: before the local search every sun tries every direction of a
    full grid around its current one. Sun through narrow windows lights its patches only within about
    a degree, and the slits of a window give many false peaks a pattern search stops at
    (academy3: the patches peak at azimuth 270, the search stopped at 280).

    cone: degrees; a sun with an "anchor" direction (grid_suns: read from the stock lightgrid) never leaves the
    cone around it.
    """
    def inside(j, nd):
        an = sel[j].get("anchor")
        return cone is None or an is None or float(nd @ an) >= np.cos(np.radians(cone))
    sj = [j for j, s_ in enumerate(sel) if s_["kind"] == SUN and a[j].max() > 0]
    if not sj:
        return G, a, P
    total_moves = 0
    if scan is not None:
        half, stp = scan
        offs = np.arange(-half, half + 1e-9, stp)
        trials, owner = [], []
        for j in sj:
            d = sel[j]["direction"]
            u, w = _tangent(d)
            for du in offs:
                for dw in offs:
                    if du == 0 and dw == 0:
                        continue
                    nd = d + np.tan(np.radians(du)) * u + np.tan(np.radians(dw)) * w
                    nd /= np.linalg.norm(nd)
                    if nd[2] > 0.02 and inside(j, nd):
                        trials.append(nd)
                        owner.append(j)
        R = dense_sun_responses(scene, np.array(trials), tag + "_sc") if trials else []
        for j in sj:
            g0 = np.array(G[:, j])
            Pw = P - g0[:, None] * a[j][None]
            best, bam, bg, bd = swap_cost(g0, g0, a[j], Pw, y, floor, j)[0], None, None, None
            for k in [k for k in range(len(owner)) if owner[k] == j]:
                cst, am = swap_cost(R[k], g0, a[j], Pw, y, floor, j)
                if cst < best - 1e-4 * abs(best):
                    best, bam, bg, bd = cst, am, R[k], trials[k]
            if bg is not None:
                P = Pw + bg[:, None] * bam[None]
                G[:, j], a[j] = bg, bam
                sel[j]["direction"] = bd.copy()
                total_moves += 1
        del R
    if pool is not None:
        pdirs, pR = pool
        for _ in range(2):
            swapped = 0
            for j in sj:
                g0 = np.array(G[:, j])
                Pw = P - g0[:, None] * a[j][None]
                best, bam, bk = swap_cost(g0, g0, a[j], Pw, y, floor, j)[0], None, None
                others = [sel[k]["direction"] for k in sj if k != j]
                for k in range(len(pdirs)):
                    if others and max(float(pdirs[k] @ o) for o in others) > np.cos(np.radians(15)):
                        continue
                    if not inside(j, pdirs[k]):
                        continue
                    cst, am = swap_cost(pR[k], g0, a[j], Pw, y, floor, j)
                    if cst < best - 1e-4 * abs(best):
                        best, bam, bk = cst, am, k
                if bk is not None:
                    P = Pw + pR[bk][:, None] * bam[None]
                    G[:, j], a[j] = pR[bk], bam
                    sel[j]["direction"] = pdirs[bk].copy()
                    swapped += 1
            total_moves += swapped
            if not swapped:
                break
    for st in steps:
        for _ in range(6):
            trials, owner = [], []
            for j in sj:
                d = sel[j]["direction"]
                u = np.cross(d, [0.0, 0.0, 1.0] if abs(d[2]) < 0.9 else [1.0, 0.0, 0.0])
                u /= np.linalg.norm(u)
                w = np.cross(d, u)
                t = np.tan(np.radians(st))
                for du, dw in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                    nd = d + t * (du * u + dw * w)
                    nd /= np.linalg.norm(nd)
                    if nd[2] > 0.02 and inside(j, nd):
                        trials.append(nd)
                        owner.append(j)
            if not trials:
                break
            R = dense_sun_responses(scene, np.array(trials), tag + "_sr")
            moved = 0
            for j in sj:
                g0 = np.array(G[:, j])
                Pw = P - g0[:, None] * a[j][None]
                best, bam, bg, bd = swap_cost(g0, g0, a[j], Pw, y, floor, j)[0], None, None, None
                for k in [k for k in range(len(owner)) if owner[k] == j]:
                    cst, am = swap_cost(R[k], g0, a[j], Pw, y, floor, j)
                    if cst < best - 1e-4 * abs(best):
                        best, bam, bg, bd = cst, am, R[k], trials[k]
                if bg is not None:
                    P = Pw + bg[:, None] * bam[None]
                    G[:, j], a[j] = bg, bam
                    sel[j]["direction"] = bd.copy()
                    moved += 1
            total_moves += moved
            if not moved:
                break
    a, P = cd(G, a, y, floor, P, range(len(sel)), 4)
    log("  sun directions refined: %d moves, own R2 %.3f" % (total_moves, r2_of(P, y, floor)))
    return G, a, P


def oracle_type_dict(stock):
    """DIAGNOSTIC ONLY, not blind: the distinct (light x scale x _color) of the map's Raven lights, as RGB
    amplitudes (positions are not used). Compiler -scale of the map (kor1 1.5) applied."""
    from tools.rend2.relight_probe.oracle import OPTS
    from tools.rend2.relight_probe.sources import parse_map, SRC
    sc = 1.0
    o = OPTS.get(stock, [])
    if "-scale" in o:
        sc = float(o[o.index("-scale") + 1])
    rows = set()
    for e in parse_map(SRC / PAIRS[stock]):
        if e.get("classname", "").lower() != "light" or e.get("_sun") == "1" or "origin" not in e:
            continue
        try:
            v = float(e.get("light", 300) or 300) * (float(e.get("scale", 1) or 1) if float(e.get("scale", 1) or 1) > 0 else 1.0)
            c = np.array([float(x) for x in e.get("_color", "1 1 1").split()[:3]])
        except ValueError:
            continue
        c = c / c.max() if c.max() > 0 else np.ones(3)
        rows.add(tuple(np.round(v * sc * c, 2)))
    return np.array(sorted(rows))


def auto_types(a, lamps, K, seed=0):
    """K light types from the free amplitudes of the lamps: weighted k-means on (log value, max-normalised
    colour). Only a start: refit_types() then fits every type on its whole group."""
    v = a[lamps].max(1)
    c = a[lamps] / v[:, None]
    f = np.concatenate([np.log(v)[:, None], 1.5 * c], 1)
    w = v / v.sum()
    K = int(max(1, min(K, len(lamps) // 3)))
    rng = np.random.default_rng(seed)
    cen = [f[int(np.argmax(w))]]
    while len(cen) < K:                                    # farthest-point start, weighted
        d = np.min([((f - c_) ** 2).sum(1) for c_ in cen], 0) * w
        cen.append(f[int(np.argmax(d))])
    cen = np.array(cen)
    for _ in range(30):
        lab = np.argmin(((f[:, None] - cen[None]) ** 2).sum(2), 1)
        new = np.array([(f[lab == k] * w[lab == k, None]).sum(0) / w[lab == k].sum() if (lab == k).any() else cen[k] for k in range(K)])
        if np.allclose(new, cen):
            break
        cen = new
    col = np.clip(cen[:, 1:] / 1.5, 0.0, None)
    col = col / np.maximum(col.max(1, keepdims=True), 1e-6)
    return np.exp(cen[:, 0])[:, None] * col


def refit_types(sel, G, a, P, y, floor, types):
    """The amplitude of every type refitted on all of its lamps at once (positions fixed)."""
    types = np.array(types, float)
    for t in range(len(types)):
        M = [j for j, s_ in enumerate(sel) if s_.get("type") == t and a[j].max() > 0]
        if not M:
            continue
        g = np.asarray(G[:, M]).sum(1)
        nz = np.flatnonzero(g)
        am = types[t].copy()
        Pw = P[nz] - g[nz, None] * am[None]
        Pn = Pw + g[nz, None] * am[None]
        for _ in range(4):
            r, act = resid(Pn, y[nz], floor[nz])
            new = np.maximum(am + (g[nz, None] * r).sum(0) / ((g[nz, None] ** 2 * act).sum(0) + 1e-9), 0)
            Pn += g[nz, None] * (new - am)[None]
            am = new
        P[nz] = Pn
        types[t] = am
        for j in M:
            a[j] = am
            BOUNDS[j] = (am.copy(), am.copy())
    return types, a, P


def type_pass(scene, sel, G, a, P, y, floor, types, tpos, tag, log, sweeps=2):
    """Every lamp takes one of the given RGB amplitudes (a "light type") instead of a free one.

    Raven copied lights: 93-98% of the true lights of 5 source maps stand in groups of four or more with the
    same light, _color and scale. A free amplitude lets a lamp trade distance for brightness; with the amplitude
    fixed the falloff on the surfaces fixes the distance. Per sweep and lamp: the type and the position (six
    moves of 32, 16, 8 units, or staying) that lower the error most with the lamp's amplitude fixed to the type;
    a lamp no type helps is removed. The chosen amplitudes go into BOUNDS, so later refits keep them."""
    types = np.asarray(types, float)

    def delta(g, Pw):
        """Per type: error with the lamp at amplitude type minus error without the lamp, over its support."""
        nz = np.flatnonzero(g)
        if len(nz) < 8:
            return None
        base = float((resid(Pw[nz], y[nz], floor[nz])[0] ** 2).sum())
        out = np.empty(len(types))
        for k0 in range(0, len(types), 32):                  # chunks keep the (types, luxels, 3) array small
            tt = types[k0:k0 + 32]
            pred = Pw[nz][None] + g[nz][None, :, None] * tt[:, None, :]
            r_ = resid(pred, y[nz][None], floor[nz][None])[0]
            out[k0:k0 + 32] = (r_ ** 2).sum((1, 2)) - base
        return out

    lamps = [j for j, s_ in enumerate(sel) if s_["kind"] in (POINT, SPOT, FLARE) and a[j].max() > 0]
    removed = 0
    for sw in range(sweeps):
        for st in (32.0, 16.0, 8.0):
            mov = [j for j in lamps if a[j].max() > 0 and sel[j]["kind"] in (POINT, SPOT)]
            moves = np.array([[st, 0, 0], [-st, 0, 0], [0, st, 0], [0, -st, 0], [0, 0, st], [0, 0, -st]])
            Rt = {}
            if mov:
                trial = (np.array([sel[j]["origin"] for j in mov])[:, None] + moves[None]).reshape(-1, 3)
                owner = np.repeat(mov, 6)
                ok_t = scene.valid(trial)
                for t in np.flatnonzero(ok_t):
                    if sel[owner[t]]["kind"] == SPOT and np.linalg.norm(trial[t] - tpos[sel[owner[t]]["target"]]) < 12:
                        ok_t[t] = False
                idx_t = np.flatnonzero(ok_t)
                tl = [unit_light(sel[owner[t]]["kind"], trial[t], tpos[sel[owner[t]]["target"]] if sel[owner[t]]["kind"] == SPOT else None,
                                 radius=sel[owner[t]].get("radius", 64.0)) for t in idx_t]
                Rt = dict(zip(idx_t.tolist(), dense_responses(scene, tl, tag + "_ty"))) if tl else {}
            moved = 0
            for j in [j for j in lamps if a[j].max() > 0]:
                g0 = np.array(G[:, j])
                Pw = P - g0[:, None] * a[j][None]
                d0 = delta(g0, Pw)
                best = (np.inf, None, None, None) if d0 is None else (float(d0.min()), int(d0.argmin()), g0, None)
                if j in mov:
                    k = mov.index(j)
                    for m_ in range(6):
                        t = k * 6 + m_
                        if t in Rt:
                            d_ = delta(Rt[t], Pw)
                            if d_ is not None and d_.min() < best[0] - 1e-9:
                                best = (float(d_.min()), int(d_.argmin()), Rt[t], trial[t])
                if best[1] is None or best[0] >= 0:               # no type at any tried place helps: drop the lamp
                    P = Pw
                    G[:, j], a[j] = 0.0, 0.0
                    BOUNDS.pop(j, None)
                    removed += 1
                    continue
                at = types[best[1]]
                P = Pw + best[2][:, None] * at[None]
                G[:, j], a[j] = best[2], at
                BOUNDS[j] = (at.copy(), at.copy())
                sel[j]["type"] = best[1]
                if best[3] is not None:
                    sel[j]["origin"] = best[3].copy()
                    moved += 1
            log("  types sweep %d step %g: moved %d, removed %d so far, own R2 %.3f" % (sw, st, moved, removed, r2_of(P, y, floor)))
    used = sorted({s_["type"] for j, s_ in enumerate(sel) if "type" in s_ and a[j].max() > 0})
    log("  types: %d lamps on %d of %d types" % (sum(1 for j in lamps if a[j].max() > 0), len(used), len(types)))
    return G, a, P


def dense_responses(scene, lights, tag):
    n = len(scene.T["pos"])
    out = []
    for i, g in forward.responses(scene, lights, tag, envelope=False, cut=CUT):
        i, g = forward.to_sampled(scene, i, g)
        d = np.zeros(n)
        d[i] = g
        out.append(d)
    return out


def luxel_values(stock, bsp_path, T):
    return baked_values(T, _stock_bsp(stock), Bsp(stock, path=bsp_path))


_STOCK = {}


def _stock_bsp(stock):
    if stock not in _STOCK:
        _STOCK[stock] = Bsp(stock)
    return _STOCK[stock]


def strip_floor(data):
    """Remove the worldspawn floors (_minlight, _minvertexlight, _mingridlight) and keep `ambient`."""
    off, ln = struct.unpack_from("<ii", data, 8)
    text = bytes(data[off:off + ln]).rstrip(b"\x00").decode("latin1")
    end = text.index("}")
    head = "\n".join(l for l in text[:end].split("\n") if not re.match(r'\s*"(_minlight|_minvertexlight|_mingridlight)"', l))
    ents = (head + text[end:]).encode("latin1") + b"\x00"
    out = bytearray(data) + ents
    struct.pack_into("<ii", out, 8, len(data), len(ents))
    return bytes(out)


def floor_edit(stock, ambient_additive):
    """BSP edit for the background bake without the floor, and its name for the cache key.

    The compiler ADDS worldspawn `ambient` to every luxel and only then applies `_minlight` as a floor
    (measured on the true lights of t2_rancor, ambient 20, and siege_hoth, ambient 40: where the lights give
    40-80 codes the stock is brighter than a bake without ambient by 19 and 48). 23 of the 57 stock maps set
    `ambient` (all academy maps, duel6, ctf5 ...). Treated as a floor, the lamps had to produce ambient + light
    wherever the stock is lit and could add up to ambient unseen in the shadows: contrast came out compressed
    (duel6: shadows +40, bright areas -30). With ambient_additive the ambient stays in the background bake."""
    ws = _stock_bsp(stock).worldspawn
    amb = 0.0
    for k in ("_ambient", "ambient"):
        try:
            amb = amb or float(ws.get(k, 0) or 0)
        except ValueError:
            pass
    if ambient_additive and amb > 0:
        return strip_floor, "strip_floor"
    return strip_minlight, "strip_minlight"


_GRID_SUNS = {}
GRIDSUN_OPTS = [{}]     # gridsun.find keyword arguments of the solve in progress (solve(grid_sun_find=...))


def grid_observations(stock, scene, lo, hi, n_max, seed, drop_suns=True):
    """Lightgrid points for the fit: (positions, stored unit directions, directed rgb). Points in the box that
    are in the open (not solid, not inside an opaque brush) and store some directed light.
    drop_suns: without the points whose direction is within 12 degrees of a grid sun or of a positive mix of
    the grid suns (gridsun.find)."""
    from tools.rend2.relight_probe import gridsun
    from tools.rend2.relight_probe.controls import GRID, grid_points
    from tools.rend2.relight_probe.bspdata import in_opaque_brush
    from tools.rend2.stock_lights.extract import bsp_lumps
    data = scene.data
    L = bsp_lumps(data)
    rec = np.frombuffer(bytes(L[15]), dtype=GRID)[np.frombuffer(bytes(L[17]), dtype="<u2")]
    _, dr, d = grid_points(data)
    o, gs, nb = gridsun.grid_geometry(stock, scene.files)
    i = np.arange(len(dr))
    pos = o + gs * np.stack([i % nb[0], (i // nb[0]) % nb[1], i // (nb[0] * nb[1])], 1)
    m = (rec["styles"][:, 0] == 0) & (rec["dir"][:, 0].max(1) >= 8)
    if lo is not None:
        m &= ((pos >= lo) & (pos <= hi)).all(1)
    idx = np.flatnonzero(m)
    if len(idx):
        idx = idx[scene.cluster(pos[idx]) >= 0]
    if len(idx):
        idx = idx[~in_opaque_brush(data, scene.b.shader_cflags, pos[idx])]
    if drop_suns and len(idx):
        key_ = (stock, tuple(sorted(GRIDSUN_OPTS[0].items())))
        if key_ not in _GRID_SUNS:
            _GRID_SUNS[key_] = [np.asarray(s_["direction"], float) for s_ in gridsun.find(stock, scene.files, **GRIDSUN_OPTS[0])["suns"]]
        sd = _GRID_SUNS[key_]
        if sd:
            A_ = np.stack(sd, 1)                                # 3 x K
            Gm, B_ = A_.T @ A_, d[idx] @ A_
            x_ = np.zeros((len(idx), len(sd)))
            for _ in range(40):                                 # non-negative least squares, K <= 3
                for k_ in range(len(sd)):
                    x_[:, k_] = np.maximum(0.0, (B_[:, k_] - x_ @ Gm[:, k_] + x_[:, k_] * Gm[k_, k_]) / Gm[k_, k_])
            q_ = x_ @ A_.T
            nq = np.linalg.norm(q_, axis=1)
            cosang = np.where(nq > 0, (q_ * d[idx]).sum(1) / np.maximum(nq, 1e-9), -1.0)
            idx = idx[cosang < np.cos(np.radians(12.0))]
    if len(idx) > n_max:
        idx = np.sort(np.random.default_rng(seed + 77).choice(idx, n_max, replace=False))
    return pos[idx], d[idx], rec["dir"][idx, 0].astype(np.float64), idx


def context_lights(text, targets):
    """Point and spot lights of a lights-only .map text as forward-model lights (crop context)."""
    out = []
    for e in re.findall(r"\{[^{}]*\}", text):
        if '"classname" "light"' not in e or '"_sun" "1"' in e:
            continue
        kv = dict(re.findall(r'"([^"]+)" "([^"]*)"', e))
        col = np.array([float(x) for x in kv.get("_color", "1 1 1").split()[:3]])
        col = col / col.max() if col.max() > 0 else np.ones(3)
        L_ = dict(kind="point", origin=np.array([float(x) for x in kv["origin"].split()[:3]]), color=col,
                  photons=float(kv.get("light", 300)) * forward.POINT_SCALE)
        dest = targets.get(kv.get("target", ""))
        if dest is not None:
            n_ = dest - L_["origin"]
            dist = float(np.linalg.norm(n_))
            if dist > 0:
                L_.update(kind="spot", normal=n_ / dist, radius_by_dist=(float(kv.get("radius", 64)) + 16.0) / dist)
        out.append(L_)
    return out


def background(stock, T, slot, lights_text=EMPTY, ambient_additive=False):
    """Per luxel: what the map gives without light entities (shader lights, sky, and the worldspawn ambient
    with ambient_additive) and the same with the worldspawn floor (_minlight). Both come from compiler bakes
    of an empty light list.
    Crop mode (crop.py): lights_text is the fixed context, the reference lights outside the crop."""
    ed, ed_name = floor_edit(stock, ambient_additive)

    def bake_both():
        out0, rc0, _ = bake(stock, lights_text, "bg0", RAVEN_OPTS, slot=slot, edit=ed)
        out1, rc1, _ = bake(stock, lights_text, "bg1", RAVEN_OPTS, slot=slot)
        return (luxel_values(stock, out0, T), luxel_values(stock, out1, T)) + grid_raw(out0)
    # the values depend on the map, the bake inputs and T, not on the solver or the slot: cached on disk
    return bgcache.cached("bg", stock, T, [dict(text=lights_text, extra_ents="", opts=RAVEN_OPTS, edit=ed_name, shader_suns=True, grid=1),
                                           dict(text=lights_text, extra_ents="", opts=RAVEN_OPTS, edit=None, shader_suns=True)],
                          bake_both, code=[luxel_values, grid_raw])


def grid_raw(bsp_path):
    """Lightgrid of a bake, style 0: (stored unit directions, directed rgb), one row per grid point."""
    from tools.rend2.relight_probe.controls import GRID, grid_points
    from tools.rend2.stock_lights.extract import bsp_lumps
    data = open(bsp_path, "rb").read()
    L = bsp_lumps(data)
    rec = np.frombuffer(bytes(L[15]), dtype=GRID)[np.frombuffer(bytes(L[17]), dtype="<u2")]
    _, _, d = grid_points(data)
    rgb = np.where((rec["styles"][:, 0] == 0)[:, None], rec["dir"][:, 0].astype(np.float32), 0.0)
    return d.astype(np.float32), rgb.astype(np.float32)


def grid_background(gidx, gt, bg_dir, bg_rgb):
    """What the background (shader and sky light, the fixed context lights) adds to the directed colour of
    grid points whose stored direction is gt: the background bake's own directed colour along gt. Without it
    the lamps had to explain the light of glowing textures at the grid rows (academy3: sun patches 70% -> 44%)."""
    c = np.clip((bg_dir[gidx] * gt).sum(1), 0.0, 1.0)
    return bg_rgb[gidx].astype(np.float64) * c[:, None]


def solve(stock, mode="free", n_lux=12000, step=64.0, max_lights=700, seed=1, lam=1e-4, log=print, slot="",
          lm_filter=False, max_suns=3, weak_sun=0.25, spot_pull=True, block=1, oracle_suns=False, refine_sun=True,
          roi=None, sun_scan=None, censor_luxel=False, lam_ref_n=None, grid_suns=False, sun_cone=20.0, grid_sun_light=False,
          ambient_additive=True, spot_radii=(), spot_target_classes=("info_null", "target_position", "target_location"),
          rel_c=32.0, grid_rows=3000, grid_weight=1.0, stratify=None, type_dict=None, oracle_types=False, max_light=3200.0,
          grid_rows_suns=False, grid_lam_real=False, grid_rows_sunlit=True, grid_bg="bake", grid_sun_fit="luxels",
          sun_patch_weight=None, rel_clip="mean", merge_r=256.0, merge_passes=4, merge_search=48.0, merge_mult=3.0, spot_dirs=42, spot_pull_mult=3.0,
          ext_rows=(), ext_cands=("lampmodel",), ext_kw=None, sun_extra=0, grid_sun_find=None, grid_sky=None, grid_sky_kw=None,
          resid_seeds=0, resid_seed_kw=None):
    """roi (crop mode, see crop.py): dict(lo, hi, margin, context). Luxels are sampled inside the box only,
    candidates (point, spot targets, flares) come from the box grown by margin, and the background bakes
    include the fixed context lights. Suns stay global.
    grid_suns: the suns are the ones the stock lightgrid shows (gridsun.py), all of them from the start, no
    others (none at all where the grid shows none); their directions move at most sun_cone degrees.
    grid_sun_light: their colour too. A grid point lit by a sun alone stores light * _color (exact on the source
    maps), so the amplitude stays within 0.8-1.05x of it; a clipped colour (255) is a lower bound only. Crops
    otherwise dim the sun (ctf5 0.56x, duel6 0.2x of the grid) and lamps take its light.
    ambient_additive: see floor_edit(). spot_radii: other `radius` values tried on every chosen spot (the
    mapper's default is 64; siege_hoth has 128 on 90% of its spot light, ffa5 and t3_rift 96). The radius
    sets the size of the pool at the target (radius + 16), so no lamp distance makes up for a wrong one.
    rel_c: relative error. Rows are weighted by (rel_c + 255) / (rel_c + stock luminance): a code of error in
    a dark room counts more than one on a bright floor (the absolute error and its global acceptance threshold
    leave small dark rooms without lamps). Default 32 since 2026-11-22 with rel_clip="mean" (review 7.7);
    None: absolute error.
    grid_rows: up to this many points of the stock lightgrid inside the box join the fit as rows. A grid point
    stores the direction t of its light and the directed colour sum (u_i . t) c_i over the lights that reach
    it (checked on kor1's true lights: direction 2 deg median, colour corr 0.983). With the stored direction as
    the row's "normal" the luxel formula gives exactly that sum, so the rows need no model of their own. They
    see lamps in the open air, which luxels see only on far walls. Not scored: the bake rounds skip them.
    stratify: cell size; the luxel sample of a crop takes about equally many luxels from every cell instead of
    following the luxel density.
    max_light: no lamp brighter than this light value. Of the 6,997 true lights of the 8 source maps none is
    above 3,048 (light x scale) and 0.2% are above 2,000; without the cap the fit makes lamps of 4,300-5,500
    (t1_rail) and, with lightgrid rows and a sun it has not found, one of 19,579.
    grid_rows_suns: keep the grid rows a sun dominates (default: left out, the suns have their own stage and a
    sun the solver has not found would be paid for with lamps).
    grid_sun_fit: "luxels" (suns light the grid rows, their amplitudes from the luxel rows only), "drop" (suns
    do not light the grid rows), "all".
    sun_patch_weight: weight of the luxel rows a grid sun reaches (None: 1).
    rel_clip: with rel_c, "mean" puts clipped luxels at the mean weight of the exact ones (None: rel_c formula).
    merge_r, merge_passes, merge_search: point lamps closer than merge_r merge in up to merge_passes passes;
    the merged lamp also tries the midpoint +-merge_search on each axis. merge_mult: the error a merge or a
    drop may add, in units of one accepted lamp's worth (lam x sse0).
    spot_dirs: directions of the spot lamp candidates around a target (x SPOT_DISTS). spot_pull_mult: the error a
    pull toward the target may add, in lamp's worths (a spot's footprint hardly depends on the lamp distance).
    ext_rows / ext_cands: names of extension modules ext_<name>.py (see ext_module) adding observation rows
    and lamp candidates; ext_kw: {name: kwargs}.
    sun_extra: with grid_suns, the greedy may add up to this many suns from the hemisphere scan on top of the grid
    suns (t1_rail: three suns, one at the zenith that every point sees together with a side sun, so the grid
    shows two blends and no zenith); added suns below weak_sun x the strongest are removed again.
    grid_sky: with grid_suns, the suns come from gridsun.sky_model (clean grid points far from geometry that see
    the sky: found suns plus, by default, the dome members that carry sky light); "fit": their amplitudes are
    fitted as usual, "fixed": held within 10% of the grid's measure (known light). grid_sky_kw: sky_model options.
    grid_sun_find: keyword arguments of gridsun.find for the grid suns (and for the grid rows' sun test), e.g.
    {"extreme": false, "min_share": 0.01} for the detector before 2026-11-26 (gridsun.find's defaults are now
    extreme=True, min_share=0.002: t1_rail's side suns 1.3 / 2.0 deg off instead of 17.9 / 10.0, review 7.15).
    ext_rows extension rows come after the luxels and grid rows; they are not fitted to the suns.
    resid_seeds: after the greedy, this many rounds of residual seeding (residual_seeds()): lamp candidates
    above the luxels the fit leaves most underlit, along the luxel normal, then the greedy again. The free
    candidates sit on a `step` grid, and a lamp close to a wall makes a pool no grid point reproduces.
    resid_seed_kw: residual_seeds options.
    Default since 2026-11-24: lamp candidates at light-named misc_models (ext_lampmodel, review 7.11); vertex
    rows (ext_vertex) and grid ambient rows (ext_gridamb) stay off (review 7.11.1)."""
    BOUNDS.clear()
    KEEP.clear()
    FITN[0], FITN[1] = None, set()
    GRIDSUN_OPTS[0] = dict(grid_sun_find or {})
    SAT[0] = 250.0
    CAP[0] = float(max_light) if max_light else np.inf
    scene = forward.Scene(stock, n_lux=0 if roi else n_lux, seed=seed, patch_shadows=True, lm_filter=lm_filter, block=block)
    if roi:
        rlo, rhi = np.asarray(roi["lo"], float), np.asarray(roi["hi"], float)
        inb = ((scene.T["pos"] >= rlo) & (scene.T["pos"] <= rhi)).all(1)
        scene.keep(inb)
        if n_lux and n_lux < int(inb.sum()):
            m = np.zeros(int(inb.sum()), bool)
            rng_ = np.random.default_rng(seed)
            if stratify:
                key = np.floor(scene.T["pos"] / float(stratify)).astype(np.int64)
                _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
                inv = inv.ravel()
                cs = np.sort(cnt)
                cap = cs[-1]
                for k_, c_ in enumerate(cs):                 # water filling: sum min(count, cap) = n_lux
                    left = n_lux - cs[:k_].sum()
                    if c_ * (len(cs) - k_) >= left:
                        cap = left / (len(cs) - k_)
                        break
                order = rng_.permutation(len(m))
                rank = np.zeros(len(m), np.int64)
                o2 = order[np.argsort(inv[order], kind="stable")]
                start = np.concatenate([[0], np.cumsum(cnt)[:-1]])
                rank[o2] = np.arange(len(m)) - start[inv[o2]]
                m[rank < cap] = True
            else:
                m[rng_.choice(len(m), n_lux, replace=False)] = True
            scene.keep(m)
    if roi and roi.get("bg_bsp"):      # tile mode (tile.py): one pair of background bakes serves a colour of tiles
        bg0, bg1 = (luxel_values(stock, p_, scene.T) for p_ in roi["bg_bsp"])
        bgg = grid_raw(roi["bg_bsp"][0])
    else:
        bg0, bg1, *bgg = background(stock, scene.T, slot, roi["context"] if roi else EMPTY, ambient_additive)
    ok = ~np.isnan(bg0).any(1) & ~np.isnan(bg1).any(1)
    scene.keep(ok)
    bg0, bg1 = bg0[ok], np.maximum(bg1[ok], bg0[ok])
    n_real = len(bg0)
    if grid_rows and scene.F is None and not (roi and roi.get("bg_bsp") and "context" not in roi):
        gp, gt, gd, gi = grid_observations(stock, scene, np.asarray(roi["lo"], float) if roi else None,
                                           np.asarray(roi["hi"], float) if roi else None, int(grid_rows), seed,
                                           drop_suns=not grid_rows_suns)
        if len(gp) and not grid_rows_sunlit and scene.has_sky:
            # leave out grid points a grid sun reaches: they hold a blend of that sun and the lamps (academy3:
            # window beams) and pull the sun's amplitude toward the lamps' share
            from tools.rend2.relight_probe import gridsun as _gs
            vis = np.zeros(len(gp), bool)
            for s_ in _gs.find(stock, scene.files, **GRIDSUN_OPTS[0])["suns"]:
                E_ = gp + np.asarray(s_["direction"])[None] * 65536.0
                vis |= trace_segments(scene.tris, gp, E_, tag="s3_%s_gsv%s" % (scene.tag, slot)) & \
                    ~trace_segments(scene.nosky, gp, E_, tag="s3_%s_gsn%s" % (scene.tag, slot))
            gp, gt, gd, gi = gp[~vis], gt[~vis], gd[~vis], gi[~vis]
            log("  lightgrid rows: %d in sun beams left out" % int(vis.sum()))
        if len(gp):
            # the suns are fitted on the luxels only: grid rows pulled the sun of academy3 from 185 to 156 with
            # the direction unchanged and its window patches fell from 70% to 44%
            # grid_sun_fit "drop": suns do not light the grid rows at all (then lamps paid for the sun's share
            # of every grid row it reaches: duel8 14 -> 24 lamps); "luxels": suns light the grid rows but their
            # amplitudes come from the luxel rows only (cd, FITN); "all": grid rows fit the suns too
            if grid_sun_fit == "drop":
                scene.sun_rows = n_real
            elif grid_sun_fit == "luxels":
                FITN[0] = n_real
            scene.append(gp, gt, gd)
            gbg = np.zeros((len(gp), 3))
            ctx = context_lights(roi["context"], scene.targets) if roi and grid_bg == "model" else []
            if grid_bg == "bake" and len(bgg) == 2:
                gbg = grid_background(gi, gt, bgg[0], bgg[1])
            if ctx:                       # what the fixed lights outside the box add along the stored direction
                for L_, (i_, g_) in zip(ctx, forward.responses(scene, ctx, "s3_%s_gctx%s" % (scene.tag, slot), envelope=True)):
                    k_ = i_ >= n_real
                    gbg[i_[k_] - n_real] += g_[k_, None].astype(np.float64) * L_["color"][None]
            bg0, bg1 = np.concatenate([bg0, gbg]), np.concatenate([bg1, gbg])
            log("  lightgrid rows: %d (context lights %d)" % (len(gp), len(ctx)))
    n_grid_end = len(bg0)
    ext_kw = ext_kw or {}
    ext_w = []                       # (start, end, weight or None) per extension row group
    scene.row_groups, scene.post, scene.post_sun = {}, [], []
    for name_ in ext_rows:
        if scene.F is not None:
            raise ValueError("ext_rows need lm_filter off")
        if grid_sun_fit == "luxels" and FITN[0] is None:
            FITN[0] = n_real         # the suns' amplitudes stay on the luxel rows
        ctx_ = dict(stock=stock, scene=scene, roi=roi, slot=slot, seed=seed, n_real=n_real, log=log, tag="s3_%s_x%s%s" % (scene.tag, name_, slot))
        r_ = ext_module(name_).rows(ctx_, **ext_kw.get(name_, {}))
        if r_ is None or not len(r_["pos"]):
            log("  %s rows: none" % name_)
            continue
        s_ = len(bg0)
        scene.append(r_["pos"], r_["nrm"], r_["rgb"])
        scene.row_groups[name_] = (s_, s_ + len(r_["pos"]))
        bg0, bg1 = np.concatenate([bg0, np.asarray(r_["bg0"], np.float64)]), np.concatenate([bg1, np.asarray(r_["bg1"], np.float64)])
        ext_w.append((s_, s_ + len(r_["pos"]), r_.get("weight")))
        if r_.get("post"):
            scene.post.append(r_["post"])
        if r_.get("post_sun"):
            scene.post_sun.append(r_["post_sun"])
        log("  %s rows: %d" % (name_, len(r_["pos"])))
    b, T = scene.b, scene.T
    y_abs = T["rgb"].astype(np.float64)
    y = np.maximum(y_abs - bg0, 0.0)          # light added by entities: stock = max(floor, background + lights)
    floor = bg1 - bg0                          # per luxel: the lights may add up to this much unseen
    if censor_luxel:
        # q3map2 clips an overbright luxel by scaling all three channels (the hue is kept), so a sunlit patch reads
        # (254, 255, 200): its blue channel is far below 250 but is no more exact than the other two. Without this
        # the blue channel capped the window sun of academy3 at about 1x (model 203 on patches stock clips at 249).
        cens = y_abs.max(1) >= 250
        floor = np.where(cens[:, None], -floor - 1.0, floor)
    N = len(y)
    W = None
    if rel_c is not None or (N > n_real and grid_weight != 1.0) or any(w_ is not None for *_, w_ in ext_w):
        W = np.ones(N)
        if rel_c is not None:
            W = (float(rel_c) + 255.0) / (float(rel_c) + np.minimum(y_abs @ np.array([0.3, 0.59, 0.11]), 255.0))
            if rel_clip == "mean":
                # a clipped luxel is a lower bound, its brightness says nothing about the error scale: at the
                # weight of an average exact row, not the lowest (rel_c alone took academy3 patches 70% -> 26%)
                # the mean over the luxel and grid rows only: extension rows changed every luxel's weight
                # (t2_rancor: vertex rows at weight 0.01 still cost 0.015 of corr_vis, review 7.16)
                cl_ = y_abs.max(1) >= 250
                ex_ = np.arange(N) >= n_grid_end
                if cl_.any() and (~cl_ & ~ex_).any():
                    W[cl_] = float(W[~cl_ & ~ex_].mean())
        W[n_real:n_grid_end] *= float(grid_weight)
        for s_, e_, w_ in ext_w:
            if w_ is not None:
                W[s_:e_] *= np.asarray(w_, np.float64)
        scene.W = W
        fl_, cn_ = unpack_floor(floor)
        if not censor_luxel:
            cn_ = np.broadcast_to((y_abs.max(1) >= 250)[:, None], fl_.shape)
        y = y * W[:, None]
        floor = np.where(cn_, -fl_ * W[:, None] - 1.0, fl_ * W[:, None])
        SAT[0] = np.inf
    if lam_ref_n:
        # The acceptance threshold is lam x the start SSE of the problem, so a problem with fewer luxels takes
        # weaker lights: 4 tiles of a crop with a quarter of its luxels each took 237 lights where the crop took
        # 157 (t1_fatal, 2026-11-15). lam_ref_n puts the threshold on the scale of a lam_ref_n-luxel problem.
        lam = lam * lam_ref_n / max(N, 1)
    tag = "s3_%s_%s" % (scene.tag, mode)
    t0 = time.time()

    # ---- candidates
    pad = step + (roi["margin"] if roi else 0.0)
    # from the luxel and grid rows only: extension rows must not move the candidate box (t1_rail: vertex rows
    # added 2,700 point candidates and 4 flares, and the crop went from 0.910 to 0.87)
    lo, hi = T["pos"][:n_grid_end].min(0) - pad, T["pos"][:n_grid_end].max(0) + pad
    if roi and "cand_lo" in roi:           # tile mode: candidate box given per tile (tile.py)
        lo, hi = np.asarray(roi["cand_lo"], float), np.asarray(roi["cand_hi"], float)

    def in_reach(p):
        return ((p >= lo) & (p <= hi)).all(1) if roi else np.ones(len(p), bool)
    ax = [np.arange(lo[i], hi[i], step) for i in range(3)]
    grid = np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3) + step / 2
    pts = grid[scene.cluster(grid) >= 0]
    if mode == "fixtures":
        pts = pts[near(pts, fixture_points(b), 64.0)]
    kind = [POINT] * len(pts)
    cpos = [pts]
    ctarget = [np.full(len(pts), -1)]
    tnames, tpos = [], np.zeros((0, 3))
    if mode == "free":
        tg = spot_targets(b, tuple(spot_target_classes))
        tnames, tpos = list(tg), np.array([tg[k] for k in tg]).reshape(-1, 3)
        if roi and len(tpos):
            r_ = in_reach(tpos)
            tnames, tpos = [n_ for n_, k_ in zip(tnames, r_) if k_], tpos[r_]
        if len(tpos):
            dirs = sphere_dirs(int(spot_dirs))
            off = (dirs[:, None, :] * np.array(SPOT_DISTS)[None, :, None]).reshape(-1, 3)
            lamp = (tpos[:, None, :] + off[None]).reshape(-1, 3)
            tid = np.repeat(np.arange(len(tpos)), len(off))
            good = scene.valid(lamp)
            good[good] = ~trace_segments(scene.tris, lamp[good], tpos[tid[good]], tag=tag + "_los", tree=scene.tree)
            kind += [SPOT] * int(good.sum())
            cpos.append(lamp[good])
            ctarget.append(tid[good])
        fl = flare_points(b)
        fl = fl[(scene.cluster(fl) >= 0) & in_reach(fl)] if len(fl) else fl
        if len(fl):
            kind += [FLARE] * len(fl)
            cpos.append(fl)
            ctarget.append(np.full(len(fl), -1))
    cbonus = [np.ones(len(k_)) for k_ in cpos]
    for name_ in ext_cands:
        ctx_ = dict(stock=stock, scene=scene, roi=roi, slot=slot, seed=seed, n_real=n_real, log=log, lo=lo, hi=hi,
                    in_reach=in_reach, tag="s3_%s_c%s%s" % (scene.tag, name_, slot))
        p_, b_ = ext_module(name_).candidates(ctx_, **ext_kw.get(name_, {}))
        p_ = np.asarray(p_, np.float64).reshape(-1, 3)
        log("  %s candidates: %d" % (name_, len(p_)))
        if len(p_):
            kind += [POINT] * len(p_)
            cpos.append(p_)
            ctarget.append(np.full(len(p_), -1))
            cbonus.append(np.broadcast_to(np.asarray(b_, np.float64), (len(p_),)).copy())
    cbonus = np.concatenate(cbonus)
    kind, cpos, ctarget = np.array(kind), np.concatenate(cpos), np.concatenate(ctarget)
    lights = [unit_light(k, p, tpos[t] if t >= 0 else None) for k, p, t in zip(kind, cpos, ctarget)]
    R = [forward.to_sampled(scene, i, g) for i, g in forward.responses(scene, lights, tag, envelope=False, cut=CUT)]
    keep = np.array([int((r[0] < n_grid_end).sum()) >= 8 for r in R])      # extension rows do not admit candidates
    kind, cpos, ctarget, R = kind[keep], cpos[keep], ctarget[keep], [r for r, k in zip(R, keep) if k]
    cbonus = cbonus[keep]
    cdir = np.zeros((len(R), 3))
    gsuns = None
    if grid_suns and max_suns > 0:           # max_suns 0: suns fixed elsewhere (tile passes after the first)
        from tools.rend2.relight_probe import gridsun
        if isinstance(grid_suns, (list, tuple)):     # explicit [[el, az], ...] (diagnostics: another list's suns)
            gsuns = [dict(direction=np.array([np.cos(np.radians(az_)) * np.cos(np.radians(el_)), np.sin(np.radians(az_)) * np.cos(np.radians(el_)),
                                              np.sin(np.radians(el_))]), rgb=[255.0, 255.0, 255.0], clipped=True) for el_, az_ in grid_suns]
        elif grid_sky:                               # sky light from the clean grid points (gridsun.sky_model)
            gsuns = gridsun.sky_model(stock, log=log, **(grid_sky_kw or {}))
            if not gsuns:                            # no clean grid points (academy3, hoth3): the found suns
                gsuns = gridsun.find(stock, **GRIDSUN_OPTS[0])["suns"]
                grid_sky = "fallback"
        elif grid_suns == "fit":                     # visibility fit at the grid points (gridsun.GridFit)
            gsuns = gridsun.fitted_suns(stock)
        else:
            gsuns = gridsun.find(stock, **GRIDSUN_OPTS[0])["suns"]
        log("  grid suns: %s" % ["el %.1f az %.1f" % gridsun.eldeg(s_["direction"]) for s_ in gsuns])
    if scene.has_sky and max_suns > 0 and (gsuns is None or gsuns):     # tile mode fixes the suns and bakes them into the background
        sd = [[0.0, 0.0, 1.0]]
        for el in np.radians(np.arange(10, 86, 8)):
            for az in np.radians(np.arange(0, 360, max(12, 12 / np.cos(el)))):
                sd.append([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)])
        sd = np.array(sd)
        if oracle_suns:           # DIAGNOSTIC ONLY, not blind: the true sun directions from the Raven source
            from tools.rend2.relight_probe.sources import parse_map, SRC, vec
            ents_ = parse_map(SRC / PAIRS[stock])
            tg_ = {e["targetname"]: np.array(vec(e["origin"])) for e in ents_ if "targetname" in e and "origin" in e}
            sd = np.array([(np.array(vec(e["origin"])) - tg_[e["target"]]) / np.linalg.norm(np.array(vec(e["origin"])) - tg_[e["target"]])
                           for e in ents_ if e.get("_sun") == "1" and e.get("target") in tg_])
        if gsuns:
            sd = np.array([s_["direction"] for s_ in gsuns] + (list(sd) if sun_extra else []))
        S = [forward.to_sampled(scene, i, g) for i, g in forward.sun_responses(scene, sd, tag)]
        if sun_patch_weight and gsuns and float(sun_patch_weight) != 1.0:
            # sun patches (luxel rows a grid sun reaches) at a higher weight: a few hundred patch luxels against
            # tens of thousands of lamp-lit rows, and every new group of rows dimmed them (academy3)
            w2 = np.ones(N)
            for i_, g_ in S:
                k_ = i_[(i_ < n_real) & (g_ > 0)]
                w2[k_] = float(sun_patch_weight)
            R = [(i_, g_ * w2[i_]) for i_, g_ in R]
            S = [(i_, g_ * w2[i_]) for i_, g_ in S]
            fl_, cn_ = unpack_floor(floor)
            if not censor_luxel and W is None:
                cn_ = np.broadcast_to((y_abs.max(1) >= 250)[:, None], fl_.shape)
            y = y * w2[:, None]
            floor = np.where(cn_, -fl_ * w2[:, None] - 1.0, fl_ * w2[:, None])
            SAT[0] = np.inf
            W = w2 if W is None else W * w2
            scene.W = W
            log("  sun patch rows: %d at weight %g" % (int((w2 != 1.0).sum()), float(sun_patch_weight)))
        R += S
        kind = np.concatenate([kind, np.full(len(S), SUN)])
        cpos = np.concatenate([cpos, np.full((len(S), 3), np.nan)])
        ctarget = np.concatenate([ctarget, np.full(len(S), -1)])
        cbonus = np.concatenate([cbonus, np.ones(len(S))])
        cdir = np.concatenate([cdir, sd])
    log("%s %s: luxels %d (evaluated %d), candidates: %d point, %d spot on %d targets, %d flare, %d sun; responses in %.0f s, nnz %d"
        % (stock, mode, N, len(scene.pos), (kind == POINT).sum(), (kind == SPOT).sum(), len(tpos), (kind == FLARE).sum(), (kind == SUN).sum(),
           time.time() - t0, sum(len(r[0]) for r in R)))
    ptr = np.cumsum([0] + [len(r[0]) for r in R])
    fi = np.concatenate([r[0] for r in R])
    fv = np.concatenate([r[1] for r in R]).astype(np.float64)
    fc = np.repeat(np.arange(len(R)), np.diff(ptr))
    norm2 = np.bincount(fc, weights=fv * fv, minlength=len(R)) + 1e-9
    bonus = np.where(kind == SPOT, 1.25, np.where(kind == FLARE, 1.5, 1.0)) * cbonus      # candidates backed by a clue

    # ---- greedy selection
    st_ = dict(chosen=[], G=np.zeros((N, 0), order="F"), a=np.zeros((0, 3)), P=np.zeros((N, 3)), used=set(), suns=[], sdir={})
    # grid_lam_real: the acceptance threshold lam x sse0 from the luxel rows only (grid rows carry large
    # directed values and would raise the bar every lamp has to clear)
    sse0 = sse_of(st_["P"][:n_real], y[:n_real], floor[:n_real]) if grid_lam_real else sse_of(st_["P"], y, floor)
    sun_idx = np.flatnonzero(kind == SUN)
    pool = None
    if refine_sun and len(sun_idx):
        pR = []
        for c in sun_idx:
            d = np.zeros(N)
            d[R[c][0]] = R[c][1]
            pR.append(d)
        pool = (cdir[sun_idx], pR)

    def sun_pass(chosen, G, a, P, local=True, scan=None):
        """Refine the directions of the suns chosen so far; points chosen later adapt to the corrected suns."""
        tmp = [dict(kind=int(kind[c]), direction=st_["sdir"].get(j, cdir[c]).copy(), anchor=cdir[c]) for j, c in enumerate(chosen)]
        G, a, P = refine_suns(scene, tmp, G, a, P, y, floor, tag, log, steps=(8.0, 4.0, 2.0) if local else (), pool=pool,
                              scan=scan, cone=cone)
        for j, t_ in enumerate(tmp):
            if t_["kind"] == SUN:
                st_["sdir"][j] = t_["direction"]
        st_["suns"][:] = [st_["sdir"][j] for j, c in enumerate(chosen) if kind[c] == SUN and a[j].max() > 0]
        return G, a, P

    def greedy(allow_suns):
        chosen, G, a, P = st_["chosen"], st_["G"], st_["a"], st_["P"]
        used_targets, sun_dirs = st_["used"], st_["suns"]
        while len(chosen) < max_lights:
            r, _ = resid(P, y, floor)
            score = np.zeros(len(R))
            for ch in range(3):
                score += np.maximum(np.bincount(fc, weights=fv * r[fi, ch], minlength=len(R)), 0) ** 2
            score /= norm2
            score[chosen] = 0
            if used_targets:
                score[np.isin(ctarget, list(used_targets))] = 0            # one spot per target
            sm = kind == SUN
            if not allow_suns or len(sun_dirs) >= max_suns:
                score[sm] = 0
            elif sun_dirs:
                score[sm & ((cdir @ np.array(sun_dirs).T).max(1) > np.cos(np.radians(25)))] = 0
            order = np.argsort(-(score * bonus))[:300]
            if score[order[0]] < lam * sse0:
                break
            batch = []
            for c in order:                       # several picks per scoring pass, kept far apart
                if score[c] < max(lam * sse0, 0.25 * score[order[0]]) or len(batch) >= 6:
                    break
                if kind[c] == SUN:
                    if batch:
                        continue
                elif any(kind[k] != SUN and np.linalg.norm(cpos[k] - cpos[c]) < 384 for k in batch):
                    continue
                batch.append(int(c))
            if not batch:
                break
            cols = np.zeros((N, len(batch)))
            for k, c in enumerate(batch):
                cols[R[c][0], k] = R[c][1]
                if kind[c] == SPOT:
                    used_targets.add(int(ctarget[c]))
                if kind[c] == SUN:
                    sun_dirs.append(cdir[c])
                    FITN[1].add(len(chosen) + k)
            first = len(chosen)
            chosen += batch
            G = np.asfortranarray(np.concatenate([G, cols], 1))
            a = np.concatenate([a, np.zeros((len(batch), 3))])
            a, P = cd(G, a, y, floor, P, range(first, len(chosen)), 2)
            if len(chosen) // 24 != first // 24:
                a, P = cd(G, a, y, floor, P, range(len(chosen)), 3)
                log("    %d lights, sse %.3f of start, %.0f s" % (len(chosen), sse_of(P, y, floor) / sse0, time.time() - t0))
            if refine_sun and any(kind[chosen[j]] == SUN for j in range(len(chosen))) and \
                    (any(kind[c] == SUN for c in batch) or len(chosen) // 48 != first // 48):
                G, a, P = sun_pass(chosen, G, a, P, scan=sun_scan if any(kind[c] == SUN for c in batch) else None)
        a, P = cd(G, a, y, floor, P, range(len(chosen)), 25)
        st_.update(G=G, a=a, P=P)

    cone = sun_cone if gsuns else None
    if gsuns:
        # every grid sun is in from the start; the greedy then adds lamps only
        sidx = list(np.flatnonzero(kind == SUN))[:len(gsuns)]
        cols = np.zeros((N, len(sidx)))
        for k, c in enumerate(sidx):
            cols[R[c][0], k] = R[c][1]
            st_["suns"].append(cdir[c])
            FITN[1].add(k)
        st_["chosen"] += [int(c) for c in sidx]
        if grid_sky == "fixed":
            # the sky as measured on the clean grid points, within 10%: known light the lamps must not take
            for k, s_ in enumerate(gsuns):
                c_ = np.asarray(s_["rgb"], float)
                BOUNDS[k] = (0.9 * c_, 1.1 * c_)
                KEEP.add(k)
            log("  grid sky fixed: %d suns (%d dome), lum %s" % (len(gsuns), sum(bool(s_.get("dome")) for s_ in gsuns),
                                                               [round(float(np.asarray(s_["rgb"]) @ np.array([0.3, 0.59, 0.11]))) for s_ in gsuns]))
        elif grid_sun_light:
            for k, s_ in enumerate(gsuns):
                c_ = np.asarray(s_["rgb"], float)
                BOUNDS[k] = (0.8 * c_, np.full(3, np.inf) if s_["clipped"] else 1.05 * c_)
                KEEP.add(k)
            log("  grid sun light bounds: %s" % [(np.round(BOUNDS[k][0]).tolist(), "clipped" if gsuns[k]["clipped"] else np.round(BOUNDS[k][1]).tolist())
                                                for k in range(len(gsuns))])
        st_["G"] = np.asfortranarray(cols)
        st_["a"] = np.zeros((len(sidx), 3))
        st_["a"], st_["P"] = cd(st_["G"], st_["a"], y, floor, st_["P"], range(len(sidx)), 4)
        if refine_sun:
            st_["G"], st_["a"], st_["P"] = sun_pass(st_["chosen"], st_["G"], st_["a"], st_["P"], scan=sun_scan)
        if sun_extra:
            max_suns = len(gsuns) + int(sun_extra)
        greedy(bool(sun_extra))
    else:
        greedy(True)
    # Raven's weakest directional light is at least a third of its strongest (t1_rail 98 / 287); weaker ones
    # the fit picks up are fill light seen through windows. Remove them and let point lights take over.
    ch_, a_ = st_["chosen"], st_["a"]
    sun_cols = [j for j, c in enumerate(ch_) if kind[c] == SUN]
    if sun_cols and (not gsuns or sun_extra):
        top = max(a_[j].max() for j in sun_cols)
        weak = [j for j in sun_cols if a_[j].max() < weak_sun * top and (not gsuns or j >= len(gsuns))]
        if weak:
            G_ = st_["G"]
            for j in weak:
                st_["P"] -= G_[:, j, None] * a_[j][None]
                G_[:, j], a_[j] = 0.0, 0.0
            log("  removed %d weak suns (below %.0f%% of the strongest)" % (len(weak), 100 * weak_sun))
            greedy(False)
    for round_ in range(int(resid_seeds)):
        r_, _ = resid(st_["P"], y, floor)
        sp_ = residual_seeds(T["pos"][:n_real], T["nrm"][:n_real], r_[:n_real], scene, **(resid_seed_kw or {}))
        sp_ = sp_[in_reach(sp_)] if len(sp_) else sp_
        if not len(sp_):
            break
        Rn = [forward.to_sampled(scene, i, g) for i, g in
              forward.responses(scene, [unit_light(POINT, p_) for p_ in sp_], "%s_rs%d" % (tag, round_), envelope=False, cut=CUT)]
        kn = np.array([int((r[0] < n_grid_end).sum()) >= 8 for r in Rn])
        sp_, Rn = sp_[kn], [r for r, k in zip(Rn, kn) if k]
        if not len(Rn):
            break
        R += Rn
        kind = np.concatenate([kind, np.full(len(Rn), POINT)])
        cpos = np.concatenate([cpos, sp_])
        ctarget = np.concatenate([ctarget, np.full(len(Rn), -1)])
        cdir = np.concatenate([cdir, np.zeros((len(Rn), 3))])
        cbonus = np.concatenate([cbonus, np.full(len(Rn), float((resid_seed_kw or {}).get("bonus", 1.0)))])
        ptr = np.cumsum([0] + [len(r[0]) for r in R])
        fi = np.concatenate([r[0] for r in R])
        fv = np.concatenate([r[1] for r in R]).astype(np.float64)
        fc = np.repeat(np.arange(len(R)), np.diff(ptr))
        norm2 = np.bincount(fc, weights=fv * fv, minlength=len(R)) + 1e-9
        bonus = np.where(kind == SPOT, 1.25, np.where(kind == FLARE, 1.5, 1.0)) * cbonus
        n0_ = len(st_["chosen"])
        greedy(False)
        log("  residual seeds round %d: %d candidates, %d lamps added (%d from seeds), sse %.3f of start"
            % (round_ + 1, len(Rn), len(st_["chosen"]) - n0_, sum(c >= len(R) - len(Rn) for c in st_["chosen"][n0_:]),
               sse_of(st_["P"], y, floor) / sse0))
    chosen, G, a, P = st_["chosen"], st_["G"], st_["a"], st_["P"]
    sel = [dict(kind=int(kind[c]), origin=cpos[c].copy(), target=int(ctarget[c]), direction=st_["sdir"].get(j, cdir[c]).copy(),
                anchor=cdir[c]) for j, c in enumerate(chosen)]
    if refine_sun:
        G, a, P = refine_suns(scene, sel, G, a, P, y, floor, tag, log, pool=pool, scan=sun_scan, cone=cone)
    log("  picked %d (%s), own R2 %.3f in %.0f s" % (len(sel), ", ".join("%d %s" % (sum(s_["kind"] == k for s_ in sel), KIND[k]) for k in KIND),
                                                  r2_of(P, y, floor), time.time() - t0))

    # ---- position refinement of points and spot lamps (Jacobi pattern search); flares stay where they are
    mov = [j for j, s_ in enumerate(sel) if s_["kind"] in (POINT, SPOT)]
    for st in (32.0, 16.0, 8.0, 32.0, 16.0, 8.0):
        if not mov:
            break
        moves = np.array([[st, 0, 0], [-st, 0, 0], [0, st, 0], [0, -st, 0], [0, 0, st], [0, 0, -st]])
        trial = (np.array([sel[j]["origin"] for j in mov])[:, None] + moves[None]).reshape(-1, 3)
        owner = np.repeat(mov, 6)
        ok_t = scene.valid(trial)
        for t in np.flatnonzero(ok_t):
            if sel[owner[t]]["kind"] == SPOT and np.linalg.norm(trial[t] - tpos[sel[owner[t]]["target"]]) < 12:
                ok_t[t] = False
        idx_t = np.flatnonzero(ok_t)
        tl = [unit_light(sel[owner[t]]["kind"], trial[t], tpos[sel[owner[t]]["target"]] if sel[owner[t]]["kind"] == SPOT else None)
              for t in idx_t]
        Rt = dict(zip(idx_t.tolist(), dense_responses(scene, tl, tag + "_r"))) if tl else {}
        moved = 0
        for k, j in enumerate(mov):
            g0 = np.array(G[:, j])
            Pw = P - g0[:, None] * a[j][None]
            best, bam, bg, bp = swap_cost(g0, g0, a[j], Pw, y, floor, j)[0], None, None, None
            for m in range(6):
                t = k * 6 + m
                if t not in Rt:
                    continue
                cst, am = swap_cost(Rt[t], g0, a[j], Pw, y, floor)
                if cst < best - 1e-3 * abs(best):
                    best, bam, bg, bp = cst, am, Rt[t], trial[t]
            if bg is not None:
                P = Pw + bg[:, None] * bam[None]
                G[:, j], a[j] = bg, bam
                sel[j]["origin"] = bp.copy()
                moved += 1
        a, P = cd(G, a, y, floor, P, range(len(sel)), 6)
        log("  refine step %g: moved %d, own R2 %.3f" % (st, moved, r2_of(P, y, floor)))

    if refine_sun:
        G, a, P = refine_suns(scene, sel, G, a, P, y, floor, tag, log, steps=(4.0, 2.0, 1.0, 0.5) if sun_scan else (4.0, 2.0, 1.0),
                              scan=sun_scan, cone=cone)
    typed = False
    if oracle_types:                   # DIAGNOSTIC ONLY, not blind: the map's true light types (not positions)
        type_dict = oracle_type_dict(stock)
    if isinstance(type_dict, str) and type_dict.startswith("auto"):
        # blind: K types estimated from the free solution, then assign / refit alternated
        lam_j = [j for j, s_ in enumerate(sel) if s_["kind"] in (POINT, SPOT, FLARE) and a[j].max() > 0]
        if len(lam_j) >= 6:
            types_ = auto_types(a, lam_j, int(type_dict[4:] or 12), seed)
            for _ in range(3):
                G, a, P = type_pass(scene, sel, G, a, P, y, floor, types_, tpos, tag, log, sweeps=1)
                types_, a, P = refit_types(sel, G, a, P, y, floor, types_)
            G, a, P = type_pass(scene, sel, G, a, P, y, floor, types_, tpos, tag, log, sweeps=1)
            types_, a, P = refit_types(sel, G, a, P, y, floor, types_)
            log("  blind types: %s" % np.round(types_[sorted({s_["type"] for j, s_ in enumerate(sel) if "type" in s_ and a[j].max() > 0})]).tolist())
            typed = True
    elif type_dict is not None and len(type_dict):
        G, a, P = type_pass(scene, sel, G, a, P, y, floor, type_dict, tpos, tag, log)
        typed = True
    # ---- shorten the list
    thr = lam * sse0
    if spot_radii:
        sj = [j for j, s_ in enumerate(sel) if s_["kind"] == SPOT and a[j].max() > 0]
        tl, owner, rads = [], [], []
        for j in sj:
            for r_ in spot_radii:
                tl.append(unit_light(SPOT, sel[j]["origin"], tpos[sel[j]["target"]], radius=float(r_)))
                owner.append(j)
                rads.append(float(r_))
        Rr = dense_responses(scene, tl, tag + "_rad") if tl else []
        changed = 0
        for j in sj:
            g0 = np.array(G[:, j])
            Pw = P - g0[:, None] * a[j][None]
            base = swap_cost(g0, g0, a[j], Pw, y, floor)[0]
            best, bam, bg_, br = base, None, None, None
            for t in [t for t in range(len(owner)) if owner[t] == j]:
                cst, am = swap_cost(Rr[t], g0, a[j], Pw, y, floor)
                # the default has to lose by more than what one accepted light is worth
                if am is not None and cst < base - thr and cst < best:
                    best, bam, bg_, br = cst, am, Rr[t], rads[t]
            if bg_ is not None:
                P = Pw + bg_[:, None] * bam[None]
                G[:, j], a[j] = bg_, bam
                sel[j]["radius"] = br
                changed += 1
        a, P = cd(G, a, y, floor, P, range(len(sel)), 6)
        log("  spot radius: %d of %d spots take another radius (%s), own R2 %.3f"
            % (changed, len(sj), sorted({s_.get("radius", 64.0) for s_ in sel if s_["kind"] == SPOT}), r2_of(P, y, floor)))
    # A spot's footprint on the surface has the same size whatever the lamp distance, so a far bright lamp and
    # a near dim one fit almost equally. Of the near-equal fits take the one with the least light.
    if spot_pull and not typed:      # the pull refits the amplitude
        sj = [j for j, s_ in enumerate(sel) if s_["kind"] == SPOT and a[j].max() > 0]
        trial, owner = [], []
        for j in sj:
            t_ = tpos[sel[j]["target"]]
            d = sel[j]["origin"] - t_
            L_ = float(np.linalg.norm(d))
            for dd in SPOT_DISTS:
                if dd < 0.8 * L_:
                    trial.append(t_ + d / L_ * dd)
                    owner.append(j)
        pulled = 0
        if trial:
            trial = np.array(trial)
            okp = scene.valid(trial)
            idx_p = np.flatnonzero(okp)
            Rp = dict(zip(idx_p.tolist(), dense_responses(scene, [unit_light(SPOT, trial[t], tpos[sel[owner[t]]["target"]],
                                                                             radius=sel[owner[t]].get("radius", 64.0)) for t in idx_p],
                                                          tag + "_p"))) if len(idx_p) else {}
            for j in sj:
                g0 = np.array(G[:, j])
                Pw = P - g0[:, None] * a[j][None]
                base = sse_of(P, y, floor)
                best = None
                for t in [t for t in range(len(owner)) if owner[t] == j and t in Rp]:
                    cst, am = swap_cost(Rp[t], g0, a[j], Pw, y, floor)
                    if am is None:
                        continue
                    Pn = Pw + Rp[t][:, None] * am[None]
                    inc = sse_of(Pn, y, floor) - base
                    if inc < thr * float(spot_pull_mult) and (best is None or am.max() < best[0]):
                        best = (am.max(), t, am, Pn)
                if best is not None and best[0] < a[j].max():
                    _, t, am, Pn = best
                    P = Pn
                    G[:, j], a[j] = Rp[t], am
                    sel[j]["origin"] = trial[t].copy()
                    pulled += 1
        log("  pulled %d of %d spot lamps toward their targets, own R2 %.3f" % (pulled, len(sj), r2_of(P, y, floor)))
    act = np.ones(len(sel), bool)
    # A bright true lamp is often fitted as a ring of weaker ones 130-250 units around it (kor1 "ambient" lamps
    # of 1000 as 80-440 lamps): pairs within merge_r merge, again and again (merge_passes) so a ring collapses
    # pair by pair, and the merged lamp may move off the weighted midpoint by merge_search units per axis.
    mthr = thr * float(merge_mult)
    for pass_ in range(int(merge_passes) if not typed else 0):     # typed lamps keep their amplitudes
        pj = [j for j, s_ in enumerate(sel) if s_["kind"] == POINT and a[j].max() > 0 and act[j]]
        pairs = []
        for x in range(len(pj)):
            for z in range(x + 1, len(pj)):
                d = float(np.linalg.norm(sel[pj[x]]["origin"] - sel[pj[z]]["origin"]))
                if d < float(merge_r):
                    pairs.append((d, pj[x], pj[z]))
        pairs.sort()
        if not pairs:
            break
        offs = [np.zeros(3)]
        if merge_search:
            for ax in range(3):
                for sg in (-1.0, 1.0):
                    o_ = np.zeros(3)
                    o_[ax] = sg * float(merge_search)
                    offs.append(o_)
        mid, mk = [], []
        for k, (d, i, j) in enumerate(pairs):
            wi, wj = a[i].max(), a[j].max()
            m_ = (sel[i]["origin"] * wi + sel[j]["origin"] * wj) / max(wi + wj, 1e-9)
            for o_ in offs:
                mid.append(m_ + o_)
                mk.append(k)
        mid, mk = np.array(mid), np.array(mk)
        okm = scene.valid(mid)
        idx_m = np.flatnonzero(okm)
        Rm = dict(zip(idx_m.tolist(), dense_responses(scene, [unit_light(POINT, m) for m in mid[okm]], tag + "_m%d" % pass_))) if len(idx_m) else {}
        merged = 0
        for k, (d, i, j) in enumerate(pairs):
            if not (act[i] and act[j]) or a[i].max() <= 0 or a[j].max() <= 0:
                continue
            gi, gj = np.array(G[:, i]), np.array(G[:, j])
            Pw = P - gi[:, None] * a[i][None] - gj[:, None] * a[j][None]
            before = sse_of(P, y, floor)
            best = None
            for t in np.flatnonzero(mk == k):
                if t not in Rm:
                    continue
                cst, am = swap_cost(Rm[t], np.maximum(gi, gj), a[i] + a[j], Pw, y, floor)
                if am is None:
                    continue
                Pn = Pw + Rm[t][:, None] * am[None]
                inc = sse_of(Pn, y, floor) - before
                if best is None or inc < best[0]:
                    best = (inc, t, am, Pn)
            if best is not None and best[0] < mthr:
                _, t, am, Pn = best
                P = Pn
                G[:, i], a[i] = Rm[t], am
                sel[i]["origin"] = mid[t].copy()
                G[:, j], a[j] = 0.0, 0.0
                act[j] = False
                merged += 1
        a, P = cd(G, a, y, floor, P, np.flatnonzero(act), 6)
        log("  merge pass %d: merged %d of %d pairs within %.0f, own R2 %.3f" % (pass_, merged, len(pairs), float(merge_r), r2_of(P, y, floor)))
        if not merged:
            break
    dropped = 0
    while True:
        best = None
        for j in np.flatnonzero(act):
            g = G[:, j]
            nz = np.flatnonzero(g)
            if not len(nz) or a[j].max() <= 0:
                best = (-1.0, j)
                break
            if j in KEEP:                          # a grid sun with its light from the stock grid is not optional
                continue
            d = float((resid(P[nz] - g[nz, None] * a[j][None], y[nz], floor[nz])[0] ** 2).sum()
                      - (resid(P[nz], y[nz], floor[nz])[0] ** 2).sum())
            if best is None or d < best[0]:
                best = (d, j)
        if best is None or best[0] > thr * float(merge_mult):
            break
        j = best[1]
        P -= G[:, j, None] * a[j][None]
        G[:, j], a[j] = 0.0, 0.0
        act[j] = False
        dropped += 1
        a, P = cd(G, a, y, floor, P, np.flatnonzero(act), 2)
    a, P = cd(G, a, y, floor, P, np.flatnonzero(act), 12)
    log("  dropped %d, kept %d, own R2 %.3f in %.0f s" % (dropped, int(act.sum()), r2_of(P, y, floor), time.time() - t0))

    out_lights, out_suns = [], []
    Wd = 1.0 if W is None else W                 # responses and the prediction go out unweighted
    for j in np.flatnonzero(act):
        s_ = sel[j]
        if s_["kind"] == SUN:
            if a[j].max() >= 4.0:
                out_suns.append(dict(direction=s_["direction"], code=a[j].copy(), g=np.array(G[:, j]) / Wd, bounds=BOUNDS.get(j)))
        elif a[j].max() >= 2.0:
            L = dict(kind=KIND[s_["kind"]], origin=s_["origin"].copy(), rgb=a[j].copy(), g=np.array(G[:, j]) / Wd)
            if s_["kind"] == SPOT:
                L.update(target=tnames[s_["target"]], target_origin=tpos[s_["target"]].copy(), radius=float(s_.get("radius", 64.0)))
            out_lights.append(L)
    # internal state for diagnostics: the solver's own prediction on its luxels
    np.savez(ROOT / ("build/relight-probe/state_%s_%s%s.npz" % (scene.tag, mode, slot)), pos=T["pos"], nrm=T["nrm"], surf=T["surf"],
             rgb=T["rgb"], P=P if W is None else P / W[:, None], bg0=bg0, bg1=bg1, n_real=n_real)
    return dict(lights=out_lights, suns=out_suns, floor=bg1, T=T, y=y_abs, own_r2=r2_of(P, y, floor), targets=len(tpos), n_real=n_real)


# ---- bake and score ---------------------------------------------------------------------------------------

def to_map(lights, suns, sun_light=None, centre=None):
    """Lights-only .map text, plus the info_null targets the suns need (those go into the BSP entity lump).
    Spot targets are the info_null entities the stock BSP already has."""
    out, extra = ['{\n"classname" "worldspawn"\n}\n'], []
    for l in lights:
        m = float(l["rgb"].max())
        if m < 0.05:                              # "light 0" would mean the default 300
            continue
        tgt = '"target" "%s"\n' % l["target"] if l.get("kind") == "spot" else ""
        if tgt and l.get("radius", 64.0) != 64.0:
            tgt += '"radius" "%g"\n' % l["radius"]
        out.append('{\n"classname" "light"\n"origin" "%.1f %.1f %.1f"\n"light" "%.3f"\n"_color" "%.4f %.4f %.4f"\n%s}\n'
                   % (*l["origin"], m, *(l["rgb"] / m), tgt))
    for k, s in enumerate(suns):
        m = float(max(s["code"].max(), 1e-6))
        val = sun_light[k] if sun_light is not None else m
        o = centre + s["direction"] * 512.0
        out.append('{\n"classname" "light"\n"_sun" "1"\n"target" "rsun%d"\n"origin" "%.1f %.1f %.1f"\n"light" "%.3f"\n"_color" "%.4f %.4f %.4f"\n}\n'
                   % (k, *o, val, *(s["code"] / m)))
        extra.append('{\n"classname" "info_null"\n"targetname" "rsun%d"\n"origin" "%.1f %.1f %.1f"\n}\n' % (k, *centre))
    return "".join(out), "".join(extra)


def bake_score(stock, text, tag, slot):
    out, rc, dt = bake(stock, text[0], tag, RAVEN_OPTS, slot=slot, extra_ents=text[1])      # blind: no per-map compiler options
    return out, rc


def score_against_truth(stock, lights, suns):
    """Compare a recovered list with the Raven lights. Never used by the solver."""
    from tools.rend2.relight_probe.sources import parse_map, SRC, vec, num
    ents = parse_map(SRC / PAIRS[stock])
    tgt = {e["targetname"]: np.array(vec(e["origin"])) for e in ents if "targetname" in e and "origin" in e}
    tl = [e for e in ents if e.get("classname") == "light" and "origin" in e and e.get("_sun") != "1"]
    to = np.array([vec(e["origin"]) for e in tl])
    ti = np.array([num(e.get("light"), 300) * num(e.get("scale"), 1.0) for e in tl])
    row = dict(true_lights=len(tl), true_spots=sum(1 for e in tl if e.get("target") in tgt))
    if lights:
        ro = np.array([l["origin"] for l in lights])
        ri = np.array([l["rgb"].max() for l in lights])
        d_tr = np.array([np.linalg.norm(ro - p, axis=1).min() for p in to])
        d_rt = np.array([np.linalg.norm(to - p, axis=1).min() for p in ro])
        row.update(true_energy_within_64=round(float(ti[d_tr <= 64].sum() / ti.sum()), 3),
                   true_energy_within_128=round(float(ti[d_tr <= 128].sum() / ti.sum()), 3),
                   found_energy_within_64_of_true=round(float(ri[d_rt <= 64].sum() / ri.sum()), 3),
                   found_energy_within_128_of_true=round(float(ri[d_rt <= 128].sum() / ri.sum()), 3))
        true_spot = {e["target"]: np.array(vec(e["origin"])) for e in tl if e.get("target") in tgt}
        fs = [l for l in lights if l.get("kind") == "spot"]
        err = [float(np.linalg.norm(l["origin"] - true_spot[l["target"]])) for l in fs if l["target"] in true_spot]
        row.update(found_spots=len(fs), found_spots_on_true_target=len(err),
                   spot_lamp_within_64=int(sum(e <= 64 for e in err)),
                   spot_lamp_error_median=round(float(np.median(err)), 1) if err else None,
                   found_by_kind={k: sum(1 for l in lights if l.get("kind") == k) for k in ("point", "spot", "flare")})
    ts = []
    for e in ents:
        if e.get("_sun") == "1" and e.get("target") in tgt:
            d = np.array(vec(e["origin"])) - tgt[e["target"]]
            ts.append((d / np.linalg.norm(d), num(e.get("light"), 300)))
    row.update(true_suns=len(ts), found_suns=len(suns))
    if ts and suns:
        row["sun_errors_deg"] = [round(float(np.degrees(np.arccos(np.clip(max(s["direction"] @ d for d, _ in ts), -1, 1)))), 1) for s in suns]
        row["sun_light_found"] = [round(float(s["code"].max()), 1) for s in suns]
        row["sun_light_true"] = [v for _, v in ts]
    return row


def run(stock, mode, slot, rounds=4, roi=None, **kw):
    """roi: crop mode (crop.py). The context lights are baked with every round; scoring is left to crop.py."""
    res = solve(stock, mode, slot=slot, roi=roi, **kw)
    if kw.get("oracle_types") or kw.get("type_dict") is not None:
        rounds = 0                     # the rounds rescale every lamp on its own and would undo the types
    T, y, floor = res["T"], res["y"], res["floor"]      # floor: per-luxel bake of the empty list
    centre = (T["pos"].min(0) + T["pos"].max(0)) / 2
    tag = "blind_" + mode + (roi["tag"] if roi else "")       # crop bakes must not replace the full-map ones
    lights, suns = res["lights"], res["suns"]
    sun_light = [float(s["code"].max()) for s in suns] if suns else None      # a sun adds light * cos codes
    # Analysis by synthesis: the compiler is the forward model. Each round bakes the list and rescales every
    # light by the ratio stock/bake over the luxels that light is responsible for (multiplicative update).
    yy = np.maximum(y - floor, 0.0)
    best, history = None, []
    for it in range(rounds + 1):
        text = to_map(lights, suns, sun_light, centre)
        if roi:
            text = (text[0] + roi["context_ents"], text[1])
        out, rc = bake_score(stock, text, "%s_r%d" % (tag, it), slot)
        v = luxel_values(stock, out, T)
        ok = ~np.isnan(v).any(1)
        # luxel rows only: compare.match gave vertex rows the luxel of a neighbouring lightmapped face (t2_rancor
        # 616 of 2,621 rows, t1_rail all 1,727), and the rounds rescaled the lamps on those pairs (review 7.16)
        ok[int(res.get("n_real", len(ok))):] = False
        vv = np.maximum(v - floor, 0.0)
        err = float(((v[ok] - y[ok]) ** 2).mean())
        history.append(round(err, 1))
        if best is None or err < best[0]:
            best = (err, text, out, [l["rgb"].copy() for l in lights], None if sun_light is None else list(sun_light))
        if it == rounds:
            break
        use = ok & (y.max(1) < 250) & (v.max(1) < 250)
        if it == 0:
            gain = (yy[use] * vv[use]).sum() / max((vv[use] ** 2).sum(), 1e-9)
            for l in lights:
                l["rgb"] = l["rgb"] * gain
            continue
        for l in lights + suns:
            w = (l["g"][use, None] * (l["rgb"] if "rgb" in l else l["code"])[None])     # modelled share per luxel
            num, den = (w * yy[use]).sum(0), (w * vv[use]).sum(0)
            sc = np.clip(np.where(den > 1e-6, num / np.maximum(den, 1e-6), 1.0), 0.5, 2.0)
            if "rgb" in l:
                l["rgb"] = np.minimum(l["rgb"] * sc, float(kw.get("max_light", 3200.0) or np.inf))
            else:
                k = [id(x) for x in suns].index(id(l))
                sun_light[k] *= float(sc[int(l["code"].argmax())])
                if l.get("bounds") is not None:          # grid sun light: the rounds stay inside its bounds
                    ch = int(l["code"].argmax())
                    sun_light[k] = float(np.clip(sun_light[k], l["bounds"][0][ch], l["bounds"][1][ch]))
    err, text, out, rgbs, sun_light = best
    for l, c in zip(lights, rgbs):
        l["rgb"] = c
    if roi:
        Path(roi["out_map"]).write_text(text[0] + text[1])
        return dict(stock=stock, mode=mode, params=kw, lights=len(lights), suns=len(suns), targets=res["targets"],
                    own_r2=round(res["own_r2"], 3), fit_mse_by_round=history, rc=rc, bsp=str(out), fit_pos=res["T"]["pos"])
    r = compare(stock, out, n=12000, seed=0)
    row = dict(stock=stock, mode=mode, model="v3", params=kw, lights=len(lights), suns=len(suns), targets=res["targets"], own_r2=round(res["own_r2"], 3),
               fit_mse_by_round=history, corr=round(r["corr"], 3), r2=round(r["r2_raw"], 3), within8=round(r["within_8_codes"], 3), rc=rc)
    row.update(grid_compare(stock, out))
    if stock in PAIRS:
        row.update(score_against_truth(stock, lights, suns))
    (ROOT / ("build/relight-probe/blind_%s_%s.map" % (stock.replace("/", "_"), mode))).write_text(text[0] + text[1])
    return row


if __name__ == "__main__":
    stock, mode = sys.argv[1], sys.argv[2]
    kw, rounds = {}, 4
    for arg in sys.argv[3:]:
        if arg.startswith("rounds="):
            rounds = int(arg.split("=")[1])
            continue                  # key=value overrides of solve() parameters
        k, v = arg.split("=", 1)
        kw[k] = {"True": True, "False": False}.get(v, None) if v in ("True", "False") else (int(v) if v.isdigit() else float(v))
    row = run(stock, mode, "_" + mode + "".join("_%s%s" % kv for kv in sorted(kw.items())), rounds=rounds, **kw)
    print(json.dumps(row), flush=True)
    p = ROOT / "build/relight-probe/blind.json"
    old = json.loads(p.read_text()) if p.exists() else []
    p.write_text(json.dumps([o for o in old if not (o["stock"] == stock and o["mode"] == mode and o.get("model") == row["model"]
                                                    and o.get("params") == row["params"])] + [row], indent=1))
