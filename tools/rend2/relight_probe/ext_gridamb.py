"""Ambient part of the stock lightgrid as fit rows (solve(ext_rows=["gridamb"])).

q3map2 TraceGrid (NetRadiant light.c; gridDirectionality 1, gridAmbientDirectionality 0, JA grid scales 1):
every light that reaches a grid point gives a colour c_i (no cosine: point/spot photons / max(d, 16)^2 with the
spot cone, a sun its colour x photons where the ray reaches sky) along its direction u_i. With the stored
direction t of the point
    directed = sum max(u_i . t, 0) c_i                       (solve's grid rows)
    ambient  = 0.25 sum (1 - max(u_i . t, 0)) c_i  [+ fudge x directed]
and the stored ambient is max(ambient, minGridLight) per channel (minGridLight = worldspawn _color x
_mingridlight, else _minlight). No worldspawn ambient: q3map2 copies ambientColor into the grid before it is
read (SetupGrid runs first, and with an unset index), and Raven's grid shows none either.
Raven's compiler keeps the q3map "fudging" ambient += k x directed with k = 0.125 (gtk q3map2; id q3map 0.25,
NetRadiant 0): on t2_rancor's true lights (xa_fwd.py, 6000 open points, spots aimed at the BSP's info_null)
the model with k = 0.125 gives the stock ambient at corr 0.982, |d| 0.43; on the 5% of points above the floor
corr 0.968, median ratio 1.006, |d| 2.8 (k = 0: ratio 0.70; k = 0.25: 1.37). The same model with k = 0 against
the NetRadiant bake of those lights: above the floor corr 0.944, ratio 0.999. Most points sit at the floor
(t2_rancor 95%, siege_hoth 100%; crops 0-80%, xa_survey.py).
Per light: add x (0.25 - (0.25 - k) max(u . t, 0)), between k and 0.25 of the light's colour at the point.

The ambient sees every light from every side (1 - max(u.t, 0)): a lamp behind the point counts fully, which the
directed rows and the luxels do not. Where the stock sits at the floor the row only caps the sum (solve.resid):
a lamp too bright for that point is penalised.

Rows get a zero normal, so forward.geometric gives them nothing; post() / post_sun() add their responses.
Background: the grid of the same empty-list bake as solve.background (floors stripped, ambient kept), read along
the stock direction. The bake is NetRadiant's (k = 0): energy/4 = ambient_bg + directed_bg/4, so with the stock
direction bg0 = ambient_bg + 0.25 directed_bg - (0.25 - k) directed_bg clip(t_bg . t). bg1 = max(floor, bg0).
"""
import numpy as np

from tools.rend2.relight_probe import bgcache
from tools.rend2.relight_probe.bspdata import trace_segments, in_opaque_brush

EMPTY = '{\n"classname" "worldspawn"\n}\n'
CUT = 0.0035     # per unit light value (photons 7500): the -fast envelope (add <= 1) of a light of about 1 / CUT = 285


def read_grid(data):
    """(ambient rgb, directed rgb, unit direction, style-0 mask), one row per grid point."""
    from tools.rend2.relight_probe.controls import GRID, grid_points
    from tools.rend2.stock_lights.extract import bsp_lumps
    L = bsp_lumps(data)
    rec = np.frombuffer(bytes(L[15]), dtype=GRID)[np.frombuffer(bytes(L[17]), dtype="<u2")]
    _, _, d = grid_points(data)
    s0 = rec["styles"][:, 0] == 0
    return (rec["amb"][:, 0].astype(np.float32), rec["dir"][:, 0].astype(np.float32), d.astype(np.float32), s0)


def floor_color(ws):
    """minGridLight and ambientColor of the worldspawn (q3map2 LightWorld)."""
    def f(k):
        try:
            return float(ws.get(k, "") or 0.0)
        except ValueError:
            return 0.0
    try:
        col = np.array([float(v) for v in ws.get("_color", "").split()][:3]) if ws.get("_color") else np.ones(3)
    except ValueError:
        col = np.ones(3)
    if len(col) != 3 or np.linalg.norm(col) == 0:
        col = np.ones(3)
    fl = f("_mingridlight") if ws.get("_mingridlight", "") != "" else f("_minlight")
    amb = f("_ambient") or f("ambient")
    return col * fl, col * amb


def background_grid(stock, slot, text):
    """Grid of the empty-list bake with the floors stripped and the ambient kept (solve.background's bg0)."""
    from tools.rend2.relight_probe import solve
    from tools.rend2.relight_probe.oracle import bake, RAVEN_OPTS
    ed, ed_name = solve.floor_edit(stock, True)

    def compute():
        out, rc, _ = bake(stock, text, "xa_bg0" + slot, RAVEN_OPTS, slot=slot + "_xa", edit=ed)
        if rc != 0:
            raise RuntimeError("background bake failed: %s" % stock)
        return read_grid(open(out, "rb").read())
    return bgcache.cached("xagrid", stock, {"grid": np.zeros(1, np.uint8)},
                          [dict(text=text, extra_ents="", opts=RAVEN_OPTS, edit=ed_name, shader_suns=True, grid=1)],
                          compute, code=[read_grid])


def sun_free(stock, files, d):
    """Mask: stored direction not within 12 degrees of a grid sun or a positive mix of them (solve.grid_observations)."""
    from tools.rend2.relight_probe import gridsun
    sd = [np.asarray(s_["direction"], float) for s_ in gridsun.find(stock, files)["suns"]]
    if not sd or not len(d):
        return np.ones(len(d), bool)
    A_ = np.stack(sd, 1)
    Gm, B_ = A_.T @ A_, d @ A_
    x_ = np.zeros((len(d), len(sd)))
    for _ in range(40):
        for k_ in range(len(sd)):
            x_[:, k_] = np.maximum(0.0, (B_[:, k_] - x_ @ Gm[:, k_] + x_[:, k_] * Gm[k_, k_]) / Gm[k_, k_])
    q_ = x_ @ A_.T
    nq = np.linalg.norm(q_, axis=1)
    cosang = np.where(nq > 0, (q_ * d).sum(1) / np.maximum(nq, 1e-9), -1.0)
    return cosang < np.cos(np.radians(12.0))


def rows(ctx, n=3000, weight=1.0, dark=False, drop_suns=True, above=False, cut=CUT, sun=True, fudge=0.125, ctx_max=None):
    """n: rows at most. weight: row weight (on top of rel_c). dark: also points with directed < 8.
    drop_suns: leave out points a grid sun dominates. above: only points above the floor (no caps).
    sun: suns light the rows (post_sun). fudge: k (Raven 0.125).
    ctx_max (crop mode): leave out rows where the fixed context lights give more than this share of the stock
    ambient. The ambient sums light from every side and every distance, so the context (the blind reference list
    outside the crop) reaches the rows far more than the luxels: on ctf4 the true lights inside plus the context
    overshoot the stock ambient by 15%, while the true lights of the whole map hit it at ratio 0.98 (xa_fwd2.py)."""
    from tools.rend2.relight_probe import gridsun
    stock, scene, roi, slot, seed, log = ctx["stock"], ctx["scene"], ctx["roi"], ctx["slot"], ctx["seed"], ctx["log"]
    data = scene.data
    amb, dr, d, s0 = read_grid(data)
    o, gs, nb = gridsun.grid_geometry(stock, scene.files)
    i = np.arange(len(amb))
    pos = o + gs * np.stack([i % nb[0], (i // nb[0]) % nb[1], i // (nb[0] * nb[1])], 1)
    fl, ambc = floor_color(scene.b.worldspawn)
    m = s0 & ((dr.max(1) >= 8) if not dark else True)
    if roi is not None:
        m &= ((pos >= np.asarray(roi["lo"], float)) & (pos <= np.asarray(roi["hi"], float))).all(1)
    idx = np.flatnonzero(m)
    if len(idx):
        idx = idx[scene.cluster(pos[idx]) >= 0]
    if len(idx):
        idx = idx[~in_opaque_brush(data, scene.b.shader_cflags, pos[idx])]
    if drop_suns and len(idx):
        idx = idx[sun_free(stock, scene.files, d[idx].astype(float))]
    if above and len(idx):
        idx = idx[(amb[idx] > fl[None] + 1.5).any(1)]
    if len(idx) > n:
        idx = np.sort(np.random.default_rng(seed + 91).choice(idx, n, replace=False))
    if not len(idx):
        return None
    if roi and roi.get("bg_bsp"):
        ba, bd, bt, bs = read_grid(open(roi["bg_bsp"][0], "rb").read())
    else:
        ba, bd, bt, bs = background_grid(stock, slot, roi["context"] if roi else '{\n"classname" "worldspawn"\n}\n')
    t = d[idx].astype(np.float64)

    def along(g):
        ba_, bd_, bt_, bs_ = g
        c_ = np.clip((bt_[idx].astype(np.float64) * t).sum(1), 0.0, 1.0)
        return np.where(bs_[idx, None], ba_[idx] + 0.25 * bd_[idx] - (0.25 - fudge) * bd_[idx] * c_[:, None], 0.0).astype(np.float64)
    bg0 = along((ba, bd, bt, bs))
    if ctx_max is not None and roi and roi.get("context") and not roi.get("bg_bsp"):
        e0 = along(background_grid(stock, slot, EMPTY))
        share = ((bg0 - e0) @ np.array([0.3, 0.59, 0.11])) / np.maximum(amb[idx].astype(np.float64) @ np.array([0.3, 0.59, 0.11]), 1.0)
        k_ = share <= float(ctx_max)
        log("  gridamb: %d of %d rows with context share <= %g (median share %.2f)" % (int(k_.sum()), len(idx), float(ctx_max), float(np.median(share))))
        idx, t, bg0 = idx[k_], t[k_], bg0[k_]
        if not len(idx):
            return None
    bg1 = np.maximum(bg0, fl[None])
    y = amb[idx].astype(np.float64)
    ab = (y > bg1 + 1.5).any(1)
    log("  gridamb: floor %s ambient %s; %d rows, %.0f%% above the floor, bg mean %.1f stock mean %.1f" % (
        np.round(fl, 1).tolist(), np.round(ambc, 1).tolist(), len(idx), 100 * ab.mean(), bg0.mean(), y.mean()))
    scene.xa_t = t
    scene.xa_cut = float(cut)
    scene.xa_k = float(fudge)

    def post(scene_, lights, out):
        return amb_post(scene_, lights, out)

    def post_sun(scene_, dirs, out):
        return amb_post_sun(scene_, dirs, out) if sun else out
    return dict(pos=pos[idx].astype(np.float64), nrm=np.zeros((len(idx), 3)), rgb=y, bg0=bg0, bg1=bg1,
                weight=None if weight == 1.0 else np.full(len(idx), float(weight)), post=post, post_sun=post_sun)


def _merge(old, i, g):
    oi, og = old
    if not len(i):
        return old
    ni, ng = np.concatenate([oi, i.astype(np.int32)]), np.concatenate([og, g.astype(np.float32)])
    if len(oi) and oi[-1] > i[0]:
        o = np.argsort(ni, kind="stable")
        ni, ng = ni[o], ng[o]
    return ni, ng


def amb_post(scene, lights, out, chunk=4_000_000, law="amb"):
    """Ambient responses of point and spot lights on the gridamb rows, shadowed like forward.responses."""
    s, e = scene.row_groups["gridamb"]
    P, t, cut, kf = scene.pos[s:e], scene.xa_t, scene.xa_cut, getattr(scene, "xa_k", 0.125)
    pend, npend = [], 0

    def flush():
        nonlocal pend, npend
        if not pend:
            return
        o_ = np.concatenate([P[k] for _, k, _ in pend])
        e_ = np.concatenate([np.broadcast_to(lights[c]["origin"], (len(k), 3)) for c, k, _ in pend])
        occ = trace_segments(scene.tris, o_, e_, tag="xa", tree=scene.tree)
        q = 0
        for c, k, v in pend:
            mk = ~occ[q:q + len(k)]
            out[c] = _merge(out[c], s + k[mk], v[mk])
            q += len(k)
        pend, npend = [], 0

    for c, L in enumerate(lights):
        if L["kind"] == "sun":
            continue           # sun_responses -> amb_post_sun
        dv = L["origin"][None] - P
        dist = np.sqrt((dv * dv).sum(1))
        dd = np.maximum(dist, 16.0)
        add = L["photons"] / (dd * dd)
        if L["kind"] == "spot":
            dbn = -(dv * L["normal"][None]).sum(1)
            rad = L["radius_by_dist"] * dbn
            sr = np.linalg.norm(P - (L["origin"][None] + dbn[:, None] * L["normal"][None]), axis=1)
            add[(dbn < 0) | (sr >= rad)] = 0.0
            edge = sr > rad - 32.0
            add[edge] *= np.clip((rad[edge] - sr[edge]) / 32.0, 0.0, 1.0)
        u = dv / np.maximum(dist, 1e-6)[:, None]
        keep = add > cut       # the grid's -fast envelope: q3map2 drops a light whose add (before colour) <= 1
        dot = np.clip((u * t).sum(1), 0.0, 1.0)
        add *= 0.25 - (0.25 - kf) * dot if law == "amb" else dot if law == "dir" else 1.0
        k = np.flatnonzero(keep & (add > 0))
        if len(k):
            pend.append((c, k, add[k]))
            npend += len(k)
            if npend > chunk:
                flush()
    flush()
    return out


def amb_post_sun(scene, dirs, out):
    """Sun responses per unit photons on the gridamb rows: 0.25 - (0.25 - k) max(d . t, 0) where the ray reaches sky."""
    s, e = scene.row_groups["gridamb"]
    nsun = getattr(scene, "sun_rows", None)
    if (nsun is not None and s >= nsun) or not scene.has_sky:
        return out
    P, t = scene.pos[s:e], scene.xa_t
    for c, dvec in enumerate(dirs):
        dvec = np.asarray(dvec, float)
        E = P + dvec[None] * 65536.0
        lit = trace_segments(scene.tris, P, E, tag="xa_sa") & ~trace_segments(scene.nosky, P, E, tag="xa_sn")
        w = 0.25 - (0.25 - getattr(scene, "xa_k", 0.125)) * np.clip(t @ dvec, 0.0, 1.0)
        k = np.flatnonzero(lit & (w > 0))
        out[c] = _merge(out[c], s + k, w[k])
    return out
