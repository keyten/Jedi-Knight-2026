"""Measurement 2: how much of the original style-0 lightmap do visible fixtures explain?

Model per lightmap texel (linear RGB8 bytes, unsaturated):
    obs = c_amb + c_sky * skyVis + c_sun * sunTerm + sum_j a_j * G_j(x)
G_j is a Lambertian area emitter on fixture cluster j (inverse square, both cosines,
ray-traced visibility). Amplitudes are non-negative, fitted per channel on training
blocks and scored on held-out 256-WU blocks. Decoy emitters on ordinary surfaces with
the same count test whether fixtures matter or any extra capacity would do.
"""
import json
import sys
import time

import numpy as np

from tools.rend2.relight_probe.bspdata import Bsp, trace_segments, SURF_SKY, ROOT

Y = np.array([0.3, 0.59, 0.11])
RNG = np.random.default_rng(7)
BLOCK = 64.0


# ------------------------------------------------------------------ fixtures
def classify(b, si):
    name = b.shader_names[si]
    if b.shader_sflags[si] & SURF_SKY:
        return None
    if b.shader_surfacelight(si) > 0:
        return "surfacelight"
    if b.shader_glow(si):
        return "glow"
    base = name.rsplit("/", 1)[-1]
    if any(w in base for w in ("light", "lamp", "lite", "glow", "bulb", "neon")):
        return "named"
    return None


def surface_samples(b, s, max_pts=6):
    surf = b.surfs[s]
    if surf["type"] == 2:
        tri = b.patch_triangles(s)
    else:
        idx = b.surface_triangles(s)
        tri = None if idx is None else b.verts["xyz"][idx].astype(np.float64)
    if tri is None or len(tri) == 0:
        return None
    e1, e2 = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    cr = np.cross(e1, e2)
    area = 0.5 * np.linalg.norm(cr, axis=1)
    if area.sum() < 1e-3:
        return None
    nrm = cr / np.maximum(2 * area, 1e-9)[:, None]
    # Q3 winding is clockwise; orient each face by the stored vertex normals.
    vn = b.verts["n"][surf["fv"]:surf["fv"] + surf["nv"]].astype(np.float64).mean(0)
    if np.linalg.norm(vn) > 1e-3:
        nrm = np.where((nrm @ vn)[:, None] < 0, -nrm, nrm)
    return tri, area, nrm


def clusters(b, kinds, link=24.0):
    """Group fixture surfaces of the same shader whose bounds are within `link` units."""
    by_shader = {}
    for s in range(b.world_first, b.world_first + b.world_surface_count):
        si = int(b.surfs[s]["shader"])
        k = kinds.get(si)
        if k is None:
            continue
        g = surface_samples(b, s)
        if g is None:
            continue
        by_shader.setdefault(si, []).append((s, g))
    out = []
    for si, items in by_shader.items():
        boxes = [(g[0].reshape(-1, 3).min(0), g[0].reshape(-1, 3).max(0)) for _, g in items]
        parent = list(range(len(items)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                lo = np.maximum(boxes[i][0], boxes[j][0]) - link
                hi = np.minimum(boxes[i][1], boxes[j][1])
                if np.all(lo <= hi + 0):
                    parent[find(i)] = find(j)
        groups = {}
        for i in range(len(items)):
            groups.setdefault(find(i), []).append(items[i])
        for members in groups.values():
            tri = np.concatenate([g[0] for _, g in members])
            area = np.concatenate([g[1] for _, g in members])
            nrm = np.concatenate([g[2] for _, g in members])
            out.append(dict(shader=b.shader_names[si], kind=kinds[si], surfaces=[s for s, _ in members],
                            tri=tri, area=area, nrm=nrm))
    return out


def emitter_points(c, n=32):
    """Area-weighted sample points slightly in front of the emitting faces."""
    p = c["area"] / c["area"].sum()
    k = min(n, max(1, len(c["area"])))
    pick = RNG.choice(len(p), size=k, replace=True, p=p)
    u, v = RNG.random(k), RNG.random(k)
    flip = u + v > 1
    u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
    t = c["tri"][pick]
    pts = t[:, 0] + u[:, None] * (t[:, 1] - t[:, 0]) + v[:, None] * (t[:, 2] - t[:, 0])
    nrm = c["nrm"][pick]
    return pts + nrm * 2.0, nrm, np.full(k, c["area"].sum() / k)


# ------------------------------------------------------------------ transport
def emitter_basis(texels, tris, emitters, tag, max_dist=3072.0, two_sided=False):
    """G[N, J] for Lambertian area emitters with visibility."""
    N = len(texels["pos"])
    G = np.zeros((N, len(emitters)))
    pairs_t, pairs_e, pairs_w, seg_o, seg_e = [], [], [], [], []
    origin = texels["pos"] + texels["nrm"] * 1.0
    for j, (pts, nrm, area) in enumerate(emitters):
        for p, n, a in zip(pts, nrm, area):
            dv = p[None] - texels["pos"]
            d = np.linalg.norm(dv, axis=1)
            w = dv / np.maximum(d, 1e-6)[:, None]
            cr = np.einsum("ij,ij->i", w, texels["nrm"])
            ce = -w @ n
            if two_sided:
                ce = np.abs(ce)
            val = a * np.clip(cr, 0, 1) * np.clip(ce, 0, 1) / np.maximum(d, 32.0) ** 2
            ok = np.flatnonzero((val > 1e-7) & (d < max_dist))
            if len(ok) == 0:
                continue
            pairs_t.append(ok)
            pairs_e.append(np.full(len(ok), j))
            pairs_w.append(val[ok])
            seg_o.append(origin[ok])
            seg_e.append(np.broadcast_to(p, (len(ok), 3)))
    if not pairs_t:
        return G, 0
    pt, pe, pw = np.concatenate(pairs_t), np.concatenate(pairs_e), np.concatenate(pairs_w)
    occ = trace_segments(tris, np.concatenate(seg_o), np.concatenate(seg_e), tag=tag)
    np.add.at(G, (pt[~occ], pe[~occ]), pw[~occ])
    return G, len(pt)


def sky_terms(b, texels, tris_nosky, sun, nray=24):
    N = len(texels["pos"])
    origin = texels["pos"] + texels["nrm"] * 1.0
    # cosine-weighted hemisphere around each normal
    n = texels["nrm"]
    a = np.where(np.abs(n[:, 2:3]) < 0.9, np.array([[0, 0, 1.0]]), np.array([[1.0, 0, 0]]))
    t1 = np.cross(n, a)
    t1 /= np.linalg.norm(t1, axis=1, keepdims=True)
    t2 = np.cross(n, t1)
    dirs = []
    for i in range(nray):
        u1, u2 = (i + 0.5) / nray, ((i * 0.618034) % 1.0)
        r, phi = np.sqrt(u1), 2 * np.pi * u2
        dirs.append(t1 * (r * np.cos(phi)) + t2 * (r * np.sin(phi)) + n * np.sqrt(1 - u1))
    D = np.concatenate(dirs)
    O = np.tile(origin, (nray, 1))
    occ = trace_segments(tris_nosky, O, O + D * 16384.0, tag="sky").reshape(nray, N)
    sky = (~occ).mean(0)
    sunv = np.zeros(N)
    if sun is not None:
        cos = np.clip(texels["nrm"] @ sun["direction"], 0, 1)
        ok = cos > 0
        occ = trace_segments(tris_nosky, origin[ok], origin[ok] + sun["direction"][None] * 16384.0, tag="sun")
        sunv[np.flatnonzero(ok)[~occ]] = cos[ok][~occ]
    return sky, sunv


# ------------------------------------------------------------------ fitting
def nnls_cd(A, y, free=(), iters=400, lam=0.0, nfree_reg=0):
    """Non-negative (ridge) least squares by coordinate descent; first `nfree_reg` columns are not penalized."""
    G = A.T @ A
    if lam > 0:
        reg = np.full(A.shape[1], lam)
        reg[:nfree_reg] = 0
        G = G + np.diag(reg)
    c = A.T @ y
    x = np.zeros(A.shape[1])
    diag = np.maximum(np.diag(G), 1e-12)
    free = set(free)
    for _ in range(iters):
        for i in range(len(x)):
            g = c[i] - G[i] @ x + G[i, i] * x[i]
            xi = g / diag[i]
            x[i] = xi if i in free else max(0.0, xi)
    return x


def r2(obs, pred):
    return 1 - ((obs - pred) ** 2).sum() / ((obs - obs.mean(0)) ** 2).sum()


def run(mapname, n_texels=9000, max_emitters=400):
    t0 = time.time()
    b = Bsp(mapname)
    kinds = {}
    for si in range(len(b.shader_names)):
        k = classify(b, si)
        if k:
            kinds[si] = k
    T = b.texels(slots=(0,))
    m = (T["style"] == 0) & (T["rgb"].max(1) < 250)
    idx = np.flatnonzero(m)
    if len(idx) > n_texels:
        idx = RNG.choice(idx, n_texels, replace=False)
    S = {k: v[idx] for k, v in T.items()}
    # exclude texels lying on fixture surfaces themselves (their own lightmap is not "received" light)
    fixture_surfs = set()
    cl = clusters(b, kinds)
    for c in cl:
        fixture_surfs.update(c["surfaces"])
    keep = ~np.isin(S["surf"], list(fixture_surfs))
    S = {k: v[keep] for k, v in S.items()}
    obs = S["rgb"].astype(np.float64)
    blocks = np.floor((S["pos"] + 17.0) / BLOCK).astype(np.int64)
    h = (blocks[:, 0] * 73856093 ^ blocks[:, 1] * 19349663 ^ blocks[:, 2] * 83492791) % 3
    train, test = h != 0, h == 0

    all_tris = b.occluder_triangles()
    sky_mask = np.zeros(len(all_tris), bool)
    # rebuild occluders without sky for escape tests
    sky_tris = []
    for s in range(b.world_first, b.world_first + b.world_surface_count):
        if b.shader_sflags[b.surfs[s]["shader"]] & SURF_SKY:
            idx_t = b.surface_triangles(s)
            if idx_t is not None:
                sky_tris.append(b.verts["xyz"][idx_t])
    if sky_tris:
        sk = np.concatenate(sky_tris).astype(np.float32)
        sk_set = {x.tobytes() for x in sk}
        sky_mask = np.array([x.tobytes() in sk_set for x in all_tris])
    tris_nosky = all_tris[~sky_mask]
    sun = b.shader_sun()
    sky, sunv = sky_terms(b, S, tris_nosky, sun)
    has_sky = bool(sky_tris)

    cl.sort(key=lambda c: -c["area"].sum())
    cl = cl[:max_emitters]
    emit = [emitter_points(c) for c in cl]
    G, npairs = emitter_basis(S, all_tris, emit, tag="fx")

    # decoys: same count, area-matched, on random non-fixture lightmapped world surfaces
    cand = [s for s in range(b.world_first, b.world_first + b.world_surface_count)
            if s not in fixture_surfs and b.surfs[s]["type"] in (1, 3) and not (b.shader_sflags[b.surfs[s]["shader"]] & SURF_SKY)
            and (b.shader_cflags[b.surfs[s]["shader"]] & 1)]
    decoys = []
    for c in cl:
        for _ in range(20):
            s = cand[RNG.integers(len(cand))]
            g = surface_samples(b, s)
            if g is not None:
                decoys.append(emitter_points(dict(tri=g[0], area=g[1] / g[1].sum() * c["area"].sum(), nrm=g[2])))
                break
    Gd, _ = emitter_basis(S, all_tris, decoys, tag="dec")

    nuis = [np.ones(len(obs))]
    names = ["ambient"]
    if has_sky:
        nuis.append(sky)
        names.append("sky")
    if sun is not None:
        nuis.append(sunv)
        names.append("sun")
    Nu = np.stack(nuis, 1)

    kinds_arr = np.array([c["kind"] for c in cl])
    variants = {
        "nuisance": Nu,
        "surfacelight": np.concatenate([Nu, G[:, kinds_arr == "surfacelight"]], 1),
        "fixtures": np.concatenate([Nu, G], 1),
        "decoys": np.concatenate([Nu, Gd], 1),
        "fixtures+decoys": np.concatenate([Nu, G, Gd], 1),
    }
    res = dict(map=mapname, texels=int(len(obs)), train=int(train.sum()), test=int(test.sum()),
               fixture_clusters=len(cl), clusters_by_kind={k: int((kinds_arr == k).sum()) for k in set(kinds_arr)},
               sun=None if sun is None else sun["shader"], has_sky=has_sky, pairs=npairs,
               mean_obs=obs.mean(0).round(2).tolist(), variants={})
    for vname, A in variants.items():
        scale = np.maximum(np.linalg.norm(A[train], axis=0), 1e-12)
        As = A / scale
        nn = Nu.shape[1]
        # ridge strength chosen on an inner split of the training blocks only
        inner = (blocks[train, 0] * 31 + blocks[train, 1] * 17 + blocks[train, 2]) % 2 == 0
        Atr, ytr = As[train], obs[train]
        best = None
        for lam in (0.0, 1e-3, 1e-2, 3e-2, 1e-1, 3e-1, 1.0):
            Xi = np.stack([nnls_cd(Atr[inner], ytr[inner, ch], lam=lam, nfree_reg=nn) for ch in range(3)], 1)
            e = ((Atr[~inner] @ Xi - ytr[~inner]) ** 2).sum()
            if best is None or e < best[0]:
                best = (e, lam)
        X = np.stack([nnls_cd(Atr, ytr[:, ch], lam=best[1], nfree_reg=nn) for ch in range(3)], 1)
        X /= scale[:, None]
        pred = A @ X
        contrib = {"lambda": best[1]}
        for i, nm in enumerate(names):
            contrib[nm] = float((A[:, i:i + 1] * X[i:i + 1]).sum() / pred.sum())
        if A.shape[1] > nn:
            contrib["emitters"] = float((A[:, nn:] @ X[nn:]).sum() / pred.sum())
        if vname == "fixtures+decoys":
            contrib["fixture_part"] = float((A[:, nn:nn + G.shape[1]] @ X[nn:nn + G.shape[1]]).sum() / pred.sum())
            contrib["decoy_part"] = float((A[:, nn + G.shape[1]:] @ X[nn + G.shape[1]:]).sum() / pred.sum())
        lum_o, lum_p = obs @ Y, pred @ Y
        res["variants"][vname] = dict(
            r2_train=float(r2(lum_o[train], lum_p[train])), r2_test=float(r2(lum_o[test], lum_p[test])),
            rgb_r2_test=float(r2(obs[test], pred[test])),
            energy_share=contrib, active=int((np.abs(X[nn:]).sum(1) > 0).sum()) if A.shape[1] > nn else 0)
        if vname == "fixtures":
            used = np.abs(X[nn:]).sum(1) > 0
            strength = (G * (X[nn:] @ Y)[None]).sum(0)
            order = np.argsort(-strength)[:12]
            res["top_fixtures"] = [dict(shader=cl[j]["shader"], kind=cl[j]["kind"], share=float(strength[j] / pred.sum() / 1.0),
                                        rgb=(X[nn + j] / max(X[nn + j].max(), 1e-12)).round(2).tolist(),
                                        center=cl[j]["tri"].reshape(-1, 3).mean(0).round().tolist()) for j in order if strength[j] > 0]
            res["fixtures_used"] = int(used.sum())
            np.save(ROOT / "build" / "relight-probe" / ("resid_%s.npy" % mapname.replace("/", "_")),
                    np.concatenate([S["pos"], obs, pred], 1).astype(np.float32))
    res["seconds"] = round(time.time() - t0, 1)
    v = res["variants"]
    print("%-14s n=%d clusters=%d %s sun=%s sky=%s | R2 test: nuis %.3f  surfL %.3f  fixtures %.3f  decoys %.3f  both %.3f | fixture energy %.2f (vs decoy %.2f when both) | %.0fs"
          % (mapname, res["texels"], len(cl), res["clusters_by_kind"], res["sun"], has_sky,
             v["nuisance"]["r2_test"], v["surfacelight"]["r2_test"], v["fixtures"]["r2_test"], v["decoys"]["r2_test"],
             v["fixtures+decoys"]["r2_test"], v["fixtures"]["energy_share"].get("emitters", 0),
             v["fixtures+decoys"]["energy_share"].get("decoy_part", 0), res["seconds"]), flush=True)
    return res


if __name__ == "__main__":
    maps = sys.argv[1:]
    out = []
    for m in maps:
        out.append(run(m))
    path = ROOT / "build" / "relight-probe" / "fixtures.json"
    old = json.loads(path.read_text()) if path.exists() else []
    old = [r for r in old if r["map"] not in maps] + out
    path.write_text(json.dumps(old, indent=1))
