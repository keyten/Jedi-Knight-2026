"""Mirror symmetry of the map as a tie between lamps (solve(ext_rows=["mirror"])).

Raven built some maps mirrored: all lights of t1_rail mirror across y = 0, about half of duel8, kor1, ffa5
(review 7.12). Where the geometry and the stock lightmap are mirrored too, a point lamp at p and its mirror m(p)
are one parameter: every point/flare response gets the response of the mirrored lamp added (post hook on
forward.responses), and the written .map carries both lamps (solve.to_map is wrapped while this module is
active). Twice the luxels per parameter, half the parameters.

Blind: the plane is the axis-aligned plane (x = c or y = c) with the most world vertices that have a mirror
vertex; a lamp is tied when it is more than `min_off` from the plane, its mirror lies in the candidate box (box
+ margin), the world vertices within `geo_r` of it are mirrored (share >= min_geo) and the box's luxels that
have a mirrored luxel agree (share >= min_lm). Spots are not tied (their target is a named entity).

No observation rows of its own: one row of weight 0 carries the hooks (solve registers hooks with rows only).
"""
from collections import Counter, defaultdict

import numpy as np

Y = np.array([0.3, 0.59, 0.11])
_PLANES = {}
STATE = {}          # active tie: axis, c, lo, hi (candidate box), cells (geometry share per 128-unit cell)


def world_vertices(b):
    s = b.surfs
    ids = [np.arange(r["fv"], r["fv"] + r["nv"]) for r in s[b.world_first:b.world_first + b.world_surface_count]
           if r["nv"] > 0 and r["type"] != 4]
    return np.unique(np.round(b.verts["xyz"][np.concatenate(ids)].astype(np.float64)), axis=0)


def find_plane(stock, b):
    """(axis, c, share of world vertices with a mirror vertex), cached per map."""
    if stock in _PLANES:
        return _PLANES[stock]
    P = world_vertices(b)
    S = set(map(tuple, P))
    best = (0, 0.0, 0.0)
    for ax in (0, 1):
        oth = [k for k in (0, 1, 2) if k != ax]
        g = defaultdict(list)
        for p in P:
            g[(p[oth[0]], p[oth[1]])].append(p[ax])
        cnt = Counter()
        for vals in g.values():
            if 2 <= len(vals) <= 40:
                v = np.array(vals)
                i, j = np.triu_indices(len(v), 1)
                cnt.update(((v[i] + v[j]) / 2).tolist())
        if not cnt:
            continue
        c = cnt.most_common(1)[0][0]
        R = P.copy()
        R[:, ax] = 2 * c - P[:, ax]
        share = float(np.mean([tuple(x) in S for x in R]))
        if share > best[2]:
            best = (ax, float(c), share)
    _PLANES[stock] = (best, P, S)
    return _PLANES[stock]


def mirror(p, ax, c):
    q = np.array(p, np.float64, copy=True)
    q[..., ax] = 2 * c - q[..., ax]
    return q


def geo_cells(P, S, ax, c, cell=128.0):
    """Per 128-unit cell: (vertices, vertices with a mirror vertex)."""
    R = mirror(P, ax, c)
    has = np.array([tuple(x) in S for x in R])
    key = np.floor(P / cell).astype(np.int64)
    out = defaultdict(lambda: [0, 0])
    for k, h in zip(map(tuple, key), has):
        out[k][0] += 1
        out[k][1] += int(h)
    return out


def geo_share(p, cells, r_cells=1, cell=128.0):
    k = np.floor(np.asarray(p) / cell).astype(np.int64)
    n = m = 0
    for dx in range(-r_cells, r_cells + 1):
        for dy in range(-r_cells, r_cells + 1):
            for dz in range(-r_cells, r_cells + 1):
                v = cells.get((k[0] + dx, k[1] + dy, k[2] + dz))
                if v:
                    n += v[0]
                    m += v[1]
    return m / n if n else 0.0


def lightmap_agreement(pos, nrm, rgb, ax, c, tol=0.2, skip=None):
    """Box luxels with a mirrored luxel (within 4 units, mirrored normal): (pairs, share that agree). skip: luxels
    left out (sunlit: a sun is rarely mirrored, t1_rail's are at azimuth 44 and 209)."""
    key = {}
    for i, k in enumerate(map(tuple, np.round(pos / 4.0).astype(np.int64))):
        key.setdefault(k, []).append(i)
    mp, mn = mirror(pos, ax, c), mirror(nrm, ax, 0.0)
    lum = rgb.astype(np.float64) @ Y
    pairs = agree = 0
    for i in range(len(pos)):
        if rgb[i].max() >= 250 or (skip is not None and skip[i]):
            continue
        k = np.round(mp[i] / 4.0).astype(np.int64)
        best = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for j in key.get((k[0] + dx, k[1] + dy, k[2] + dz), ()):
                        if j == i or rgb[j].max() >= 250 or nrm[j] @ mn[i] < 0.9 or (skip is not None and skip[j]):
                            continue
                        d = np.linalg.norm(pos[j] - mp[i])
                        if d <= 4.0 and (best is None or d < best[0]):
                            best = (d, j)
        if best is None:
            continue
        pairs += 1
        a, b_ = lum[i], lum[best[1]]
        agree += abs(a - b_) <= tol * (a + b_) / 2 + 4.0
    return pairs, (agree / pairs if pairs else 0.0)


def tied(origin):
    """Mirror of a lamp at origin when it is tied, else None."""
    st = STATE
    if not st:
        return None
    o = np.asarray(origin, np.float64)
    if abs(o[st["ax"]] - st["c"]) <= st["min_off"]:
        return None
    m = mirror(o, st["ax"], st["c"])
    if not (((o >= st["lo"]) & (o <= st["hi"])).all() and ((m >= st["lo"]) & (m <= st["hi"])).all()):
        return None
    if geo_share(o, st["cells"]) < st["min_geo"] or geo_share(m, st["cells"]) < st["min_geo"]:
        return None
    return m


def _post(scene, lights, out):
    from tools.rend2.relight_probe import forward
    extra, where = [], []
    for k, L in enumerate(lights):
        if L.get("kind") != "point" or out[k] is None:
            continue
        m = tied(L["origin"])
        if m is None:
            continue
        L2 = dict(L)
        L2["origin"] = m
        extra.append(L2)
        where.append(k)
    if not extra:
        return out
    saved = scene.post
    scene.post = []                    # the mirrored lamps themselves are not mirrored again
    try:
        R2 = forward.responses(scene, extra, "xmirror", envelope=False, cut=0.0035)      # as solve's candidates (CUT)
    finally:
        scene.post = saved
    n = len(scene.pos)
    for k, (i2, g2) in zip(where, R2):
        i1, g1 = out[k]
        d = np.zeros(n, np.float64)
        np.add.at(d, i1, g1)
        np.add.at(d, i2, g2)
        nz = np.flatnonzero(d)
        out[k] = (nz.astype(np.int32), d[nz].astype(np.float32))
    return out


def _wrap_to_map():
    from tools.rend2.relight_probe import solve as S
    if getattr(S.to_map, "_mirror", False):
        return
    orig = S.to_map

    def to_map(lights, suns, sun_light=None, centre=None):
        more = []
        for l in lights:
            if l.get("kind") in ("point", "flare"):
                m = tied(l["origin"])
                if m is not None:
                    l2 = dict(l)
                    l2["origin"] = m
                    more.append(l2)
        if more and not STATE.get("logged"):
            print("  mirror: %d of %d written lamps tied, their mirrors added" % (len(more), len(lights)), flush=True)
            STATE["logged"] = True
        return orig(list(lights) + more, suns, sun_light, centre)
    to_map._mirror = True
    S.to_map = to_map


def rows(ctx, min_plane=0.3, min_off=8.0, min_geo=0.8, min_lm=0.7, min_pairs=50):
    scene, roi, log = ctx["scene"], ctx["roi"], ctx["log"]
    STATE.clear()
    (ax, c, share), P, S = find_plane(ctx["stock"], scene.b)
    if share < min_plane:
        log("  mirror: best plane %s = %g, %.2f of world vertices mirrored, below %.2f" % ("xy"[ax], c, share, min_plane))
        return None
    lo = np.asarray(roi["lo"], float) - roi["margin"] if roi else P.min(0)
    hi = np.asarray(roi["hi"], float) + roi["margin"] if roi else P.max(0)
    n_real = ctx["n_real"]
    T = scene.T
    pos, nrm = T["pos"][:n_real].astype(np.float64), T["nrm"][:n_real].astype(np.float64)
    sun = np.zeros(n_real, bool)
    if scene.has_sky:
        from tools.rend2.relight_probe import gridsun
        from tools.rend2.relight_probe.bspdata import trace_segments
        o = pos + nrm
        for s_ in gridsun.find(ctx["stock"], scene.files)["suns"]:
            d_ = np.asarray(s_["direction"], float)
            m_ = (nrm @ d_) > 0
            if m_.any():
                E_ = o[m_] + d_[None] * 65536.0
                sun[np.flatnonzero(m_)] |= trace_segments(scene.tris, o[m_], E_, tag=ctx["tag"] + "_sv") &                     ~trace_segments(scene.nosky, o[m_], E_, tag=ctx["tag"] + "_sn")
    pairs, agree = lightmap_agreement(pos, nrm, T["rgb"][:n_real], ax, c, skip=sun)
    log("  mirror: plane %s = %g (%.2f of world vertices), box luxel pairs %d (sunlit %d left out), agree %.2f" % ("xy"[ax], c, share, pairs, int(sun.sum()), agree))
    if pairs < min_pairs or agree < min_lm:
        return None
    STATE.update(ax=ax, c=c, lo=lo, hi=hi, cells=geo_cells(P, S, ax, c), min_off=float(min_off), min_geo=float(min_geo))
    _wrap_to_map()
    p0 = ((np.asarray(roi["lo"], float) + np.asarray(roi["hi"], float)) / 2) if roi else P.mean(0)
    one = np.zeros((1, 3))
    return dict(pos=p0[None], nrm=np.array([[0.0, 0.0, 1.0]]), rgb=np.zeros((1, 3), np.uint8), bg0=one, bg1=one,
                weight=np.zeros(1), post=_post)
