"""Tiled blind solve: the solver works on tiles of a box, each with its own luxel sample, so a big map gets
the luxel density of a crop (crop density curve, 2026-11-14: at full-map density a crop falls to the
reference, at 4x it gets most of the gain).

Tiles: k-d split of the box at the median luxel until a tile has at most `leaf` luxels. Every light belongs
to one tile (the one that solved it; reference lights by position). Tile k is solved against fixed context:
all lights of the other tiles, the frozen reference outside the box (crop.context) and the fixed suns.
Tiles closer than `sep` units to each other get different colours; the tiles of one colour share one pair
of background bakes (context = everything except that colour's lights), so a pass costs 2 bakes per colour,
not per tile. A light of one tile reaching another tile of the same colour is missing from that tile's
background: the price of sharing, kept small by `sep`.

Passes are Gauss-Seidel by colour: pass 1 starts from the reference lights, later colours see the lights
the earlier colours just solved. After the passes the union is rescaled by compiler bakes as in solve.run
(each light against the luxels of its own tile).

Suns are not solved here: they come fixed from a .map (for a crop, its own sun-scan result), see plan.

usage (crop test; the box is the crop box, scoring as in crop.py on luxels no tile fitted on):
  PYTHONPATH=. python -m tools.rend2.relight_probe.tile crop <crop id> <seed> <label> <suns .map|-> <kwargs JSON>
  kwargs: leaf, fit_frac, n_lux (per tile), passes, rounds, sep, and solve() keywords (censor_luxel, lam, ...)
"""
import json
import os
import re
import sys
import time
from pathlib import Path

import numpy as np

from tools.rend2.relight_probe import crop as C
from tools.rend2.relight_probe.oracle import RAVEN_OPTS, bake, strip_minlight
from tools.rend2.relight_probe.solve import floor_edit, luxel_values, solve, to_map

WS = '{\n"classname" "worldspawn"\n}\n'
TILE_OPTS = ("leaf", "fit_frac", "n_lux", "passes", "rounds", "sep", "min_side")


def kd_tiles(pos, lo, hi, leaf, min_side=256.0):
    """Boxes covering [lo, hi], split at the median luxel along the longest side, at most `leaf` luxels each."""
    out, todo = [], [(np.asarray(lo, float), np.asarray(hi, float), pos)]
    while todo:
        a, b, p = todo.pop()
        ax = int(np.argmax(b - a))
        if len(p) <= leaf or (b - a)[ax] < 2 * min_side:
            out.append((a, b, len(p)))
            continue
        v = np.unique(p[:, ax])
        if len(v) < 2:
            out.append((a, b, len(p)))
            continue
        m = np.searchsorted(v, np.median(p[:, ax]))
        m = min(max(m, 1), len(v) - 1)
        cut = float(np.clip((v[m - 1] + v[m]) / 2, a[ax] + min_side, b[ax] - min_side))
        b1, a2 = b.copy(), a.copy()
        b1[ax] = a2[ax] = cut
        todo += [(a, b1, p[p[:, ax] < cut]), (a2, b, p[p[:, ax] >= cut])]
    return out


def colours(tiles, sep):
    """Greedy colouring: tiles whose boxes are closer than sep get different colours."""
    n = len(tiles)
    gap = lambda i, j: float(np.linalg.norm(np.maximum(0, np.maximum(tiles[i][0] - tiles[j][1], tiles[j][0] - tiles[i][1]))))
    col = [-1] * n
    for i in sorted(range(n), key=lambda i: -tiles[i][2]):
        bad = {col[j] for j in range(n) if col[j] >= 0 and gap(i, j) < sep}
        col[i] = next(c for c in range(n) if c not in bad)
    return col


def light_ent(l):
    m = float(l["rgb"].max())
    tgt = '"target" "%s"\n' % l["target"] if l.get("kind") == "spot" else ""
    if tgt and l.get("radius", 64.0) != 64.0:
        tgt += '"radius" "%g"\n' % l["radius"]
    return ('{\n"classname" "light"\n"origin" "%.1f %.1f %.1f"\n"light" "%.3f"\n"_color" "%.4f %.4f %.4f"\n%s}\n'
            % (*l["origin"], m, *(l["rgb"] / m), tgt)) if m >= 0.05 else ""


def fixed_suns(path):
    """_sun light entities and their info_null targets from a saved .map (crop.py out_map)."""
    if path in (None, "", "-"):
        return "", ""
    ents = C.ENT.findall(Path(path).read_text())
    suns = [e if e.endswith("\n") else e + "\n" for e in ents if '"_sun" "1"' in e]
    names = {re.search(r'"target" "([^"]+)"', e).group(1) for e in suns}
    extra = [e if e.endswith("\n") else e + "\n" for e in ents
             if '"classname" "info_null"' in e and re.search(r'"targetname" "([^"]+)"', e).group(1) in names]
    return "".join(suns), "".join(extra)


def merge_suns(found, centre, merge_deg, max_suns, weak_sun, log=print, min_el=10.0, max_code=500.0):
    """Global suns from the suns the tiles picked in pass 0. A tile sun's weight is the light it adds over the
    tile's fit luxels; suns within merge_deg are one sun (weighted mean direction and colour code); a merged
    sun below weak_sun of the strongest is dropped, as solve() drops weak suns. A real sun is seen by every
    tile with open sky in the same direction; a filler sun of an indoor tile has no support elsewhere, but is
    kept if it is strong: telling the two apart is open.
    Degenerate tile suns (2026-11-15): a small tile with censor_luxel fits a sun at the horizon (duel6: el 1.5,
    code 1100-2000) as a flat fill on floors, the walls facing it clip and clipped luxels are only a lower
    bound; or a zenith sun 4x too bright (t1_fatal: 1149 where the full-map solve has 237). Suns below min_el
    are dropped; a colour code above max_code (a surface facing the sun clips at about 255) is scaled down to
    it before the weights are taken, and the rescale rounds set the final intensity."""
    keep_found = []
    for s_ in found:
        el = np.degrees(np.arcsin(np.clip(s_["direction"][2], -1, 1)))
        if el < min_el:
            log("  tile %d sun el %.1f code %s: below %.0f deg, dropped" % (s_["tile"], el, np.round(s_["code"], 1).tolist(), min_el))
            continue
        cm = float(np.max(s_["code"]))
        if cm > max_code:
            log("  tile %d sun el %.1f code %s: clamped to %.0f" % (s_["tile"], el, np.round(s_["code"], 1).tolist(), max_code))
            s_ = dict(s_, code=np.asarray(s_["code"], float) * (max_code / cm), w=s_["w"] * max_code / cm)
        keep_found.append(s_)
    found = keep_found
    groups = []
    for s_ in sorted(found, key=lambda x: -x["w"]):
        for g in groups:
            if g["dir"] @ s_["direction"] > np.cos(np.radians(merge_deg)):
                g["m"].append(s_)
                break
        else:
            groups.append(dict(dir=np.asarray(s_["direction"], float), m=[s_]))
    out = []
    for g in groups:
        w = np.array([m["w"] for m in g["m"]])
        d = (np.array([m["direction"] for m in g["m"]]) * w[:, None]).sum(0)
        out.append(dict(direction=d / np.linalg.norm(d), code=(np.array([m["code"] for m in g["m"]]) * w[:, None]).sum(0) / w.sum(),
                        w=float(w.sum()), tiles=sorted({m["tile"] for m in g["m"]})))
    out.sort(key=lambda x: -x["w"])
    keep = [o for o in out if o["w"] >= weak_sun * out[0]["w"]][:max_suns] if out else []
    kept = {id(o) for o in keep}           # dicts hold arrays: no == / in on them
    for o in out:
        el = np.degrees(np.arcsin(np.clip(o["direction"][2], -1, 1)))
        az = np.degrees(np.arctan2(o["direction"][1], o["direction"][0])) % 360
        log("  tile sun el %4.1f az %5.1f code %s weight %.3g tiles %s%s" % (el, az, np.round(o["code"], 1).tolist(), o["w"], o["tiles"],
                                                                          "" if id(o) in kept else "  (dropped)"))
    text, extra = to_map([], keep, None, np.asarray(centre, float))
    info = [dict(el=round(float(np.degrees(np.arcsin(o["direction"][2]))), 1), az=round(float(np.degrees(np.arctan2(o["direction"][1], o["direction"][0])) % 360), 1),
                 code=np.round(o["code"], 1).tolist(), tiles=o["tiles"], kept=id(o) in kept) for o in out]
    return text[len(WS):] if text.startswith(WS) else text, extra, info


def anchor_suns(found, gs, centre, cone, log=print):
    """Grid suns after the tiles refined them: each grid sun takes the direction and code of the tile sun
    within cone (+1 deg) of it that adds the most light; a grid sun no tile used is left out (it does not
    reach the box). Same return as merge_suns."""
    keep, info = [], []
    for k, g in enumerate(gs):
        cand = [s_ for s_ in found if s_["direction"] @ g["direction"] > np.cos(np.radians(cone + 1.0))]
        el, az = (round(float(v), 1) for v in (np.degrees(np.arcsin(g["direction"][2])), np.degrees(np.arctan2(g["direction"][1], g["direction"][0])) % 360))
        if not cand:
            log("  grid sun %d el %.1f az %.1f: no tile uses it" % (k, el, az))
            info.append(dict(el=el, az=az, kept=False))
            continue
        b = max(cand, key=lambda x: x["w"])
        keep.append(dict(direction=np.asarray(b["direction"], float), code=np.asarray(b["code"], float)))
        e2 = np.degrees(np.arcsin(np.clip(b["direction"][2], -1, 1)))
        a2 = np.degrees(np.arctan2(b["direction"][1], b["direction"][0])) % 360
        log("  grid sun %d el %.1f az %.1f -> tile %d el %.1f az %.1f code %s (%d tiles use it)"
            % (k, el, az, b["tile"], e2, a2, np.round(b["code"], 1).tolist(), len(cand)))
        info.append(dict(el=round(float(e2), 1), az=round(float(a2), 1), grid_el=el, grid_az=az, code=np.round(b["code"], 1).tolist(),
                         tile=b["tile"], kept=True))
    text, extra = to_map([], keep, None, np.asarray(centre, float))
    return text[len(WS):] if text.startswith(WS) else text, extra, info


def owner_of(origins, tiles):
    """Tile index of each position (-1: outside every tile)."""
    own = np.full(len(origins), -1)
    for k, (a, b, _) in enumerate(tiles):
        m = (own < 0) & ((origins >= a) & (origins <= b)).all(1)
        own[m] = k
    return own


def solve_tiles(stock, lo, hi, *, slot, seed=1, outside="", suns=("", ""), ref_text="", leaf=12000, fit_frac=0.18,
                n_lux=6000, passes=2, rounds=4, sep=512.0, min_side=256.0, lam_ref_n=6000, margin=0.0, step=64.0, halo=256.0, find_suns=False, merge_deg=6.0, max_suns=3, weak_sun=0.25,
                sun_min_el=10.0, sun_max_code=500.0, sun_joint=False, grid_suns=False, log=print, **kw):
    """outside: fixed light entities outside the box (crop context); ref_text: reference lights that start the
    tiles inside the box. margin: candidates of a tile reach this far past the faces it shares with the box
    (crop mode: the crop's own margin, where crop.context leaves no lights); inner faces get one grid step.
    halo: a tile fits on its own luxels plus the neighbours' within this distance (clipped to the box), where
    the neighbours' lights are in its background. Without it a lamp at a tile edge is fitted on one side only,
    its spill into the neighbour is unconstrained, and the neighbour cannot take light away (2026-11-15:
    4 tiles of t1_fatal 0.685 vs 0.767 for one solve at the same density, worst at the inner faces).
    find_suns: instead of fixed suns, every tile of pass 0 may pick suns (solve as usual: sun_scan etc. from
    kw); merge_suns() turns them into at most max_suns global suns, which are fixed from pass 1 on.
    grid_suns: the suns of the stock lightgrid (gridsun.py) with its colour as the starting light, fixed in all
    passes, rescaled in the rounds; no tile searches suns (2026-11-15: tiles refining one grid sun within the
    cone split it in two on t1_fatal and dropped the low sun as weak). Returns the result bake, the fit luxel
    positions and per-pass details."""
    from tools.rend2.relight_probe.forward import Scene
    sc = Scene(stock, n_lux=0)
    P = sc.T["pos"].astype(np.float64)
    P = P[((P >= lo) & (P <= hi)).all(1)]
    tiles = kd_tiles(P, lo, hi, leaf, min_side)
    col = colours(tiles, sep)
    log("%s: %d luxels in box, %d tiles (luxels %s), %d colours" % (stock, len(P), len(tiles), [t[2] for t in tiles], max(col) + 1))
    # lights[k]: entity text per tile (reference at start), then solver dicts once the tile is solved
    lights = {k: [] for k in range(len(tiles))}
    ref = [e if e.endswith("\n") else e + "\n" for e in C.ENT.findall(ref_text)
           if '"classname" "light"' in e and '"_sun" "1"' not in e]
    if ref:
        org = np.array([[float(v) for v in re.search(r'"origin" "([^"]+)"', e).group(1).split()] for e in ref])
        for e, k in zip(ref, owner_of(org, tiles)):
            if k >= 0:
                lights[k].append(e)
    as_text = lambda ls: "".join(x if isinstance(x, str) else light_ent(x) for x in ls)
    state, info, work = {}, [], C.PROBE / "compile"
    found, sun_info = [], None
    name = C.name_of(stock)
    gs = None
    if grid_suns:
        # pass 0: every tile refines the grid suns within the cone (solve(grid_suns=True)); each grid sun then
        # takes the direction and code of the tile where it adds the most light (anchor_suns)
        from tools.rend2.relight_probe import gridsun
        gs = gridsun.find(stock)["suns"]
        log("  grid suns: %s" % [dict(el=round(gridsun.eldeg(s_["direction"])[0], 1), az=round(gridsun.eldeg(s_["direction"])[1], 1),
                                      rgb=s_["rgb"], clipped=s_["clipped"]) for s_ in gs])
        kw = dict(kw, grid_suns=True)
        find_suns = bool(gs)
    for ps in range(passes):
        if find_suns and ps == 1:
            suns = anchor_suns(found, gs, (lo + hi) / 2, kw.get("sun_cone", 6.0), log) if gs else                 merge_suns(found, (lo + hi) / 2, merge_deg, max_suns, weak_sun, log, sun_min_el, sun_max_code)
            sun_info = suns[2]
            suns = suns[:2]
        for c in range(max(col) + 1):
            mine = [k for k in range(len(tiles)) if col[k] == c]
            ctx = outside + suns[0] + "".join(as_text(lights[k]) for k in range(len(tiles)) if col[k] != c)
            t = time.time()
            bg = []
            for i, ed in ((0, floor_edit(stock, kw.get("ambient_additive", True))[0]), (1, None)):
                out, rc, _ = bake(stock, WS + ctx, "tilebg%d%s" % (i, slot), RAVEN_OPTS, slot=slot, extra_ents=suns[1], edit=ed)
                if rc != 0:
                    raise SystemExit("background bake failed (rc %d)" % rc)
                bg.append(str(out))
            tb = time.time() - t
            for k in mine:
                a, b, n = tiles[k]
                fa, fb = np.maximum(a - halo, lo), np.minimum(b + halo, hi)        # fit box: tile + halo
                nf = int(((P >= fa) & (P <= fb)).all(1).sum())
                nk = int(min(n_lux, max(200, round(fit_frac * nf))))
                glo = np.where(np.isclose(a, lo), margin, 0.0) + step
                ghi = np.where(np.isclose(b, hi), margin, 0.0) + step
                res = solve(stock, "free", n_lux=nk, seed=seed * 1000 + k, lam_ref_n=lam_ref_n, slot="%s_t%d" % (slot, k), log=lambda *_: None,
                            max_suns=max_suns if find_suns and ps == 0 else 0,
                            roi=dict(lo=fa.tolist(), hi=fb.tolist(), margin=0.0, bg_bsp=bg, cand_lo=(a - glo).tolist(),
                                     cand_hi=(b + ghi).tolist(), context=WS + ctx), **kw)
                lights[k] = res["lights"]
                if find_suns and ps == 0:
                    found += [dict(s_, tile=k, w=float(s_["g"].sum() * s_["code"].max())) for s_ in res["suns"]]
                state[k] = dict(T=res["T"], y=res["y"], floor=res["floor"])
                info.append(dict(pass_=ps, colour=c, tile=k, luxels=n, fit=len(res["T"]["pos"]), lights=len(res["lights"]),
                                 own_r2=round(res["own_r2"], 3)))
                log("  pass %d colour %d tile %d: %d/%d luxels, %d lights, own R2 %.3f (bg bakes %.0f s)"
                    % (ps, c, k, info[-1]["fit"], n, info[-1]["lights"], res["own_r2"], tb))
            for f in bg:
                os.remove(f)
    # rescale the union by compiler bakes, each light against its own tile's luxels (solve.run, multi-tile)
    ks = sorted(state)
    T = {key: np.concatenate([state[k]["T"][key] for k in ks]) for key in state[ks[0]]["T"]}
    y = np.concatenate([state[k]["y"] for k in ks])
    # The rescale needs what the tiles' lights add on top of the fixed lights. Each tile's own floor holds the
    # other tiles' lights as they were when it was solved, which the rounds then rescale, so it goes stale.
    # the floor leaves the suns out: they are rescaled in the rounds like the lamps
    out, rc, _ = bake(stock, WS + outside, "tilefloor%s" % slot, RAVEN_OPTS, slot=slot)
    if rc != 0:
        raise SystemExit("floor bake failed (rc %d)" % rc)
    floor = luxel_values(stock, out, T)
    os.remove(out)
    floor = np.where(np.isnan(floor), np.concatenate([state[k]["floor"] for k in ks]), floor)
    off = dict(zip(ks, np.cumsum([0] + [len(state[k]["y"]) for k in ks])[:-1]))
    union = [(k, l) for k in ks for l in lights[k]]
    for k, l in union:                        # response over the union rows: zero outside its own tile
        g = np.zeros(len(y))
        g[off[k]:off[k] + len(l["g"])] = l["g"]
        l["g"] = g
    yy = np.maximum(y - floor, 0.0)
    # Suns: the tiles fit their intensity on few luxels (academy3: 115 where one crop solve took 190, window
    # patches lost). Each sun's share per luxel comes from the compiler (round-0 bake minus a bake without it)
    # and its light value is rescaled like a lamp's.
    sun_ents = [e if e.endswith("\n") else e + "\n" for e in C.ENT.findall(suns[0])]
    sun_scale, contrib = [1.0] * len(sun_ents), []

    def sun_text(skip=-1):
        return "".join(re.sub(r'"light" "([^"]+)"', lambda m_: '"light" "%.3f"' % (float(m_.group(1)) * s_), e)
                       for k_, (e, s_) in enumerate(zip(sun_ents, sun_scale)) if k_ != skip)
    best, history = None, []
    for it in range(rounds + 1):
        text = WS + outside + sun_text() + "".join(light_ent(l) for _, l in union)
        out, rc, _ = bake(stock, text, "tile%s_r%d" % (slot, it), RAVEN_OPTS, slot=slot, extra_ents=suns[1])
        if rc != 0:
            raise SystemExit("round bake failed (rc %d)" % rc)
        v = luxel_values(stock, out, T)
        ok = ~np.isnan(v).any(1)
        err = float(((v[ok] - y[ok]) ** 2).mean())
        history.append(round(err, 1))
        if best is None or err < best[0]:
            if best is not None:
                os.remove(best[2])
            best = (err, text, str(out), [l["rgb"].copy() for _, l in union])
        else:
            os.remove(out)
        log("  round %d: fit mse %.1f%s" % (it, err, ", sun scale %s" % [round(x, 2) for x in sun_scale] if sun_ents else ""))
        if it == rounds:
            break
        if it == 0:
            for k_ in range(len(sun_ents)):
                o_, rc_, _ = bake(stock, WS + outside + sun_text(k_) + "".join(light_ent(l) for _, l in union), "tilesun%s_%d" % (slot, k_),
                                  RAVEN_OPTS, slot=slot, extra_ents=suns[1])
                if rc_ != 0:
                    raise SystemExit("sun share bake failed (rc %d)" % rc_)
                vk = luxel_values(stock, o_, T)
                os.remove(o_)
                contrib.append(np.nan_to_num(np.maximum(v - vk, 0.0)))
        vv = np.maximum(v - floor, 0.0)
        use = ok & (y.max(1) < 250) & (v.max(1) < 250)
        for k_ in range(len(sun_ents)) if it > 0 else ():
            w = contrib[k_][use] * sun_scale[k_]
            num, den = (w * yy[use]).sum(0), (w * vv[use]).sum(0)
            ch = int(np.argmax(w.sum(0)))
            if den[ch] > 1e-6:
                sun_scale[k_] *= float(np.clip(num[ch] / den[ch], 0.5, 2.0))
        if it == 0:
            if sun_joint and sun_ents:
                # one joint non-negative fit of each sun's scale and a common lamp gain: the compiler is linear in
                # the intensities below the clip, so the round-0 shares predict any mix. A ratio step of at most
                # 2x per round left duel6's false suns at 0.12 after 4 rounds; a sun fitted to ~0 is removed.
                from tools.rend2.relight_probe.fixtures import nnls_cd
                lamp = np.maximum(vv - sum(contrib), 0.0)
                A = np.stack([cb[use].ravel() for cb in contrib] + [lamp[use].ravel()], 1)
                x = nnls_cd(A, yy[use].ravel(), iters=2000)
                gain = float(x[-1])
                for k_ in range(len(sun_ents)):
                    sun_scale[k_] *= float(min(x[k_], 4.0))
                live = [k_ for k_ in range(len(sun_ents)) if sun_scale[k_] >= 0.05]   # light 0 / 0.0001 hangs q3map2
                if len(live) < len(sun_ents):
                    log("  joint fit removes suns %s (scales %s)" % ([k_ for k_ in range(len(sun_ents)) if k_ not in live],
                                                                    [round(s_, 3) for s_ in sun_scale]))
                sun_ents, sun_scale, contrib = [sun_ents[k_] for k_ in live], [sun_scale[k_] for k_ in live], [contrib[k_] for k_ in live]
                log("  joint fit: lamp gain %.3f, sun scale %s" % (gain, [round(s_, 3) for s_ in sun_scale]))
            else:
                gain = (yy[use] * vv[use]).sum() / max((vv[use] ** 2).sum(), 1e-9)
            for _, l in union:
                l["rgb"] = l["rgb"] * gain
            continue
        for _, l in union:
            w = l["g"][use, None] * l["rgb"][None]
            num, den = (w * yy[use]).sum(0), (w * vv[use]).sum(0)
            l["rgb"] = l["rgb"] * np.clip(np.where(den > 1e-6, num / np.maximum(den, 1e-6), 1.0), 0.5, 2.0)
    for f in work.glob("state_*%s_t*.npz" % slot):
        f.unlink()
    for f in C.PROBE.glob("state_*%s_t*.npz" % slot):
        f.unlink()
    for f in (C.PROBE / "scratch").glob("s3_%s*" % name):
        f.unlink()
    for d in ("oracle_%s%s" % (name, slot), "gdsun_%s%s" % (name, slot)):
        C.safe_rmtree(work / d)
    return dict(bsp=best[2], text=best[1], fit_pos=T["pos"], tiles=len(tiles), colours=max(col) + 1,
                suns=sun_info, sun_scale=[round(x, 3) for x in sun_scale],
                lights=len(union), fit_mse_by_round=history, passes=info)


def run_crop(cid, seed, label, suns_path, **kw):
    c = C.crops()[cid]
    lock = C.OUT / ("%s.lock" % C.name_of(c["stock"]))
    fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    try:
        ref_text, ref_bsp = C.frozen_reference(c)
        lo, hi = np.array(c["lo"], float), np.array(c["hi"], float)
        # outside the crop box: the reference as crop.py uses it; the margin is empty and the tiles at the
        # crop's faces may place lights there, as a single crop solve does
        outside, _ = C.context(c, ref_text)
        t = time.time()
        row = solve_tiles(c["stock"], lo, hi, slot="_tile_%s_s%d%s" % (cid, seed, label), seed=seed, outside=outside,
                          suns=fixed_suns(suns_path), ref_text=ref_text, margin=c["margin"], log=lambda *a: print(*a, flush=True), **kw)
        a, A = C.box_luxels(c["stock"], lo, hi)
        fit = {tuple(p) for p in np.round(np.asarray(row.pop("fit_pos"), np.float64), 2)}
        m = np.array([tuple(p) not in fit for p in np.round(A["pos"].astype(np.float64), 2)])
        A = {k: v[m] for k, v in A.items()}
        name = "%s_s%d%s" % (cid, seed, label)
        (C.OUT / (name + ".map")).write_text(row.pop("text"))
        res = dict(id=cid, stock=c["stock"], seed=seed, label=label, n_lux=kw.get("n_lux"), params=dict(kw, suns=suns_path, tiled=True),
                   seconds=round(time.time() - t), crop=C.score(a, A, row["bsp"]), reference=C.score(a, A, ref_bsp), solver=row)
        (C.OUT / (name + ".json")).write_text(json.dumps(res, indent=1, default=str))
        print(json.dumps({k: res[k] for k in ("id", "seed", "seconds", "crop", "reference")}), flush=True)
        return res
    finally:
        lock.unlink()


if __name__ == "__main__":
    if sys.argv[1] == "crop":
        kw = json.loads(sys.argv[6]) if len(sys.argv) > 6 else {}
        run_crop(sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5], **kw)
