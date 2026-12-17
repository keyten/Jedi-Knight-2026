"""Compare a recompiled BSP's style-0 lightmap with the stock one at matching luxels."""
import json
import sys

import numpy as np

from tools.rend2.relight_probe.bspdata import Bsp, ROOT

Y = np.array([0.3, 0.59, 0.11])


def match(A, B, radius=4.0):
    """For each luxel of A, the nearest luxel of B within radius with a similar normal (or -1).

    Vectorised form of match_reference (same result: the smallest distance, ties to the first candidate
    in the reference's visiting order, 27 neighbour cells in x, y, z order, B indices ascending)."""
    cell = radius
    pa, pb = np.asarray(A["pos"]), np.asarray(B["pos"])
    na, nb = np.asarray(A["nrm"]), np.asarray(B["nrm"])
    out = np.full(len(pa), -1)
    if not len(pa) or not len(pb):
        return out
    off = 1 << 20

    def pack(k):
        return ((k[:, 0] + off) << 42) | ((k[:, 1] + off) << 21) | (k[:, 2] + off)
    kb = pack(np.floor(pb / cell).astype(np.int64))
    order = np.argsort(kb, kind="stable")              # within one cell: B indices ascending, as in the table
    skb = kb[order]
    ka = np.floor(pa / cell).astype(np.int64)
    offs = [(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)]
    ia_l, jb_l, rk_l = [], [], []
    for r, o in enumerate(offs):
        q = pack(ka + np.array(o, np.int64))
        lo, hi = np.searchsorted(skb, q, "left"), np.searchsorted(skb, q, "right")
        n = hi - lo
        if not n.sum():
            continue
        ia = np.repeat(np.arange(len(pa)), n)
        pos = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n) + np.repeat(lo, n)
        ia_l.append(ia)
        jb_l.append(order[pos])
        rk_l.append(r * len(pb) + pos)                 # visiting order: offset first, then table order
    if not ia_l:
        return out
    ia, jb, rk = np.concatenate(ia_l), np.concatenate(jb_l), np.concatenate(rk_l)
    d = ((pa[ia] - pb[jb]) ** 2).sum(1)
    ok = (d < radius * radius) & (np.einsum("ij,ij->i", na[ia], nb[jb]) > 0.9)
    ia, jb, rk, d = ia[ok], jb[ok], rk[ok], d[ok]
    s = np.lexsort((rk, d, ia))
    first = np.ones(len(s), bool)
    first[1:] = ia[s][1:] != ia[s][:-1]
    out[ia[s][first]] = jb[s][first]
    return out


def match_reference(A, B, radius=4.0):
    """For each luxel of A, the nearest luxel of B within radius with a similar normal (or -1)."""
    cell = radius
    keys = np.floor(B["pos"] / cell).astype(np.int64)
    table = {}
    for i, k in enumerate(map(tuple, keys)):
        table.setdefault(k, []).append(i)
    ka = np.floor(A["pos"] / cell).astype(np.int64)
    out = np.full(len(A["pos"]), -1)
    offs = [(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)]
    for i, k in enumerate(map(tuple, ka)):
        best, bd = -1, radius * radius
        for o in offs:
            for j in table.get((k[0] + o[0], k[1] + o[1], k[2] + o[2]), ()):
                d = ((A["pos"][i] - B["pos"][j]) ** 2).sum()
                if d < bd and A["nrm"][i] @ B["nrm"][j] > 0.9:
                    best, bd = j, d
        out[i] = best
    return out


def baked_values(A, a, b, TB=None):
    """Colours of baked BSP b at the luxels A of BSP a; NaN where there is no counterpart.

    Luxels are matched by position. q3map2 stores a lightmap of one colour as a single luxel, so a surface
    lit uniformly (or not at all) has no luxels to match. When b is a bake on the same surfaces as a,
    such a surface is recognised by its lightmap UVs collapsing to one point, and its one colour is used.
    """
    if TB is None:
        TB = b.texels(slots=(0,))
        TB = {k: v[TB["style"] == 0] for k, v in TB.items()}
    j = match(A, TB)
    out = np.where((j >= 0)[:, None], TB["rgb"][np.maximum(j, 0)].astype(np.float64), np.nan)
    same = len(a.surfs) == len(b.surfs) and np.array_equal(a.surfs["type"], b.surfs["type"]) and np.array_equal(a.surfs["nv"], b.surfs["nv"])
    if same:
        miss = np.flatnonzero(j < 0)
        for sidx in np.unique(A["surf"][miss]):
            surf = b.surfs[sidx]
            page = int(surf["lmnum"][0])
            if page < 0 or page >= len(b.pages) or surf["nv"] <= 0:
                continue
            uv = b.verts["lm"][surf["fv"]:surf["fv"] + surf["nv"], 0, :] * 128.0
            if np.ptp(uv, axis=0).max() <= 1.0:
                px, py = np.clip(np.floor(uv.mean(0)).astype(int), 0, 127)
                out[miss[A["surf"][miss] == sidx]] = b.pages[page][py, px]
    return out


def compare(stock, bsp_path, n=20000, seed=0):
    a = Bsp(stock)
    b = Bsp(stock, path=bsp_path)
    TA, TB = a.texels(slots=(0,)), b.texels(slots=(0,))
    rng = np.random.default_rng(seed)
    ia = np.flatnonzero(TA["style"] == 0)
    ia = rng.choice(ia, min(n, len(ia)), replace=False)
    A = {k: v[ia] for k, v in TA.items()}
    mb = TB["style"] == 0
    B = {k: v[mb] for k, v in TB.items()}
    vb = baked_values(A, a, b, B)
    ok = ~np.isnan(vb).any(1)
    sa, sb = A["rgb"][ok], vb[ok].astype(np.float32)
    unsat = (sa.max(1) < 250) & (sb.max(1) < 250)
    la, lb = sa[unsat] @ Y, sb[unsat] @ Y
    gain = (la * lb).sum() / (lb * lb).sum()
    r2_raw = 1 - ((la - lb) ** 2).sum() / ((la - la.mean()) ** 2).sum()
    r2_gain = 1 - ((la - gain * lb) ** 2).sum() / ((la - la.mean()) ** 2).sum()
    rel = np.abs(la - lb) / np.maximum(la, 8)
    chroma_a = sa[unsat] / np.maximum(sa[unsat].sum(1, keepdims=True), 1)
    chroma_b = sb[unsat] / np.maximum(sb[unsat].sum(1, keepdims=True), 1)
    res = dict(stock=stock, bsp=str(bsp_path), sampled=int(len(ia)), matched=float(ok.mean()), compared=int(unsat.sum()),
               mean_stock=float(la.mean()), mean_recompiled=float(lb.mean()),
               corr=float(np.corrcoef(la, lb)[0, 1]), r2_raw=float(r2_raw), gain=float(gain), r2_after_gain=float(r2_gain),
               abs_err_median=float(np.median(np.abs(la - lb))), abs_err_p90=float(np.percentile(np.abs(la - lb), 90)),
               rel_err_median=float(np.median(rel)), within_8_codes=float((np.abs(la - lb) <= 8).mean()),
               chroma_err_median=float(np.median(np.abs(chroma_a - chroma_b).sum(1))),
               stock_floor_p5=float(np.percentile(la, 5)), recompiled_floor_p5=float(np.percentile(lb, 5)))
    np.save(ROOT / "build" / "relight-probe" / ("cmp_%s.npy" % stock.replace("/", "_")),
            np.concatenate([A["pos"][ok][unsat], sa[unsat], sb[unsat]], 1).astype(np.float32))
    return res


if __name__ == "__main__":
    r = compare(sys.argv[1], sys.argv[2])
    print(json.dumps(r, indent=1))
