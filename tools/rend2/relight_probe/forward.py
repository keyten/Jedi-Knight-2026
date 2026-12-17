"""Forward light model meant to equal q3map2's light stage on lightmap luxels.

Follows q3map2 (light.c / light_trace.c, NetRadiant 2022):
- point: add = photons / max(d, 16)^2 * cos, photons = light * scale * 7500
- spot: the same inside a cone to the target, radiusByDist = (radius + 16) / dist, 32-unit soft edge
- sun (_sun 1): add = light * cos along the direction target -> light; lit only where the ray reaches sky
- -fast envelope: a light is dropped where photons / d^2 < 1
- shadows: a ray is blocked by shadow-casting triangles and, for point and spot lights,
  by any solid BSP leaf (cluster -1) it passes through
Values are lightmap codes (0..255) before clamping.
"""
import numpy as np

from tools.rend2.stock_lights.extract import bsp_lumps
from tools.rend2.relight_probe import native
from tools.rend2.relight_probe.bspdata import Bsp, SURF_SKY, archive_view, in_opaque_brush, read_member, solid_tree, trace_segments

POINT_SCALE = 7500.0


def _num(v, default):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _vec(v):
    return np.array([float(x) for x in v.split()[:3]])


class Scene:
    """Stock BSP, a fixed luxel sample of lightmap style 0, occluders and the solid tree."""

    def __init__(self, stock, n_lux=12000, seed=1, files=None, luxel_bsp=None, interior=True, patch_shadows=False, lm_filter=False, block=1):
        """luxel_bsp: take luxel positions and colours from this baked copy instead of the stock lightmap.

        interior: keep only luxels whose centre lies inside the surface. Border luxels get an extrapolated
        position that often falls behind the adjacent wall; the compiler nudges those back, this model does not.

        lm_filter: model q3map2 -filter. Each light is averaged over the 3x3 luxel neighbourhood with
        weights 1 / 0.5 / 0.25 over mapped luxels (light_ydnar.c, luxelFilterRadius 1). The model is then
        evaluated on the sampled luxels and their neighbours (self.pos), and filtered() maps the result
        back to the sampled luxels (self.T).

        block: sample luxels in block x block groups of the lightmap grid instead of one by one, so that
        most filter neighbours are sampled luxels themselves and the evaluation set stays small.
        """
        self.stock = stock
        self.files = files or archive_view()
        self.data = read_member(self.files, "maps/%s.bsp" % stock)
        b = self.b = Bsp(stock, self.files)
        T0 = (Bsp(stock, self.files, path=luxel_bsp) if luxel_bsp else b).texels(slots=(0,))
        sel = np.flatnonzero((T0["style"] == 0) & ((T0["edge"] >= 0) | (not interior)))
        if interior:      # luxels buried in a neighbouring brush are filled from neighbours by the compiler
            sel = sel[~in_opaque_brush(self.data, b.shader_cflags, T0["pos"][sel].astype(np.float64) + T0["nrm"][sel])]
        if n_lux and n_lux < len(sel):
            rng = np.random.default_rng(seed)
            if block > 1:
                elig = {(int(a), int(c), int(d)): int(i) for i, a, c, d in zip(sel, T0["page"][sel], T0["px"][sel], T0["py"][sel])}
                chosen = set()
                for i in rng.permutation(sel):
                    a, c, d = int(T0["page"][i]), int(T0["px"][i]) // block * block, int(T0["py"][i]) // block * block
                    for dy in range(block):
                        for dx in range(block):
                            j = elig.get((a, c + dx, d + dy))
                            if j is not None:
                                chosen.add(j)
                    if len(chosen) >= n_lux:
                        break
                sel = np.array(sorted(chosen))
            else:
                sel = rng.choice(sel, n_lux, replace=False)
        self.T = {k: v[sel] for k, v in T0.items()}
        self.F = None
        self._Ft = None
        self.W = None        # row weights of the fit (solve: relative error, lightgrid rows); see to_sampled
        ev = sel
        if lm_filter:
            ok0 = np.flatnonzero(T0["style"] == 0)
            lut = {}
            for i, a, c, d in zip(ok0, T0["page"][ok0], T0["px"][ok0], T0["py"][ok0]):
                lut[(int(a), int(c), int(d))] = int(i)
            rows, cols, wts = [], [], []
            for r, i in enumerate(sel):
                a, c, d = int(T0["page"][i]), int(T0["px"][i]), int(T0["py"][i])
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        j = i if (dx == 0 and dy == 0) else lut.get((a, c + dx, d + dy))
                        if j is None:
                            continue
                        rows.append(r); cols.append(j); wts.append((1.0 if dx == 0 else 0.5) * (1.0 if dy == 0 else 0.5))
            rows, cols, wts = np.array(rows), np.array(cols), np.array(wts)
            # a neighbour must belong to the same raw lightmap: close in space and facing the same way,
            # and it must be a mapped luxel (not buried in a brush)
            dpos = np.linalg.norm(T0["pos"][cols] - T0["pos"][sel[rows]], axis=1)
            step = np.zeros(len(sel))
            np.maximum.at(step, rows, np.where(wts == 0.5, dpos, 0.0))
            near = dpos <= 1.6 * np.maximum(step[rows].clip(1.0), 1.0) + 1e-3
            same = (T0["nrm"][cols] * T0["nrm"][sel[rows]]).sum(1) > 0.9
            ucols = np.unique(cols)
            buried = np.zeros(len(T0["pos"]), bool)
            buried[ucols] = in_opaque_brush(self.data, b.shader_cflags, T0["pos"][ucols].astype(np.float64) + T0["nrm"][ucols])
            keep = (cols == sel[rows]) | (near & same & ~buried[cols])
            rows, cols, wts = rows[keep], cols[keep], wts[keep]
            ev, inv = np.unique(cols, return_inverse=True)
            norm = np.bincount(rows, weights=wts, minlength=len(sel))
            self.F = (rows, inv, wts / norm[rows])
        self.pos = T0["pos"][ev].astype(np.float64)
        self.nrm = T0["nrm"][ev].astype(np.float64)
        self.org = self.pos + self.nrm
        self.tris = b.occluder_triangles(patches=patch_shadows)      # True when baking with -patchshadows
        sky = set()
        for s in range(b.world_first, b.world_first + b.world_surface_count):
            if b.shader_sflags[b.surfs[s]["shader"]] & SURF_SKY:
                idx = b.surface_triangles(s)
                if idx is not None:
                    sky |= {t.tobytes() for t in b.verts["xyz"][idx].astype(np.float32)}
        self.has_sky = bool(sky)
        self.nosky = self.tris[np.array([t.tobytes() not in sky for t in self.tris])] if sky else self.tris
        self.tree = solid_tree(self.data)
        self.targets = {}
        for e in b.entities:
            k = e["keys"]
            if "targetname" in k and "origin" in k:
                self.targets.setdefault(k["targetname"], _vec(k["origin"]))
        self.tag = stock.replace("/", "_")
        L = bsp_lumps(self.data)
        self._planes = np.frombuffer(bytes(L[2]), dtype=np.dtype([("n", "<f4", 3), ("d", "<f4")]))
        self._nodes = np.frombuffer(bytes(L[3]), dtype=np.dtype([("plane", "<i4"), ("child", "<i4", 2), ("mm", "<i4", 6)]))
        self._leafs = np.frombuffer(bytes(L[4]), dtype=np.dtype([("cluster", "<i4"), ("area", "<i4"), ("rest", "<i4", 10)]))

    def append(self, pos, nrm, rgb):
        """Add observation rows that are not lightmap luxels (solve: lightgrid points, whose "normal" is the
        stored light direction). Not with lm_filter."""
        assert self.F is None
        n = len(pos)
        # surf: a surface without a lightmap, so that compare.baked_values (which looks up the surface of an
        # unmatched row for its single-colour lightmap) finds nothing for these rows
        nolm = np.flatnonzero(self.b.surfs["lmnum"][:, 0] < 0)
        fill = dict(surf=int(nolm[0]) if len(nolm) else -1, slot=0, style=0, edge=1.0, page=-1, px=0, py=0)
        for k, v in self.T.items():
            add = pos if k == "pos" else nrm if k == "nrm" else rgb if k == "rgb" else np.full(n, fill[k])
            self.T[k] = np.concatenate([v, np.asarray(add).astype(v.dtype)])
        self.pos = np.concatenate([self.pos, np.asarray(pos, np.float64)])
        self.nrm = np.concatenate([self.nrm, np.asarray(nrm, np.float64)])
        self.org = np.concatenate([self.org, np.asarray(pos, np.float64) + np.asarray(nrm, np.float64)])

    def keep(self, mask):
        """Drop sampled luxels (rows of self.T); the evaluation set stays as it is under lm_filter."""
        idx = np.flatnonzero(mask)
        self.T = {k: v[idx] for k, v in self.T.items()}
        if self.F is None:
            self.pos, self.nrm, self.org = self.pos[idx], self.nrm[idx], self.org[idx]
        else:
            rows, cols, w = self.F
            m = mask[rows]
            remap = np.cumsum(mask) - 1
            self.F = (remap[rows[m]], cols[m], w[m])
            self._Ft = None

    def cluster(self, pts):
        pts = np.asarray(pts, np.float64)
        node = np.zeros(len(pts), np.int64)
        act = np.arange(len(pts))
        while len(act):
            nd = self._nodes[node[act]]
            pl = self._planes[nd["plane"]]
            side = (np.einsum("ij,ij->i", pts[act], pl["n"].astype(np.float64)) - pl["d"]) < 0
            node[act] = nd["child"][np.arange(len(act)), side.astype(int)]
            act = act[node[act] >= 0]
        return self._leafs[-(node + 1)]["cluster"]

    def valid(self, pts):
        """q3map2 ClusterForPointExt >= 0: not in a solid leaf and not inside an opaque brush."""
        pts = np.asarray(pts, np.float64)
        return (self.cluster(pts) >= 0) & ~in_opaque_brush(self.data, self.b.shader_cflags, pts)

    def nudge(self, lights):
        """q3map2 SetupEnvelopes for a light in solid or inside an opaque brush.

        The compiler tries 4 x 4 x 4 offsets of 2 units per axis, in the order 0, 0, +1, -1, and has no
        break: every valid trial becomes the light's new origin and later trials start from it.
        The cluster of the last trial is what the light keeps, so a light whose last trial is invalid
        is dropped even if it moved. Source: light_ydnar.c SetupEnvelopes; checked on t1_rail (84 lights).
        """
        pl = [L for L in lights if L["kind"] != "sun"]
        self.nudged = self.dropped = 0
        if not pl:
            return list(lights)
        org = np.array([L["origin"] for L in pl])
        bad = np.flatnonzero(~self.valid(org))
        dead = set()
        if len(bad):
            cur = org[bad].copy()
            last = np.zeros(len(bad), bool)
            seq = (0.0, 0.0, 2.0, -2.0)
            for x in seq:
                for y in seq:
                    for z in seq:
                        trial = cur + np.array([x, y, z])
                        ok = self.valid(trial)
                        cur[ok] = trial[ok]
                        last = ok
            for k, j in enumerate(bad):
                if last[k]:
                    pl[j]["origin"] = cur[k]
                else:
                    dead.add(id(pl[j]))
        self.nudged, self.dropped = len(bad) - len(dead), len(dead)
        return [L for L in lights if id(L) not in dead]


def parse_lights(ents, targets, opt_scale=1.0):
    """q3map2 CreateEntityLights for the keys Raven used: light, scale, _color, target, radius, _sun."""
    out = []
    for e in ents:
        name = e.get("classname", "")
        if not name.lower().startswith("light") or "origin" not in e:
            continue
        if name.lower() == "lightjunior":        # grid-only light, never reaches the lightmap
            continue
        inten = _num(e.get("_light"), 0.0) or _num(e.get("light"), 0.0) or 300.0
        sc = _num(e.get("scale"), 1.0)
        inten *= sc if sc > 0 else 1.0
        col = _vec(e["_color"]) if "_color" in e else np.ones(3)
        col = col / col.max() if col.max() > 0 else np.ones(3)
        L = dict(kind="point", origin=_vec(e["origin"]), color=col, photons=inten * POINT_SCALE * opt_scale,
                 style=int(_num(e.get("style"), 0)), ent=e)
        dest = targets.get(e.get("target", ""))
        if dest is not None:
            n = dest - L["origin"]
            dist = float(np.linalg.norm(n))
            n = n / dist if dist > 0 else np.array([0.0, 0.0, -1.0])
            if e.get("_sun") == "1":
                L.update(kind="sun", direction=-n, photons=inten * opt_scale)
            else:
                L.update(kind="spot", normal=n, radius_by_dist=((_num(e.get("radius"), 0.0) or 64.0) + 16.0) / (dist or 64.0))
        out.append(L)
    return out


def geometric(scene, L, envelope=True, cut=1e-3):
    """Unshadowed contribution of a point or spot light: (luxel indices, codes per unit colour)."""
    dv = L["origin"][None] - scene.pos
    d = np.sqrt((dv * dv).sum(1))
    dd = np.maximum(d, 16.0)
    cos = (dv * scene.nrm).sum(1) / np.maximum(d, 1e-6)
    add = L["photons"] / (dd * dd) * np.clip(cos, 0.0, None)
    if envelope:
        add[L["photons"] / (dd * dd) < 1.0] = 0.0
    if L["kind"] == "spot":
        dbn = -(dv * L["normal"][None]).sum(1)                # distance along the axis
        rad = L["radius_by_dist"] * dbn
        sr = np.linalg.norm(scene.pos - (L["origin"][None] + dbn[:, None] * L["normal"][None]), axis=1)
        add[(dbn < 0) | (sr >= rad)] = 0.0
        edge = sr > rad - 32.0
        add[edge] *= np.clip((rad[edge] - sr[edge]) / 32.0, 0.0, 1.0)
    i = np.flatnonzero(add > cut)
    return i, add[i]


def responses(scene, lights, tag, solid=True, envelope=True, chunk=6_000_000, cut=1e-3):
    """Per light: (luxel indices, codes per unit colour), with shadows."""
    out = [None] * len(lights)
    pend, npend = [], 0

    def flush():
        nonlocal pend, npend
        if not pend:
            return
        o = np.concatenate([scene.org[i] for _, i, _ in pend])
        e = np.concatenate([np.broadcast_to(lights[c]["origin"], (len(i), 3)) for c, i, _ in pend])
        occ = trace_segments(scene.tris, o, e, tag=tag, tree=scene.tree if solid else None)
        k = 0
        for c, i, v in pend:
            m = ~occ[k:k + len(i)]
            out[c] = (i[m].astype(np.int32), v[m].astype(np.float32))
            k += len(i)
        pend, npend = [], 0

    suns = [c for c, L in enumerate(lights) if L["kind"] == "sun"]
    if native.enabled():          # the same computation in relight_native.cpp, results identical
        pc = [c for c, L in enumerate(lights) if L["kind"] != "sun"]
        for c, r in zip(pc, native.responses(scene, [lights[c] for c in pc], envelope, cut, solid)):
            out[c] = r
    else:
        for c, L in enumerate(lights):
            if L["kind"] == "sun":
                continue
            i, v = geometric(scene, L, envelope, cut)
            pend.append((c, i, v))
            npend += len(i)
            if npend > chunk:
                flush()
        flush()
    if suns:
        for c, r in zip(suns, sun_responses(scene, [lights[c]["direction"] for c in suns], tag)):
            out[c] = (r[0], r[1] * np.float32(lights[c]["photons"]))
    for f in getattr(scene, "post", ()):        # extension rows with their own law (solve ext_rows)
        out = f(scene, lights, out)
    return out


def sun_responses(scene, dirs, tag):
    """Per direction (toward the sun): (luxel indices, cos). Lit only where the ray reaches a sky surface."""
    idx, val, o, e = [], [], [], []
    nsun = getattr(scene, "sun_rows", None)        # rows after this are not lit by suns (solve: lightgrid rows)
    for d in dirs:
        cos = scene.nrm @ d
        i = np.flatnonzero(cos > 0.0)
        if nsun is not None:
            i = i[i < nsun]
        idx.append(i); val.append(cos[i]); o.append(scene.org[i]); e.append(scene.org[i] + d[None] * 65536.0)
    o, e = np.concatenate(o), np.concatenate(e)
    blocked = trace_segments(scene.nosky, o, e, tag=tag + "_sn")
    reach = trace_segments(scene.tris, o, e, tag=tag + "_sa") if scene.has_sky else np.zeros(len(o), bool)
    lit = reach & ~blocked
    out, k = [], 0
    for i, v in zip(idx, val):
        m = lit[k:k + len(i)]
        out.append((i[m].astype(np.int32), v[m].astype(np.float32)))
        k += len(i)
    for f in getattr(scene, "post_sun", ()):
        out = f(scene, dirs, out)
    return out


def to_sampled(scene, i, g):
    """Sparse response on the evaluation luxels -> sparse response on the sampled luxels (lightmap filter)."""
    if scene.F is None:
        return (i, g) if scene.W is None else (i, (g * scene.W[i]).astype(np.float32))
    if scene._Ft is None:
        rows, cols, w = scene.F
        o = np.argsort(cols, kind="stable")
        scene._Ft = (np.searchsorted(cols[o], np.arange(len(scene.pos) + 1)), rows[o], w[o])
    ptr, rows, w = scene._Ft
    n = len(scene.T["pos"])
    if not len(i):
        return np.zeros(0, np.int32), np.zeros(0, np.float32)
    st, cnt = ptr[i], ptr[i + 1] - ptr[i]
    tot = int(cnt.sum())
    rep_ = np.repeat(np.arange(len(i)), cnt)
    k = np.repeat(st, cnt) + (np.arange(tot) - np.repeat(np.cumsum(cnt) - cnt, cnt))
    out = np.bincount(rows[k], weights=g[rep_] * w[k], minlength=n)
    nz = np.flatnonzero(out)
    return nz.astype(np.int32), out[nz].astype(np.float32)


def filtered(scene, P):
    """Model values on the evaluation luxels -> values on the sampled luxels (identity without lm_filter)."""
    if scene.F is None:
        return P
    rows, cols, w = scene.F
    out = np.zeros((len(scene.T["pos"]),) + P.shape[1:])
    np.add.at(out, rows, P[cols] * (w[:, None] if P.ndim == 2 else w))
    return out


def total(scene, lights, R):
    """Sum of all lights on the sampled luxels (scene.T), lightmap filter included."""
    P = np.zeros((len(scene.pos), 3))
    for L, (i, g) in zip(lights, R):
        P[i] += g[:, None].astype(np.float64) * L["color"][None]
    return filtered(scene, P)
