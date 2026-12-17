"""Suns from the stock lightgrid.

q3map2 stores per grid point the ambient and directed colour and ONE direction: the contribution-weighted sum of
the directions of every light that reaches the point (light_ydnar.c TraceGrid). Outdoors a sun reaches thousands
of points with the same direction, so the directed field has sharp peaks: a point that sees one sun only carries
that sun's exact direction; a point that sees two suns carries a blend on the great-circle arc between them
(ffa5: suns 60.8/63.4 and 18.4/270 -> blend peak 71/307 with 64% of the points). Lamps scatter directions and
make no peaks (kor1, ctf4, hoth3: no bin above 0.3%).

find(stock) -> peaks (direction, share of directed weight, points) and the decomposition: the smallest set of
peaks such that every other strong peak is a positive mix of two or three of them.
usage: PYTHONPATH=. python -m tools.rend2.relight_probe.gridsun <map> ...    (truth printed for source maps)
"""
import itertools
import sys

import numpy as np
from tools.rend2.relight_probe.fixtures import nnls_cd

from tools.rend2.relight_probe.bspdata import Bsp, archive_view, read_member
from tools.rend2.relight_probe.controls import grid_points


def eldeg(d):
    d = np.asarray(d, float)
    return float(np.degrees(np.arcsin(np.clip(d[2], -1, 1)))), float(np.degrees(np.arctan2(d[1], d[0])) % 360)


def peaks(d, w, radius=3.0, min_share=0.01, max_peaks=10):
    """Greedy clustering on the sphere: densest 1-degree bin, mean direction of the points within radius,
    remove them, repeat."""
    live = w > 0
    total = w.sum()
    out = []
    cr = np.cos(np.radians(radius))
    el = np.degrees(np.arcsin(np.clip(d[:, 2], -1, 1)))
    az = np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 360
    while live.any() and len(out) < max_peaks:
        H, ee, aa = np.histogram2d(el[live], az[live], bins=[90, 360], range=[[0, 90], [0, 360]], weights=w[live])
        i, j = np.unravel_index(np.argmax(H), H.shape)
        e_, a_ = np.radians(ee[i] + 0.5), np.radians(aa[j] + 0.5)
        c = np.array([np.cos(a_) * np.cos(e_), np.sin(a_) * np.cos(e_), np.sin(e_)])
        for _ in range(3):                                   # mean shift
            m = live & (d @ c > cr)
            if not m.any():
                break
            c = (d[m] * w[m, None]).sum(0)
            c /= np.linalg.norm(c)
        m = live & (d @ c > cr)
        share = float(w[m].sum() / total)
        if share < min_share:
            break
        out.append(dict(direction=c, share=share, points=int(m.sum())))
        live &= ~m
    return out


def mix_angle(p, basis):
    """Angle (deg) between p and the best positive mix of the basis directions, and the mix weights."""
    A = np.stack(basis, 1)
    x = nnls_cd(A, p)
    q = A @ x
    n = np.linalg.norm(q)
    if n < 1e-9:
        return 180.0, x
    return float(np.degrees(np.arccos(np.clip(q @ p / n, -1, 1)))), x


Y = np.array([0.3, 0.59, 0.11])


def colour_close(a, b, rel=0.05, abs_=6.0):
    return all(abs(x - y) <= max(abs_, rel * max(x, y)) for x, y in zip(a, b))


def is_blend(p, a, b, ang_tol=3.0, scales=np.arange(1.0, 3.001, 0.02)):
    """Is peak p exactly what a grid point lit by suns a and b stores? q3map2 TraceGrid: the direction t is the
    luminance-weighted sum of the light directions, the directed colour is sum (d_i . t) c_i (ffa5:
    (177,132,69) + (128,105,77) -> (203,157,94), stored (203,157,95)); a colour over 255 is scaled down to max
    255, hue kept. A clipped sun's own colour is a lower bound: try scales on it. Two suns of one hue (all
    clipped to the same colour, academy3) make every point between them a "blend": no test, False."""
    ca, cb = np.asarray(a["rgb"], float), np.asarray(b["rgb"], float)
    if colour_close(ca * 255 / ca.max(), cb * 255 / cb.max(), 0.04, 4.0):
        return False
    sa = scales if max(ca) >= 254 else np.array([1.0])
    sb = scales if max(cb) >= 254 else np.array([1.0])
    obs = np.asarray(p["rgb"], float)
    da, db = a["direction"], b["direction"]
    for x in sa:
        for z in sb:
            A, B = ca * x, cb * z
            t = (A @ Y) * da + (B @ Y) * db
            t /= np.linalg.norm(t)
            if np.degrees(np.arccos(np.clip(t @ p["direction"], -1, 1))) >= ang_tol:
                continue
            mag = max(float(da @ t), 0.0) * A + max(float(db @ t), 0.0) * B
            if mag.max() > 255:
                mag = mag * 255.0 / mag.max()
            if colour_close(mag, obs, 0.04, 4.0):
                return True
    return False


def decompose(pk, tol=12.0, min_sep=15.0, max_suns=3, cost=0.04, extreme=False):
    """Smallest set of peaks explaining the most peak weight: a peak is explained if it is a member, or within
    tol of a member or of a positive mix of 2-3 members using every one of them (a blend lies inside the
    arc/triangle, not at a corner). tol is wide because lamps pull the points around a sun into satellite peaks
    (duel8: one sun, 9 peaks within 4-12 deg); members are at least min_sep apart, so satellites cannot pose as
    a set of suns whose blend is the real one. cost: share a sun must add to be worth having.
    extreme: among sets that explain the same weight, take the one whose members are furthest apart (sum of the
    pairwise angles). Blends lie between the suns, so the suns are the corners: t1_rail's side suns 47.7/43.8 and
    54.7/208.9 explain every peak as well as the two zenith blends 64.6/43.8 and 63.2/208.9 that the share order
    picked (10-18 deg off the true suns)."""
    best = (0.0, [])
    best_spread = -1.0
    n = len(pk)
    cs = np.cos(np.radians(min_sep))
    # A peak that is exactly the sum of two others is a blend, never a sun; so are its satellites of the same
    # colour (duel5: the blend 77.5/131 and a satellite 71.7/121 of its colour won over the two real suns
    # 57.5/209 + 49/62 under the direction-only rule).
    blend = set()
    if all("rgb" in p for p in pk):
        for i in range(n):
            for a, b in itertools.combinations([k for k in range(n) if k != i], 2):
                if pk[a]["direction"] @ pk[b]["direction"] < cs and is_blend(pk[i], pk[a], pk[b]):
                    blend.add(i)
                    break
        for i in list(blend):
            for j in range(n):
                if j not in blend and pk[j]["direction"] @ pk[i]["direction"] > np.cos(np.radians(tol)) and                         colour_close(pk[j]["rgb"], pk[i]["rgb"]):
                    blend.add(j)
    for p_ in pk:
        p_["blend"] = False
    for i in blend:
        pk[i]["blend"] = True
    for k in range(1, min(max_suns, n) + 1):
        for S in itertools.combinations(range(n), k):
            if blend & set(S):
                continue
            if any(pk[a]["direction"] @ pk[b]["direction"] > cs for a, b in itertools.combinations(S, 2)):
                continue
            got = 0.0
            for i, p in enumerate(pk):
                if i in S or any(p["direction"] @ pk[s]["direction"] > np.cos(np.radians(tol)) for s in S):
                    got += p["share"]
                    continue
                ok = False
                for r in range(2, k + 1):
                    for T in itertools.combinations(S, r):
                        ang, x = mix_angle(p["direction"], [pk[t]["direction"] for t in T])
                        if ang < tol and (x > 0.05 * x.max()).all():
                            ok = True
                            break
                    if ok:
                        break
                if ok:
                    got += p["share"]
            score = got - cost * k
            spread = sum(np.arccos(np.clip(pk[a]["direction"] @ pk[b]["direction"], -1, 1)) for a, b in itertools.combinations(S, 2))
            if score > best[0] + 1e-9 or (extreme and abs(score - best[0]) <= 1e-9 and len(S) == len(best[1]) and spread > best_spread):
                best = (score, list(S))
                best_spread = spread
    return best[1]


def find(stock, files=None, min_dir=20.0, min_el=5.0, extreme=True, min_share=0.002):
    # extreme / min_share defaults since 2026-11-26 (review 7.15): t1_rail's side suns 1.3 / 2.0 deg off instead
    # of 17.9 / 10.0, t2_dpred crop +0.010; extreme=False, min_share=0.01 is the old detector
    files = files or archive_view()
    b = Bsp(stock, files=files)
    amb, dr, d = grid_points(read_member(files, "maps/%s.bsp" % stock))
    w = dr * (dr > min_dir) * (d[:, 2] > np.sin(np.radians(min_el)))
    pk = peaks(d, w, min_share=min_share)
    # colour of every peak: the most common exact (direction, directed rgb) bytes near it. A point lit by one
    # sun alone stores light * _color (duel8 240 -> (240,127,44)); 255 in a channel = clipped, a lower bound only.
    from tools.rend2.relight_probe.controls import GRID
    from tools.rend2.stock_lights.extract import bsp_lumps
    L = bsp_lumps(read_member(files, "maps/%s.bsp" % stock))
    rec = np.frombuffer(bytes(L[15]), dtype=GRID)[np.frombuffer(bytes(L[17]), dtype="<u2")]
    rgb = rec["dir"][:, 0].astype(int)
    for p_ in pk:
        m = (w > 0) & (d @ p_["direction"] > np.cos(np.radians(3)))
        u, cnt = np.unique(rgb[m], axis=0, return_counts=True)
        c = u[np.argmax(cnt)].astype(float)
        p_.update(rgb=c.tolist(), light=float(c.max()), clipped=bool(c.max() >= 254), same=int(cnt.max()))
    suns = decompose(pk, extreme=extreme) if pk else []
    return dict(noshadersun=b.worldspawn.get("_noshadersun") == "1", shader_sun=b.shader_sun(), peaks=pk,
                suns=[pk[i] for i in suns], lit_points=int((w > 0).sum()), points=len(w))


def grid_geometry(stock, files=None):
    """Origin, size and point counts of the lightgrid (q3map2 SetupGrid / R_LoadLightGrid; checked against the
    array lump length on academy3, duel8, t1_fatal, t1_rail). Point index = x + y*nx + z*nx*ny."""
    import struct
    from tools.rend2.stock_lights.extract import bsp_lumps
    files = files or archive_view()
    L = bsp_lumps(read_member(files, "maps/%s.bsp" % stock))
    mins = np.array(struct.unpack_from("<3f", bytes(L[7]), 0))
    maxs = np.array(struct.unpack_from("<3f", bytes(L[7]), 12))
    gs = np.array([float(v) for v in Bsp(stock, files=files).worldspawn.get("gridsize", "64 64 128").split()])
    o = gs * np.ceil(mins / gs)
    nb = ((gs * np.floor(maxs / gs) - o) / gs + 1).astype(int)
    assert nb.prod() == len(bytes(L[17])) // 2, "lightgrid layout"
    return o, gs, nb


def reach(stock, suns, pos, files=None, share=0.5):
    """Where each sun reaches by the stock lightgrid: (len(pos), K) bool. A grid point carries sun k if a
    non-negative mix of the suns' (rgb x direction) vectors fitted to its own gives k at least `share`; a luxel
    may take sun k if any of the 8 grid points around it carries k. Indoors no point carries a sun."""
    from tools.rend2.relight_probe.controls import GRID
    from tools.rend2.stock_lights.extract import bsp_lumps
    files = files or archive_view()
    L = bsp_lumps(read_member(files, "maps/%s.bsp" % stock))
    rec = np.frombuffer(bytes(L[15]), dtype=GRID)[np.frombuffer(bytes(L[17]), dtype="<u2")]
    _, _, d = grid_points(read_member(files, "maps/%s.bsp" % stock))
    s0 = rec["styles"][:, 0] == 0
    V = (rec["dir"][:, 0].astype(float)[:, :, None] * d[:, None, :]).reshape(len(d), 9) * s0[:, None]
    S = np.stack([(np.asarray(s_["rgb"], float)[:, None] * s_["direction"][None, :]).ravel() for s_ in suns], 1)   # 9 x K
    # non-negative least squares per point; K <= 3, so projected Gauss-Seidel on the K x K normal matrix
    Gm, B = S.T @ S, V @ S
    x = np.zeros((len(V), len(suns)))
    for _ in range(60):
        for k in range(len(suns)):
            x[:, k] = np.maximum(0.0, (B[:, k] - x @ Gm[:, k] + x[:, k] * Gm[k, k]) / Gm[k, k])
    carry = x >= share
    o, gs, nb = grid_geometry(stock, files)
    f = (np.asarray(pos, float) - o) / gs
    i0 = np.floor(f).astype(int)
    out = np.zeros((len(pos), len(suns)), bool)
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                c = np.clip(i0 + [dx, dy, dz], 0, nb - 1)
                out |= carry[c[:, 0] + c[:, 1] * nb[0] + c[:, 2] * nb[0] * nb[1]]
    return out


def point_cluster(data, pts):
    """BSP cluster of each point (-1: solid or outside the map), as q3map2 ClusterForPoint."""
    from tools.rend2.stock_lights.extract import bsp_lumps
    L = bsp_lumps(data)
    planes = np.frombuffer(bytes(L[2]), dtype=np.dtype([("n", "<f4", 3), ("d", "<f4")]))
    nodes = np.frombuffer(bytes(L[3]), dtype=np.dtype([("plane", "<i4"), ("child", "<i4", 2), ("mm", "<i4", 6)]))
    leafs = np.frombuffer(bytes(L[4]), dtype=np.dtype([("cluster", "<i4"), ("area", "<i4"), ("rest", "<i4", 10)]))
    pts = np.asarray(pts, np.float64)
    node = np.zeros(len(pts), np.int64)
    act = np.arange(len(pts))
    while len(act):
        nd = nodes[node[act]]
        pl = planes[nd["plane"]]
        side = (np.einsum("ij,ij->i", pts[act], pl["n"].astype(np.float64)) - pl["d"]) < 0
        node[act] = nd["child"][np.arange(len(act)), side.astype(int)]
        act = act[node[act] >= 0]
    return leafs["cluster"][-(node + 1)]


class GridFit:
    """Suns fitted to the lightgrid by visibility (2026-11-16; duel6: every grid colour is clipped, the peak
    decomposition put suns where the stock lightmap is in shadow).

    For a set of directions d_k with luminance weights w_k, a grid point that sees the sky along d_k (traced
    like forward.sun_responses) stores the direction t = normalize(sum over visible k of w_k d_k) when the
    suns dominate it (q3map2 TraceGrid weights by luminance). Score: strong points (directed >= 20) whose
    stored direction is within `tol` of t, minus `shade` x points the set lights although the stock stores
    almost no directed light there (directed < 8: shadow the suns must not reach)."""

    def __init__(self, stock, files=None, n=15000, seed=0, tol=3.0, shade=1.0):
        from tools.rend2.relight_probe import forward
        files = files or archive_view()
        amb, dr, d = grid_points(read_member(files, "maps/%s.bsp" % stock))
        o, gs, nb = grid_geometry(stock, files)
        i = np.arange(len(dr))
        pos = o + gs * np.stack([i % nb[0], (i // nb[0]) % nb[1], i // (nb[0] * nb[1])], 1)
        live = (amb + dr) > 0
        # _mingridlight lifts every point, those in solid too (duel6 100): drop points inside opaque brushes,
        # they "see" the sky through the floor and pass for shadowed points the suns light
        from tools.rend2.relight_probe.bspdata import in_opaque_brush
        data = read_member(files, "maps/%s.bsp" % stock)
        cand = np.flatnonzero(live)
        live[cand[in_opaque_brush(data, Bsp(stock, files=files).shader_cflags, pos[cand])]] = False
        cand = np.flatnonzero(live)              # and points in the void outside the map (cluster -1)
        live[cand[point_cluster(data, pos[cand]) < 0]] = False
        # Points q3map2 did not trace hold only the floor: no directed light and the map's lowest ambient
        # (t1_rail a layer at z 4992 with 9.8, duel6 the bottom layer with _mingridlight 100). They are not
        # shadow, so they cannot tell a sun off.
        blank = live & (dr == 0) & (amb <= amb[live].min() + 0.5) if live.any() else live
        strong = np.flatnonzero(live & (dr >= 20) & (d[:, 2] > 0.02))
        weak = np.flatnonzero(live & (dr < 8) & ~blank)
        rng = np.random.default_rng(seed)
        strong = rng.choice(strong, min(n, len(strong)), replace=False) if len(strong) else strong
        weak = rng.choice(weak, min(n, len(weak)), replace=False) if len(weak) else weak
        self.P = pos[np.concatenate([strong, weak])].astype(np.float64)
        self.d = d[np.concatenate([strong, weak])]
        self.ns = len(strong)
        self.nw = len(weak)
        self.cos_tol = np.cos(np.radians(tol))
        self.shade = shade
        self.sc = forward.Scene(stock, n_lux=200, files=files, patch_shadows=True)
        self.cache = {}
        self.stock = stock

    def vis(self, dv):
        key = tuple(np.round(dv, 5))
        if key not in self.cache:
            from tools.rend2.relight_probe.bspdata import trace_segments
            if not self.sc.has_sky:
                self.cache[key] = np.zeros(len(self.P), bool)
            else:
                E = self.P + np.asarray(dv)[None] * 65536.0
                reach = trace_segments(self.sc.tris, self.P, E, tag="gfit_a")
                blocked = trace_segments(self.sc.nosky, self.P, E, tag="gfit_n")
                self.cache[key] = reach & ~blocked
        return self.cache[key]

    def score(self, D, w):
        if not len(D):
            return 0.0, 0, 0
        t = np.zeros((len(self.P), 3))
        anyv = np.zeros(len(self.P), bool)
        for dv, wk in zip(D, w):
            v = self.vis(dv)
            t[v] += wk * np.asarray(dv)
            anyv |= v
        n = np.linalg.norm(t, axis=1)
        ok = anyv & (n > 0)
        cosang = np.zeros(len(self.P))
        cosang[ok] = (t[ok] * self.d[ok]).sum(1) / n[ok]
        match = int((cosang[:self.ns] > self.cos_tol).sum())
        lit_shadow = int(anyv[self.ns:].sum())
        return (match - self.shade * lit_shadow) / max(self.ns, 1), match, lit_shadow

    def fit(self, max_suns=4, gain=0.01, log=print):
        """Greedy over a hemisphere grid (6 deg), each new sun with weight 0.5/1/2 of the first; after each
        addition every direction and weight is refined by pattern search (4, 2, 1, 0.5 deg; weights x1.25)."""
        hemi = [np.array([0.0, 0.0, 1.0])]
        for el in np.arange(8, 88, 6):
            for az in np.arange(0, 360, max(6.0, 6.0 / np.cos(np.radians(el)))):
                e_, a_ = np.radians(el), np.radians(az)
                hemi.append(np.array([np.cos(a_) * np.cos(e_), np.sin(a_) * np.cos(e_), np.sin(e_)]))
        D, w, best = [], [], 0.0
        for k in range(max_suns):
            cand = None
            for dv in hemi:
                if D and max(float(dv @ x) for x in D) > np.cos(np.radians(15)):
                    continue
                for wk in ((1.0,) if not D else (0.5, 1.0, 2.0)):
                    s_ = self.score(D + [dv], w + [wk])[0]
                    if cand is None or s_ > cand[0]:
                        cand = (s_, dv, wk)
            if cand is None or cand[0] < best + gain:
                break
            D, w = D + [cand[1]], w + [cand[2]]
            best = self.refine(D, w)
            log("  gridfit %d suns: score %.3f %s" % (len(D), best, ["%.1f/%.1f w%.2f" % (*eldeg(x), y) for x, y in zip(D, w)]))
        return D, w, best

    def choose(self, pk, max_suns=3, cost=0.01, log=print):
        """Best subset of the peaks (find()) by this score, each sun weighted by its colour luminance (a
        clipped one tries 1, 1.5, 2x), minus cost per sun; then refined. Blends lose here on their own: a
        blend direction used as a sun lights points that see only one of the real suns."""
        import itertools
        best = (0.0, [], [])
        lum = [float(np.asarray(p["rgb"], float) @ Y) for p in pk]
        for k in range(1, min(max_suns, len(pk)) + 1):
            for S in itertools.combinations(range(len(pk)), k):
                if any(pk[a]["direction"] @ pk[b]["direction"] > np.cos(np.radians(15)) for a, b in itertools.combinations(S, 2)):
                    continue
                opts = [((1.0, 1.5, 2.0) if pk[i]["clipped"] else (1.0,)) for i in S]
                for f in itertools.product(*opts):
                    D = [pk[i]["direction"] for i in S]
                    w = [lum[i] * x for i, x in zip(S, f)]
                    sc_ = self.score(D, w)[0] - cost * k
                    if sc_ > best[0]:
                        best = (sc_, D, w)
        D, w = [np.asarray(x, float) for x in best[1]], list(best[2])
        if D:
            log("  gridfit chose %s score %.3f" % (["%.1f/%.1f" % eldeg(x) for x in D], best[0]))
            sc_ = self.refine(D, w)
            log("  gridfit refined %s score %.3f" % (["%.1f/%.1f w%.0f" % (*eldeg(x), y) for x, y in zip(D, w)], sc_))
        # A sun that is always seen together with others leaves no peak of its own (t1_rail: the zenith sun
        # of an overcast): try one more from a hemisphere grid while it pays more than cost.
        while D and len(D) < max_suns + 1:
            base = self.score(D, w)[0]
            cand = None
            for dv in self.hemi():
                if max(float(dv @ x) for x in D) > np.cos(np.radians(15)):
                    continue
                for f in (0.5, 1.0, 2.0):
                    s_ = self.score(D + [dv], w + [f * float(np.mean(w))])[0]
                    if cand is None or s_ > cand[0]:
                        cand = (s_, dv, f * float(np.mean(w)))
            if cand is None or cand[0] < base + 2 * cost:
                break
            D, w = D + [cand[1]], w + [cand[2]]
            sc_ = self.refine(D, w)
            log("  gridfit added %s score %.3f" % (["%.1f/%.1f w%.0f" % (*eldeg(x), y) for x, y in zip(D, w)], sc_))
        return D, w

    @staticmethod
    def hemi(step=6.0):
        out = [np.array([0.0, 0.0, 1.0])]
        for el in np.arange(8, 88, step):
            for az in np.arange(0, 360, max(step, step / np.cos(np.radians(el)))):
                e_, a_ = np.radians(el), np.radians(az)
                out.append(np.array([np.cos(a_) * np.cos(e_), np.sin(a_) * np.cos(e_), np.sin(e_)]))
        return out

    def refine(self, D, w):
        best = self.score(D, w)[0]
        for st in (4.0, 2.0, 1.0, 0.5):
            moved = True
            while moved:
                moved = False
                for k in range(len(D)):
                    u = np.cross(D[k], [0.0, 0.0, 1.0] if abs(D[k][2]) < 0.9 else [1.0, 0.0, 0.0])
                    u /= np.linalg.norm(u)
                    v_ = np.cross(D[k], u)
                    tr = [(D[k] + np.tan(np.radians(st)) * (a * u + b * v_), w[k]) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))]
                    tr += [(D[k], w[k] * f) for f in (1.25, 0.8)] if len(D) > 1 else []
                    for nd, nw in tr:
                        nd = nd / np.linalg.norm(nd)
                        if nd[2] <= 0.02:
                            continue
                        D2, w2 = list(D), list(w)
                        D2[k], w2[k] = nd, nw
                        s_ = self.score(D2, w2)[0]
                        if s_ > best + 1e-9:
                            D[k], w[k], best, moved = nd, nw, s_, True
        return best


def truth(stock):
    from tools.rend2.relight_probe.oracle import PAIRS
    from tools.rend2.relight_probe.sources import parse_map, SRC
    from tools.rend2.relight_probe.outdoor import suns
    if stock not in PAIRS:
        return None
    return [(s["direction"], float(s["light"])) for s in suns(parse_map(SRC / PAIRS[stock]))]


if __name__ == "__main__":
    files = archive_view()
    for m in sys.argv[1:]:
        r = find(m, files)
        print("== %s  noshadersun %s  shader sun %s  directed points %d/%d" % (m, r["noshadersun"], r["shader_sun"] is not None,
                                                                             r["lit_points"], r["points"]))
        for p in r["peaks"]:
            print("   peak el %5.1f az %5.1f share %.3f points %d rgb %s%s%s" % (*eldeg(p["direction"]), p["share"], p["points"],
                                                                     [int(v) for v in p["rgb"]], "  blend" if p.get("blend") else "",
                                                                     "  SUN x%d%s" % (p.get("same", 0), " CLIPPED" if p.get("clipped") else "")
                                                                     if any(p is s for s in r["suns"]) else ""))
        t = truth(m)
        if t is not None:
            tt = list(t)
            if r["shader_sun"] is not None:
                tt.append((r["shader_sun"]["direction"], r["shader_sun"]["intensity"]))
            for dv, li in tt:
                best = min((np.degrees(np.arccos(np.clip(s["direction"] @ dv, -1, 1))) for s in r["suns"]), default=None)
                print("   true sun el %5.1f az %5.1f light %g -> nearest found %s" % (*eldeg(dv), li, "%.1f deg" % best if best is not None else "none"))
            if not tt:
                print("   true: no sun")


def lightmap_check(stock, D, files=None, n=15000, radius=20.0, step=4.0, seed=5):
    """Do the grid suns agree with the stock lightmap? The lightgrid can come from another compile than the
    lightmap (q3map2 -nogrid relights the lightmap only): duel6's grid holds suns at 63.2/19.8 etc. with
    byte-identical directions over the whole map, while the shadows on its floors (a palm crown) put the
    sun at 60/48. For each grid sun: correlation of its sunlit mask with stock luminance on upward luxels
    (whole map, where only this sun of the set reaches is not separated), against every direction within
    `radius`. Returns per sun (grid corr, best corr, best direction, its distance)."""
    from tools.rend2.relight_probe import forward
    from tools.rend2.relight_probe.solve import dense_sun_responses
    sc = forward.Scene(stock, n_lux=n, seed=seed, files=files, patch_shadows=True)
    up = sc.T["nrm"][:, 2] > 0.7
    lum = np.minimum(sc.T["rgb"].astype(float), 255) @ Y
    out = []
    for k, d0 in enumerate(D):
        u = np.cross(d0, [0.0, 0.0, 1.0] if abs(d0[2]) < 0.9 else [1.0, 0.0, 0.0])
        u /= np.linalg.norm(u)
        v = np.cross(d0, u)
        trials = [np.asarray(d0, float)]
        offs = np.arange(-radius, radius + 1e-9, step)
        for a in offs:
            for b in offs:
                if (a, b) != (0, 0) and a * a + b * b <= radius * radius:
                    nd = d0 + np.tan(np.radians(a)) * u + np.tan(np.radians(b)) * v
                    nd /= np.linalg.norm(nd)
                    if nd[2] > 0.05:
                        trials.append(nd)
        g = dense_sun_responses(sc, np.array(trials), "lmchk%d" % k)
        cs = []
        for x in g:
            lit = (x > 0)[up].astype(float)
            cs.append(float(np.corrcoef(lit, lum[up])[0, 1]) if 0 < lit.mean() < 1 else -1.0)
        j = int(np.argmax(cs))
        out.append(dict(grid=round(cs[0], 3), best=round(cs[j], 3), best_dir=trials[j],
                        moved=round(float(np.degrees(np.arccos(np.clip(trials[j] @ d0, -1, 1)))), 1)))
    return out


def fitted_suns(stock, files=None, log=print):
    """GridFit.choose on the peaks of find(), cached per map in build/relight-probe/gridfit/<map>.json
    (the fit takes 10-120 s and every crop run of a map asks for it). Dicts like find()["suns"]."""
    import json
    from tools.rend2.relight_probe.bspdata import ROOT
    cache = ROOT / "build/relight-probe/gridfit" / (stock.replace("/", "_") + ".json")
    if cache.exists():
        rows = json.loads(cache.read_text())
    else:
        files = files or archive_view()
        r = find(stock, files)
        rows = []
        if r["peaks"]:
            g = GridFit(stock, files, n=12000)
            D, w = g.choose(r["peaks"], log=log)
            rows = [dict(direction=[float(v) for v in x], w=float(y)) for x, y in zip(D, w)]
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(rows))
    return [dict(direction=np.asarray(r_["direction"], float), rgb=[255.0, 255.0, 255.0], clipped=True, w=r_["w"]) for r_ in rows]


def _dome():
    out = [np.array([0.0, 0.0, 1.0])]
    for el, k in zip(np.radians([70, 52, 36, 22, 10]), (8, 12, 16, 16, 16)):
        for a in np.radians(np.arange(k) * 360.0 / k):
            out.append(np.array([np.cos(a) * np.cos(el), np.sin(a) * np.cos(el), np.sin(el)]))
    return np.array(out)


def sky_model(stock, files=None, dome=True, min_sky=0.7, max_near=0.05, n=20000, keep=0.05, max_dome=8, k_fudge=0.125, sep=25.0, dome_gain=0.7, dome_el=30.0, log=print):
    """Sky light from the "clean" lightgrid points: points that see sky in at least min_sky of a dome of directions
    and hit geometry within 128 units in at most max_near of 26 directions; no lamp sits there (t1_rail, ffa5:
    median lamp share 0 by the true lights). On them q3map2's TraceGrid is linear in the sun colours A_i for the
    stored direction t:  directed_c = sum_i vis_i max(u_i.t, 0) A_ic  (unclipped channels) and
    ambient_c = sum_i vis_i (0.25 - (0.25 - k) max(u_i.t, 0)) A_ic  above the _mingridlight floor (Raven k = 0.125;
    the true suns of t1_rail give the stock ambient at 0.99). NNLS over the suns of find() plus, with dome, a dome
    of 77 weak suns; dome members above `keep` of the total luminance are kept (at most max_dome).
    Measured (build/relight-probe/sk_clean.py): ffa5 suns 179/133/70 and 117/97/73 against the true 177/132/70 and
    128/105/78; t1_rail (rain: zenith + two side suns, really a lit sky) is explained far better with the dome
    (relative error 0.13 -> 0.06) but how it splits between suns is not determined (every clean point sees all).
    Returns dicts like find()["suns"] (direction, rgb, light, clipped=False, dome=bool), cached per map in
    build/relight-probe/gridsky/<map>_<options>.json."""
    import json
    from tools.rend2.relight_probe.bspdata import ROOT, trace_segments, in_opaque_brush
    from tools.rend2.relight_probe.controls import GRID
    from tools.rend2.relight_probe.fixtures import nnls_cd
    from tools.rend2.stock_lights.extract import bsp_lumps
    key = "%s_v2_d%d_s%g_n%g_k%g_m%d_p%g_g%g_e%g" % (stock.replace("/", "_"), int(dome), min_sky, max_near, keep, max_dome, sep, dome_gain, dome_el)
    cache = ROOT / "build/relight-probe/gridsky" / (key + ".json")
    if cache.exists():
        rows = json.loads(cache.read_text())
        return [dict(direction=np.asarray(r_["direction"], float), rgb=r_["rgb"], light=max(r_["rgb"]), clipped=False, dome=r_["dome"]) for r_ in rows]
    from tools.rend2.relight_probe import forward
    from tools.rend2.relight_probe.ext_gridamb import floor_color
    files = files or archive_view()
    data = read_member(files, "maps/%s.bsp" % stock)
    L = bsp_lumps(data)
    rec = np.frombuffer(bytes(L[15]), dtype=GRID)[np.frombuffer(bytes(L[17]), dtype="<u2")]
    _, _, T = grid_points(data)
    o, gs, nb = grid_geometry(stock, files)
    i = np.arange(len(T))
    pos = o + gs * np.stack([i % nb[0], (i // nb[0]) % nb[1], i // (nb[0] * nb[1])], 1)
    D = rec["dir"][:, 0].astype(float)
    Amb = rec["amb"][:, 0].astype(float)
    idx = np.flatnonzero((rec["styles"][:, 0] == 0) & (D.max(1) > 0))
    idx = idx[point_cluster(data, pos[idx]) >= 0]
    sc = forward.Scene(stock, n_lux=0, seed=1, files=files)
    rows = []
    if sc.has_sky and len(idx):
        idx = idx[~in_opaque_brush(data, sc.b.shader_cflags, pos[idx])]
        if len(idx) > n:
            idx = np.sort(np.random.default_rng(1).choice(idx, n, replace=False))
        P, T, D, Amb = pos[idx], T[idx], D[idx], Amb[idx]

        def vis(dirs, tag):
            V = np.zeros((len(P), len(dirs)), bool)
            for j, u in enumerate(dirs):
                E = P + u[None] * 65536.0
                V[:, j] = trace_segments(sc.tris, P, E, tag=tag + "a") & ~trace_segments(sc.nosky, P, E, tag=tag + "n")
            return V
        DM = _dome()
        Vd = vis(DM, "gsk_d")
        nd = np.array([(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) if (x, y, z) != (0, 0, 0)], float)
        nd /= np.linalg.norm(nd, axis=1, keepdims=True)
        near = np.zeros(len(P))
        for u in nd:
            near += trace_segments(sc.tris, P, P + u[None] * 128.0, tag="gsk_g", tree=sc.tree)
        near /= len(nd)
        clean = (Vd.mean(1) >= min_sky) & (near <= max_near) & (D @ np.array([0.3, 0.59, 0.11]) > 10)
        found = find(stock, files)["suns"]
        U = np.array([s_["direction"] for s_ in found]).reshape(-1, 3)
        V = vis(U, "gsk_s") if len(U) else np.zeros((len(P), 0), bool)

        nf = len(found)
        if dome:
            # dome members away from the found suns only: near a sun they stand in for it (duel8's one sun went
            # 94% to the dome, ffa5's suns lost a third)
            far = np.ones(len(DM), bool) if not nf else (DM @ U[:nf].T).max(1) < np.cos(np.radians(sep))
            # and above dome_el: low dome members took the lamps' light that leaks into the clean points (duel8)
            far &= DM[:, 2] >= np.sin(np.radians(dome_el)) - 1e-9
            U, V = np.concatenate([U, DM[far]]), np.concatenate([V, Vd[:, far]], 1)
        fl = floor_color(sc.b.worldspawn)[0]
        log("  sky model %s: %d clean grid points of %d, %d suns found, dome %s" % (stock, int(clean.sum()), len(P), nf, dome))

        def nnls(cols):
            cs = np.clip(T[clean] @ U[cols].T, 0, None)
            Gd, Ga = V[clean][:, cols] * cs, V[clean][:, cols] * (0.25 - (0.25 - k_fudge) * cs)
            A = np.zeros((len(cols), 3))
            e = t = 0.0
            for c in range(3):
                md, ma = D[clean, c] < 250, Amb[clean, c] > fl[c] + 4
                Gc = np.concatenate([Gd[md], Ga[ma]])
                yc = np.concatenate([D[clean, c][md], Amb[clean, c][ma]])
                A[:, c] = nnls_cd(Gc, yc)
                e += ((Gc @ A[:, c] - yc) ** 2).sum()
                t += (yc ** 2).sum()
            return A, float(np.sqrt(e / max(t, 1e-9)))
        if clean.sum() >= 20 and len(U):
            A, err = nnls(list(range(nf))) if nf else (np.zeros((0, 3)), 1.0)
            use_dome = False
            if dome and len(U) > nf:
                Ad, errd = nnls(list(range(len(U))))
                use_dome = errd < dome_gain * err
                log("  sky model: suns only err %.3f, with dome %.3f -> dome %s" % (err, errd, "kept" if use_dome else "not needed"))
                if use_dome:
                    A = Ad
            lum = A @ np.array([0.3, 0.59, 0.11])
            tot = max(lum.sum(), 1e-9)
            for j in range(nf):
                if lum[j] > 0:
                    rows.append(dict(direction=U[j].tolist(), rgb=A[j].tolist(), dome=False))
            if use_dome:
                order = [j for j in np.argsort(-lum) if j >= nf and lum[j] >= keep * tot][:max_dome]
                for j in order:
                    rows.append(dict(direction=U[j].tolist(), rgb=A[j].tolist(), dome=True))
            log("  sky model: suns %s, dome %d members" % ([np.round(A[j]).astype(int).tolist() for j in range(nf)],
                                                       sum(r_["dome"] for r_ in rows)))
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(rows))
    return [dict(direction=np.asarray(r_["direction"], float), rgb=r_["rgb"], light=max(r_["rgb"]), clipped=False, dome=r_["dome"]) for r_ in rows]
