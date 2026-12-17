"""Measurement 1: does a q3map-style forward model reproduce the styled lightmap slots
of the 52 surviving authored lights (t3_bounty, t3_stamp, t1_fatal)?

Each switched light group bakes into its own lightmap style slot, so those texels are
a clean pair: known light entity -> its own baked contribution. We fit only a global
encoding gain plus a per-style ambient floor and compare falloff laws.
"""
import json
import sys

import numpy as np

from tools.rend2.relight_probe.bspdata import Bsp, trace_segments, ROOT

RNG = np.random.default_rng(1)


def lights_of(b):
    out = []
    ents = b.entities
    by_name = {}
    for e in ents:
        tn = e["keys"].get("targetname")
        if tn:
            by_name.setdefault(tn, []).append(e)
    for e in ents:
        k = e["keys"]
        if not k.get("classname", "").lower().startswith("light"):
            continue
        org = np.array([float(x) for x in k["origin"].split()])
        col = np.array([float(x) for x in k.get("_color", "1 1 1").split()])
        col = col / max(col.max(), 1e-6)
        inten = float(k.get("light", k.get("_light", 300))) * float(k.get("scale", 1))
        spot = None
        if k.get("target") and k["target"] in by_name:
            tgt = by_name[k["target"]][0]["keys"]
            if "origin" in tgt:
                to = np.array([float(x) for x in tgt["origin"].split()])
                axis = to - org
                dist = np.linalg.norm(axis)
                radius = float(k.get("radius", 64))
                spot = (axis / dist, (radius + 16) / dist)
        out.append(dict(origin=org, color=col, intensity=inten, style=int(k.get("style", 0)), spot=spot,
                        spawnflags=int(k.get("spawnflags", 0)), name=k.get("targetname")))
    return out


def basis(T, light, vis, law):
    d_vec = light["origin"][None] - T["pos"]
    d = np.linalg.norm(d_vec, axis=1)
    dirn = d_vec / np.maximum(d, 1e-6)[:, None]
    cos = np.clip(np.einsum("ij,ij->i", dirn, T["nrm"]), 0, 1)
    P = light["intensity"] * 7500.0
    dd = np.maximum(d, 16.0)
    if law == "isq":
        s = P * cos / dd ** 2
    elif law == "isq_noangle":
        s = P * (cos > 0) / dd ** 2
    elif law == "linear":
        s = np.maximum(0, cos * P / 8000.0 - d)
    elif law == "linear_noangle":
        s = np.maximum(0, (cos > 0) * P / 8000.0 - d)
    else:
        raise ValueError(law)
    if light["spot"] is not None:
        axis, rbd = light["spot"]
        along = -np.einsum("ij,j->i", d_vec, axis)
        rad_at = rbd * along
        radial = np.linalg.norm(-d_vec - along[:, None] * axis[None], axis=1)
        f = np.where(radial >= rad_at, 0.0, np.where(radial > rad_at - 32, (rad_at - radial) / 32, 1.0))
        s = s * np.where(along > 0, f, 0.0)
    return s * vis


def fit(obs, amb_color, cols):
    """obs: N,3. Columns: ambient color (N,3 constant) and model RGB (N,3). Least squares, 2 params."""
    A = np.stack([np.broadcast_to(amb_color, obs.shape).ravel(), cols.ravel()], 1)
    x, *_ = np.linalg.lstsq(A, obs.ravel(), rcond=None)
    pred = (A @ x).reshape(obs.shape)
    ss_res = ((obs - pred) ** 2).sum()
    ss_tot = ((obs - obs.mean(0)) ** 2).sum()
    return x, 1 - ss_res / ss_tot, pred


def run(mapname, max_texels=20000):
    b = Bsp(mapname)
    lights = lights_of(b)
    styles = sorted({l["style"] for l in lights})
    T = b.texels(slots=(1, 2, 3))
    tris = b.occluder_triangles()
    amb = np.array([float(x) for x in b.worldspawn.get("_color", "1 1 1").split()])
    amb = amb / amb.max()
    results = []
    for st in styles:
        m = (T["style"] == st) & (T["rgb"].max(1) < 254)
        idx = np.flatnonzero(m)
        if len(idx) > max_texels:
            idx = RNG.choice(idx, max_texels, replace=False)
        S = {k: v[idx] for k, v in T.items()}
        group = [l for l in lights if l["style"] == st]
        orig = S["pos"] + S["nrm"] * 1.0
        vis = []
        for li, l in enumerate(group):
            occ = trace_segments(tris, orig, np.broadcast_to(l["origin"], orig.shape), tag="cal")
            vis.append((~occ).astype(np.float64))
        row = dict(map=mapname, style=st, lights=len(group), name=group[0]["name"], texels=len(idx),
                   spots=sum(l["spot"] is not None for l in group), laws={})
        for law in ("isq", "isq_noangle", "linear", "linear_noangle"):
            for use_vis in (True, False):
                cols = np.zeros_like(S["rgb"], dtype=np.float64)
                for l, v in zip(group, vis):
                    cols += basis(S, l, v if use_vis else np.ones_like(v), law)[:, None] * l["color"][None]
                x, r2, pred = fit(S["rgb"], amb, cols)
                # how much of the above-ambient energy does the light model account for
                above = np.clip(S["rgb"] - x[0] * amb, 0, None).sum()
                row["laws"][law + ("" if use_vis else "_novis")] = dict(gain=float(x[1]), ambient=float(x[0]), r2=float(r2),
                                                                        above_ambient=float(above))
        results.append(row)
        best = max(row["laws"].items(), key=lambda kv: kv[1]["r2"])
        print("%-10s style %d (%s, %d lights, %d spots) n=%d  isq R2=%.3f gain=%.4g | linear R2=%.3f | isq_novis R2=%.3f | best %s %.3f"
              % (mapname, st, row["name"], row["lights"], row["spots"], row["texels"], row["laws"]["isq"]["r2"],
                 row["laws"]["isq"]["gain"], row["laws"]["linear"]["r2"], row["laws"]["isq_novis"]["r2"], best[0], best[1]["r2"]),
              flush=True)
    return results


if __name__ == "__main__":
    maps = sys.argv[1:] or ["t3_bounty", "t3_stamp", "t1_fatal"]
    allres = []
    for m in maps:
        allres += run(m)
    out = ROOT / "build" / "relight-probe" / "calib.json"
    out.write_text(json.dumps(allres, indent=1))
    print("wrote", out)
