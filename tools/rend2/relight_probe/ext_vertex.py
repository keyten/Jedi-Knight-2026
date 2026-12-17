"""Vertex colours of the stock BSP as fit rows (solve(ext_rows=["vertex"])).

Surfaces without a lightmap (lmnum < 0: vertex-lit brush faces, patches and misc_model geometry) store the
light of style 0 at every vertex. The compiler computes it at the vertex position along the vertex normal,
so a vertex is a luxel without the lightmap filter: forward.geometric applies as it is (pos, nrm).
Checked on the true lights (xv_check.py, xv_fwd.py): q3map2's vertex colours match Raven's at corr 0.90
(t2_rancor) / 0.81 (siege_hoth), median ratio 1.00 (luxels 0.97). Vertices of lightmapped surfaces repeat
their own lightmap (corr 0.96-0.98 with the luxel under them) and are left out unless lightmapped=True.

Background: the vertex colours of two compiler bakes of the empty list (with the crop context), without and
with the worldspawn floors (_minvertexlight), as solve.background does for luxels; cached by bgcache.
"""
from pathlib import Path

import numpy as np

from tools.rend2.relight_probe import bgcache
from tools.rend2.relight_probe.bspdata import Bsp, SURF_SKY, in_opaque_brush

SURF_NODRAW = 0x80
Y = np.array([0.3, 0.59, 0.11])


def eligible(scene, lo, hi, lightmapped=False):
    """Unique vertices in the box: (vertex indices, positions, unit normals)."""
    b = scene.b
    ids = []
    for r in b.surfs:
        if r["type"] == 4 or r["nv"] <= 0:
            continue
        if (r["lmnum"][0] >= 0) and not lightmapped:
            continue
        if b.shader_sflags[r["shader"]] & (SURF_SKY | SURF_NODRAW):
            continue
        ids.append(np.arange(r["fv"], r["fv"] + r["nv"]))
    if not ids:
        return np.zeros(0, np.int64), np.zeros((0, 3)), np.zeros((0, 3))
    i = np.concatenate(ids)
    p = b.verts["xyz"][i].astype(np.float64)
    n = b.verts["n"][i].astype(np.float64)
    m = np.ones(len(i), bool) if lo is None else ((p >= lo) & (p <= hi)).all(1)
    nn = np.linalg.norm(n, axis=1)
    m &= nn > 0.5
    i, p, n = i[m], p[m], n[m] / nn[m, None]
    # one row per position and normal (vertices shared by neighbouring surfaces)
    key = np.round(np.concatenate([p, n * 8.0], 1), 1)
    _, first = np.unique(key, axis=0, return_index=True)
    first = np.sort(first)
    i, p, n = i[first], p[first], n[first]
    c = b.verts["c"][i, 0, :3]
    m = (c.max(1) > 0) & (c.max(1) < 250)
    if m.any():
        m[m] = scene.cluster(p[m] + n[m]) >= 0
    if m.any():
        m[m] = ~in_opaque_brush(scene.data, b.shader_cflags, p[m] + n[m])
    return i[m], p[m], n[m]


def vertex_background(stock, idx, slot, lights_text, ambient_additive=True):
    """Vertex colours (style 0) at idx of the empty-list bakes without / with the floors."""
    from tools.rend2.relight_probe import solve as S
    from tools.rend2.relight_probe.oracle import bake, RAVEN_OPTS
    ed, ed_name = S.floor_edit(stock, ambient_additive)

    def bake_both():
        out = []
        for tag, edit in (("xvbg0", ed), ("xvbg1", None)):
            p, rc, _ = bake(stock, lights_text, tag, RAVEN_OPTS, slot=slot, edit=edit)
            if rc != 0:
                raise RuntimeError("vertex background bake %s failed (rc %d)" % (tag, rc))
            out.append(Bsp(stock, path=p).verts["c"][idx, 0, :3].astype(np.float32))
            try:
                p.unlink()
            except OSError:
                pass
        return tuple(out)
    T = dict(vidx=np.asarray(idx, np.int64))
    return bgcache.cached("bgv", stock, T, [dict(text=lights_text, extra_ents="", opts=RAVEN_OPTS, edit=ed_name, shader_suns=True, vert=1),
                                            dict(text=lights_text, extra_ents="", opts=RAVEN_OPTS, edit=None, shader_suns=True, vert=1)],
                          bake_both, code=[eligible, vertex_background])


def _surf_of(b):
    """Surface index of every drawvert."""
    sid = np.full(len(b.verts), -1, np.int64)
    for k, r in enumerate(b.surfs):
        if r["nv"] > 0:
            sid[r["fv"]:r["fv"] + r["nv"]] = k
    return sid


def validate(ctx, path, idx, p, nrm, bg0, bg1, min_corr=0.75, min_group=15, skip_types=(2,)):
    """Keep the vertex groups (surface type, shader) that the lamps of an earlier blind pass (its .map, solved
    without vertex rows) predict: corr(stock - bg0, prediction) >= min_corr over >= min_group unclipped rows.
    q3map2 samples a vertex at the vertex and nudges a dark one up to 8 units (xv_rail2.py), which forward.py
    cannot follow; on t1_rail such groups (rail/gripper, doordirt, fern models) fit at corr 0.14-0.22 blind
    (0.43-0.58 with the true lights) and clean faces at 0.83-0.98. Patches (type 2) look clean blind (0.78) but
    are not (0.10-0.56 true): skipped."""
    import copy
    from tools.rend2.relight_probe import forward
    from tools.rend2.relight_probe.sources import parse_map, vec
    scene, log = ctx["scene"], ctx["log"]
    ents = parse_map(Path(path))
    tg = {e["targetname"]: np.array(vec(e["origin"])) for e in ents if "targetname" in e and "origin" in e}
    tg.update({k: np.asarray(v, float) for k, v in scene.targets.items() if k not in tg})
    L = [l for l in forward.parse_lights(ents, tg) if l["style"] == 0]
    s = copy.copy(scene)
    s.pos, s.org, s.nrm = p, p + nrm, nrm
    s.T = dict(scene.T)
    s.T["pos"] = p
    s.F, s.W, s.post, s.post_sun = None, None, [], []
    pred = np.zeros(len(p))
    for l, (i, g) in zip(L, forward.responses(s, L, ctx["tag"] + "_val", envelope=True)):
        pred[i] += g * float(l["color"] @ Y)
    rgb = scene.b.verts["c"][idx, 0, :3]
    obs = np.maximum(rgb.astype(np.float64) - bg0, 0.0) @ Y
    unclipped = rgb.max(1) < 250
    sid = _surf_of(scene.b)[idx]
    key = scene.b.surfs["type"][sid].astype(np.int64) * 100000 + scene.b.surfs["shader"][sid]
    keep = np.zeros(len(idx), bool)
    kept, dropped = 0, 0
    for k in np.unique(key):
        m = key == k
        if k // 100000 in skip_types:
            dropped += 1
            continue
        mu = m & unclipped
        c = np.corrcoef(obs[mu], pred[mu])[0, 1] if mu.sum() >= min_group and obs[mu].std() > 1e-6 and pred[mu].std() > 1e-6 else np.nan
        if c >= min_corr:
            keep |= m
            kept += 1
        else:
            dropped += 1
    log("  vertex rows: validated by %d lamps of %s: %d of %d rows kept (%d groups kept, %d dropped)" % (
        len(L), Path(path).name, int(keep.sum()), len(idx), kept, dropped))
    return idx[keep], p[keep], nrm[keep], bg0[keep], bg1[keep]


def rows(ctx, n=3000, weight=1.0, lightmapped=False, min_rows=20, sunlit=True, types=None, diag_npz=None, diag_mode=None, mode="fit",
         validate_map=None, min_corr=0.75, min_group=15, skip_types=(2,), gate_cands=False, bake_rounds=True):
    scene, roi = ctx["scene"], ctx["roi"]
    lo = np.asarray(roi["lo"], float) if roi else None
    hi = np.asarray(roi["hi"], float) if roi else None
    idx, p, nrm = eligible(scene, lo, hi, lightmapped)
    if len(idx) < min_rows:
        ctx["log"]("  vertex rows: %d eligible, below %d" % (len(idx), min_rows))
        return None
    from tools.rend2.relight_probe.solve import EMPTY
    bg0, bg1 = vertex_background(ctx["stock"], idx, ctx["slot"], roi["context"] if roi else EMPTY)
    bg0 = bg0.astype(np.float64)
    bg1 = np.maximum(bg1.astype(np.float64), bg0)
    if n and len(idx) > n:
        k = np.sort(np.random.default_rng(int(ctx["seed"]) + 501).choice(len(idx), int(n), replace=False))
        idx, p, nrm, bg0, bg1 = idx[k], p[k], nrm[k], bg0[k], bg1[k]
    if types is not None:
        st_ = scene.b.surfs["type"][_surf_of(scene.b)[idx]]
        k_ = np.isin(st_, list(types))
        idx, p, nrm, bg0, bg1 = idx[k_], p[k_], nrm[k_], bg0[k_], bg1[k_]
    if diag_npz:
        # DIAGNOSTIC ONLY, not blind (build/relight-probe/xv_rail2.py, true lights): "nudge" moves the rows to
        # q3map2's nudged sample positions, "drop_dark" drops the rows dark at the vertex itself
        z_ = np.load(diag_npz)
        pos_ = {int(i_): k_ for k_, i_ in enumerate(z_["idx"])}
        j_ = np.array([pos_.get(int(i_), -1) for i_ in idx])
        if diag_mode == "nudge":
            h_ = j_ >= 0
            p = p.copy()
            p[h_] = z_["Cpos"][j_[h_]]
        elif diag_mode == "drop_dark":
            k_ = (j_ < 0) | ~z_["dark"][np.maximum(j_, 0)]
            idx, p, nrm, bg0, bg1 = idx[k_], p[k_], nrm[k_], bg0[k_], bg1[k_]
    if validate_map and len(idx):
        idx, p, nrm, bg0, bg1 = validate(ctx, validate_map, idx, p, nrm, bg0, bg1, min_corr, min_group, skip_types)
        if len(idx) < min_rows:
            return None
    if not sunlit and scene.has_sky and len(idx):
        # leave out vertices a grid sun reaches. Tried for t1_rail (crop 0.910 -> 0.865 with vertex rows): 814
        # of 1727 rows left out, crop 0.866, no gain; off by default
        from tools.rend2.relight_probe import gridsun
        from tools.rend2.relight_probe.bspdata import trace_segments
        o = p + nrm
        vis = np.zeros(len(idx), bool)
        for s_ in gridsun.find(ctx["stock"], scene.files)["suns"]:
            d_ = np.asarray(s_["direction"], float)
            m_ = (nrm @ d_) > 0
            if m_.any():
                E_ = o[m_] + d_[None] * 65536.0
                vis[np.flatnonzero(m_)] |= trace_segments(scene.tris, o[m_], E_, tag=ctx["tag"] + "_sv") & \
                    ~trace_segments(scene.nosky, o[m_], E_, tag=ctx["tag"] + "_sn")
        keep_ = ~vis
        ctx["log"]("  vertex rows: %d sunlit left out" % int(vis.sum()))
        idx, p, nrm, bg0, bg1 = idx[keep_], p[keep_], nrm[keep_], bg0[keep_], bg1[keep_]
        if len(idx) < min_rows:
            return None
    rgb = scene.b.verts["c"][idx, 0, :3]
    if mode == "cap":
        # rows only cap the lamps' sum at the stock light (solve.resid: a row at its floor). q3map2 nudges a vertex
        # that is dark at its own position up to 8 units away (xv_rail2.py): t1_rail, 155 of 1,267 lit rows the
        # true lights leave dark at the vertex; vertex rows took the crop 0.910 -> 0.865, without those 155 (oracle)
        # 0.895. Which rows they are cannot be told without the lights (pinch test xv_rail5.py: 37 of 155)
        light = np.maximum(rgb.astype(np.float64) - bg0, 0.0)
        bg0 = rgb.astype(np.float64)
        bg1 = bg0 + light
    ctx["log"]("  vertex rows: %d (mean stock %.0f, background %.0f)" % (len(idx), float((rgb.astype(float) @ Y).mean()), float((bg0 @ Y).mean())))
    post = None
    if gate_cands or not bake_rounds:
        # gate_cands: solve's candidate filter (responses on >= 8 rows) counts the vertex rows too (t2_rancor +37
        # point, +646 spot candidates). On the first (candidate) response call a light with < 8 rows before the
        # vertex rows loses its vertex responses, so the filter sees what it saw without them. Tried 2026-12: the
        # candidate set is then as without vertex rows, the crop is not (0.908) - not the cause.
        first = [True]

        def post(scene, lights, out):
            if not first[0] or len(lights) < 200:
                return out
            first[0] = False
            s0, e0 = scene.row_groups["vertex"]
            if not bake_rounds:
                # solve.run's bake rounds rescale every lamp by stock / bake over the rows it lights, with the bake
                # read by compare.match (nearest luxel within 4 units, normal within ~25 deg). A vertex row then
                # pairs its stock vertex colour with a luxel of a neighbouring coplanar lightmapped face: t2_rancor
                # 616 of 2,621 rows (corr 0.81), t1_rail all 1,727 (corr 0.30), and the rescale follows those
                # pairs at any row weight (0.01: crop 0.928 -> 0.909). A zero normal in T matches nothing (the
                # forward model reads scene.nrm, not T), so the rounds see the luxels only.
                scene.T["nrm"][s0:e0] = 0
            if not gate_cands:
                return out
            res = []
            for r in out:
                if r is None:
                    res.append(r)
                    continue
                k = r[0] < s0
                res.append(r if k.sum() >= 8 else (r[0][k], r[1][k]))
            return res
    return dict(pos=p, nrm=nrm, rgb=rgb, bg0=bg0, bg1=bg1, weight=None if weight == 1.0 else np.full(len(idx), float(weight)),
                post=post)
