"""Measurement 3: Raven's released sample .map sources (GtkRadiant 1.5 JA example maps).

For each sample map: inventory the authored lights, check that the source matches the
shipped stock BSP, measure how many lights sit at visible fixtures, and forward-render
the authored lights onto the stock style-0 lightmap with the calibrated q3map model to
see which lights carry the baked energy.
"""
import json
import re
import sys
from pathlib import Path

import numpy as np

from tools.rend2.relight_probe.bspdata import Bsp, trace_segments, ROOT
from tools.rend2.relight_probe.fixtures import classify, clusters, emitter_points, emitter_basis, nnls_cd

SRC = ROOT / "build" / "relight-probe" / "map-sources" / "base" / "maps"
Y = np.array([0.3, 0.59, 0.11])
KV = re.compile(r'"([^"]*)"\s+"([^"]*)"')


def parse_map(path):
    ents, depth, cur = [], 0, None
    for line in path.read_text(encoding="latin1").splitlines():
        s = line.strip()
        if s == "{":
            depth += 1
            if depth == 1:
                cur = {}
            continue
        if s == "}":
            if depth == 1:
                ents.append(cur)
            depth -= 1
            continue
        if depth == 1:
            m = KV.match(s)
            if m:
                cur.setdefault(m.group(1), m.group(2))
    return ents


def vec(s, default=None):
    try:
        return np.array([float(x) for x in s.split()])
    except Exception:
        return default


def num(s, default):
    m = re.match(r"\s*([-+0-9.eE]+)", s or "")
    try:
        return float(m.group(1)) if m else default
    except ValueError:
        return default


def authored_lights(ents):
    names = {}
    for e in ents:
        if "targetname" in e:
            names.setdefault(e["targetname"], e)
    out = []
    for e in ents:
        if not e.get("classname", "").lower().startswith("light"):
            continue
        org = vec(e.get("origin", ""))
        if org is None or len(org) != 3:
            continue
        col = vec(e.get("_color", "1 1 1"), np.ones(3))
        if col is None or len(col) != 3 or col.max() <= 0:
            col = np.ones(3)
        inten = num(e.get("light", e.get("_light", "300")), 300) * num(e.get("scale", "1"), 1)
        spot = None
        if e.get("target") in names and "origin" in names[e["target"]]:
            to = vec(names[e["target"]]["origin"])
            axis = to - org
            dist = max(np.linalg.norm(axis), 1e-3)
            spot = (axis / dist, (float(e.get("radius", 64)) + 16) / dist)
        out.append(dict(origin=org, color=col / col.max(), intensity=inten, spot=spot,
                        flags=int(num(e.get("spawnflags", "0"), 0)), switched=("targetname" in e),
                        style=e.get("style", e.get("_style"))))
    return out


def light_contrib(texels, tris, lights, tag, max_dist=4096.0):
    """[N, L] luminance-agnostic scalar contributions (compiler units) with visibility."""
    N, L = len(texels["pos"]), len(lights)
    C = np.zeros((N, L), np.float32)
    origin = texels["pos"] + texels["nrm"]
    pt, pl, pv, so, se = [], [], [], [], []
    for j, l in enumerate(lights):
        dv = l["origin"][None] - texels["pos"]
        d = np.linalg.norm(dv, axis=1)
        cos = np.clip(np.einsum("ij,ij->i", dv / np.maximum(d, 1e-6)[:, None], texels["nrm"]), 0, 1)
        P = l["intensity"] * 7500.0
        if l["flags"] & 1 and l["spot"] is None:      # linear, no angle attenuation
            s = np.maximum(0, P / 8000.0 - d) * (cos > 0)
        else:
            s = P * cos / np.maximum(d, 16.0) ** 2
        if l["spot"] is not None:
            axis, rbd = l["spot"]
            along = -dv @ axis
            rad_at = rbd * along
            radial = np.linalg.norm(-dv - along[:, None] * axis[None], axis=1)
            f = np.where(radial >= rad_at, 0.0, np.where(radial > rad_at - 32, (rad_at - radial) / 32, 1.0))
            s = s * np.where(along > 0, f, 0.0)
        ok = np.flatnonzero((s > 0.5) & (d < max_dist))
        if len(ok) == 0:
            continue
        pt.append(ok); pl.append(np.full(len(ok), j)); pv.append(s[ok])
        so.append(origin[ok]); se.append(np.broadcast_to(l["origin"], (len(ok), 3)))
    if pt:
        pt, pl, pv = np.concatenate(pt), np.concatenate(pl), np.concatenate(pv)
        occ = trace_segments(tris, np.concatenate(so), np.concatenate(se), tag=tag)
        np.add.at(C, (pt[~occ], pl[~occ]), pv[~occ])
    return C


def aabb_dist(p, lo, hi):
    return np.linalg.norm(np.maximum(0, np.maximum(lo - p, p - hi)), axis=-1)


def run(sample, stock, n_texels=9000):
    path = SRC / sample
    ents = parse_map(path)
    L = authored_lights(ents)
    b = Bsp(stock)
    # --- does this source correspond to the shipped BSP? compare point-entity origins
    bsp_orgs = {tuple(np.round(vec(e["keys"]["origin"]))) for e in b.entities
                if "origin" in e["keys"] and not e["keys"].get("classname", "").startswith("light")
                and vec(e["keys"]["origin"]) is not None and len(vec(e["keys"]["origin"])) == 3}
    src_orgs = {tuple(np.round(vec(e["origin"]))) for e in ents if "origin" in e and not e.get("classname", "").startswith("light")
                and vec(e["origin"]) is not None and len(vec(e["origin"])) == 3}
    match = len(bsp_orgs & src_orgs) / max(len(bsp_orgs), 1)

    kinds = {si: k for si in range(len(b.shader_names)) if (k := classify(b, si))}
    cl = clusters(b, kinds)
    lo = np.array([c["tri"].reshape(-1, 3).min(0) for c in cl]) if cl else np.zeros((0, 3))
    hi = np.array([c["tri"].reshape(-1, 3).max(0) for c in cl]) if cl else np.zeros((0, 3))
    org = np.array([l["origin"] for l in L])
    if cl:
        dfix = np.min(aabb_dist(org[:, None, :], lo[None], hi[None]), axis=1)
        dfix_sl = np.min(aabb_dist(org[:, None, :], lo[None][:, [c["kind"] == "surfacelight" for c in cl]],
                                   hi[None][:, [c["kind"] == "surfacelight" for c in cl]]), axis=1) \
            if any(c["kind"] == "surfacelight" for c in cl) else np.full(len(L), np.inf)
    else:
        dfix = dfix_sl = np.full(len(L), np.inf)

    # --- lights hugging geometry vs. hanging in open air: 26 probe segments of 24 WU
    dirs = np.array([[x, y, z] for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) if (x, y, z) != (0, 0, 0)], float)
    dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
    tris_all = b.occluder_triangles()
    O = np.repeat(org, len(dirs), 0)
    near_hit = trace_segments(tris_all, O, O + np.tile(dirs, (len(org), 1)) * 24.0, tag="air").reshape(len(org), len(dirs)).any(1)
    models = [vec(e["origin"]) for e in ents if e.get("classname", "").startswith("misc_model") and "origin" in e]
    models = np.array([m_ for m_ in models if m_ is not None and len(m_) == 3])
    dmodel = np.min(np.linalg.norm(org[:, None] - models[None], axis=2), 1) if len(models) else np.full(len(org), np.inf)

    # --- forward render static (non-switched) authored lights onto stock style-0 lightmap
    T = b.texels(slots=(0,))
    m = (T["style"] == 0) & (T["rgb"].max(1) < 250)
    idx = np.flatnonzero(m)
    rng = np.random.default_rng(3)
    if len(idx) > n_texels:
        idx = rng.choice(idx, n_texels, replace=False)
    S = {k: v[idx] for k, v in T.items()}
    tris = b.occluder_triangles()
    static = [i for i, l in enumerate(L) if not l["switched"]]
    C = light_contrib(S, tris, [L[i] for i in static], tag="src")
    col = np.array([L[i]["color"] for i in static])
    obs = S["rgb"].astype(np.float64)
    pred_rgb = C.astype(np.float64) @ col                     # N,3 compiler units
    # surface-light clusters (q3map_surfacelight) as extra emitters with free non-negative amplitude
    sl = [c for c in cl if c["kind"] == "surfacelight"][:200]
    Gs, _ = emitter_basis(S, tris, [emitter_points(c) for c in sl], tag="srcsl") if sl else (np.zeros((len(obs), 0)), 0)
    res = dict(sample=sample, stock=stock, lights=len(L), static_lights=len(static),
               switched=int(sum(l["switched"] for l in L)), spots=int(sum(l["spot"] is not None for l in L)),
               linear=int(sum((l["flags"] & 1) and l["spot"] is None for l in L)),
               entity_origin_match=round(match, 3),
               intensity_pct=np.percentile([l["intensity"] for l in L], [10, 50, 90, 99]).round(0).tolist(),
               near_fixture={str(r): float((dfix <= r).mean()) for r in (16, 32, 64, 128)},
               near_surfacelight={str(r): float((dfix_sl <= r).mean()) for r in (16, 32, 64, 128)},
               texels=int(len(obs)), surfacelight_clusters=len(sl),
               within_24_of_geometry=float(near_hit.mean()), within_64_of_misc_model=float((dmodel <= 64).mean()),
               minlight=b.worldspawn.get("_minlight"), ambient_key=b.worldspawn.get("ambient"))
    # fit: obs = amb + g * pred_rgb + sum a_j Gs_j    (amb, g, a >= 0) per channel, shared g via luminance
    for variant in ("lights", "lights+surfacelight"):
        cols = [np.ones(len(obs)), pred_rgb @ Y]
        if variant.endswith("surfacelight") and Gs.shape[1]:
            cols += [Gs[:, j] for j in range(Gs.shape[1])]
        A = np.stack(cols, 1)
        sc = np.maximum(np.linalg.norm(A, axis=0), 1e-12)
        x = nnls_cd(A / sc, obs @ Y) / sc
        pred = A @ x
        r2 = 1 - ((obs @ Y - pred) ** 2).sum() / ((obs @ Y - (obs @ Y).mean()) ** 2).sum()
        lit = (obs @ Y) > np.percentile(obs @ Y, 10) + 4      # above the minlight/ambient floor
        r2_lit = 1 - ((obs @ Y - pred)[lit] ** 2).sum() / (((obs @ Y)[lit] - (obs @ Y)[lit].mean()) ** 2).sum()
        corr_lit = float(np.corrcoef((obs @ Y)[lit], pred[lit])[0, 1])
        res[variant] = dict(gain=float(x[1]), ambient=float(x[0]), r2=float(r2), r2_above_floor=float(r2_lit), corr_above_floor=corr_lit,
                            share_ambient=float(x[0] * len(obs) / pred.sum()),
                            share_lights=float((A[:, 1] * x[1]).sum() / pred.sum()),
                            share_surfacelight=float((A[:, 2:] @ x[2:]).sum() / pred.sum()) if A.shape[1] > 2 else 0.0)
    # energy carried by lights by their distance to a visible fixture (gain-free shares)
    air = ~near_hit[static]
    e0 = (C.astype(np.float64) * (col @ Y)[None]).sum(0)
    res["light_energy_from_open_air_lights"] = float(e0[air].sum() / max(e0.sum(), 1e-9))
    res["light_energy_near_misc_model_64"] = float(e0[dmodel[static] <= 64].sum() / max(e0.sum(), 1e-9))
    e = (C.astype(np.float64) * (col @ Y)[None]).sum(0)
    tot = e.sum()
    d_static = dfix[static]
    res["light_energy_by_fixture_distance"] = {str(r): float(e[d_static <= r].sum() / tot) for r in (16, 32, 64, 128)}
    top = np.argsort(-e)
    k50 = int(np.searchsorted(np.cumsum(e[top]) / tot, 0.5) + 1)
    k90 = int(np.searchsorted(np.cumsum(e[top]) / tot, 0.9) + 1)
    res["lights_for_50pct_energy"] = k50
    res["lights_for_90pct_energy"] = k90
    res["contributing_lights"] = int((e > 0).sum())
    print(json.dumps(res), flush=True)
    return res


PAIRS = [("t1_rail_sample.map", "t1_rail"), ("t2_rancor_sample.map", "t2_rancor"), ("t3_rift_sample.map", "t3_rift"),
         ("kor1_sample.map", "kor1"), ("mp/ctf4_sample.map", "mp/ctf4"), ("mp/duel8_sample.map", "mp/duel8"),
         ("mp/ffa5_sample.map", "mp/ffa5"), ("mp/siege_hoth_sample.map", "mp/siege_hoth")]

if __name__ == "__main__":
    want = set(sys.argv[1:])
    out = [run(a, b) for a, b in PAIRS if not want or b in want]
    p = ROOT / "build" / "relight-probe" / "sources.json"
    p.write_text(json.dumps(out, indent=1))
