"""Split stock-vs-recompile lightmap error by sky and sun exposure."""
import json
import sys

import numpy as np

from tools.rend2.relight_probe.bspdata import Bsp, SURF_SKY
from tools.rend2.relight_probe.compare import match
from tools.rend2.relight_probe.fixtures import sky_terms
from tools.rend2.relight_probe.sources import parse_map, SRC, vec

Y = np.array([0.3, 0.59, 0.11])
SAMPLE = {"mp/ffa5": "mp/ffa5_sample.map", "mp/siege_hoth": "mp/siege_hoth_sample.map",
          "t2_rancor": "t2_rancor_sample.map", "t1_rail": "t1_rail_sample.map", "mp/duel8": "mp/duel8_sample.map",
          "kor1": "kor1_sample.map", "mp/ctf4": "mp/ctf4_sample.map", "t3_rift": "t3_rift_sample.map"}


def suns(ents):
    names = {e.get("targetname"): e for e in ents if "targetname" in e}
    out = []
    for e in ents:
        if e.get("classname") == "light" and e.get("_sun") == "1" and e.get("target") in names:
            d = vec(names[e["target"]]["origin"]) - vec(e["origin"])
            out.append(dict(direction=-d / np.linalg.norm(d), light=e.get("light"), color=e.get("_color")))
    return out


def stats(a, b):
    if len(a) < 30:
        return None
    g = (a * b).sum() / max((b * b).sum(), 1e-9)
    return dict(n=int(len(a)), stock=round(float(a.mean()), 1), recompiled=round(float(b.mean()), 1),
                corr=round(float(np.corrcoef(a, b)[0, 1]), 3), gain=round(float(g), 3),
                within8=round(float((np.abs(a - b) <= 8).mean()), 3))


def run(stock, bsp, n=8000):
    a, b = Bsp(stock), Bsp(stock, path=bsp)
    TA, TB = a.texels(slots=(0,)), b.texels(slots=(0,))
    rng = np.random.default_rng(0)
    ia = np.flatnonzero(TA["style"] == 0)
    ia = rng.choice(ia, min(n, len(ia)), replace=False)
    A = {k: v[ia] for k, v in TA.items()}
    mb = TB["style"] == 0
    B = {k: v[mb] for k, v in TB.items()}
    j = match(A, B)
    ok = (j >= 0)
    ok[ok] &= (A["rgb"][ok].max(1) < 250) & (B["rgb"][j[ok]].max(1) < 250)
    A = {k: v[ok] for k, v in A.items()}
    la, lb = A["rgb"] @ Y, B["rgb"][j[ok]] @ Y
    tris = a.occluder_triangles()
    sky_set = set()
    for s in range(a.world_first, a.world_first + a.world_surface_count):
        if a.shader_sflags[a.surfs[s]["shader"]] & SURF_SKY:
            idx = a.surface_triangles(s)
            if idx is not None:
                sky_set |= {t.tobytes() for t in a.verts["xyz"][idx].astype(np.float32)}
    nosky = tris[np.array([t.tobytes() not in sky_set for t in tris])]
    sl = suns(parse_map(SRC / SAMPLE[stock]))
    sky, _ = sky_terms(a, A, nosky, None)
    sunv = np.zeros(len(la))
    if sl:
        _, sunv = sky_terms(a, A, nosky, dict(direction=sl[0]["direction"]), nray=1)
    res = dict(stock=stock, suns=[dict(light=s["light"], color=s["color"], dir=s["direction"].round(3).tolist()) for s in sl],
               all=stats(la, lb), indoor=stats(la[sky == 0], lb[sky == 0]), sky_visible=stats(la[sky > 0], lb[sky > 0]),
               sunlit=stats(la[sunv > 0], lb[sunv > 0]), shaded_outdoor=stats(la[(sky > 0) & (sunv == 0)], lb[(sky > 0) & (sunv == 0)]))
    # how does the stock-minus-recompile residual depend on sun and sky exposure?
    X = np.stack([lb, sunv, sky, np.ones(len(lb))], 1)
    coef, *_ = np.linalg.lstsq(X, la, rcond=None)
    pred = X @ coef
    res["fit_stock_from_recompile_sun_sky"] = dict(coef=dict(zip(["recompiled", "sun_cos_vis", "sky_fraction", "const"], np.round(coef, 3).tolist())),
                                                     r2=round(float(1 - ((la - pred) ** 2).sum() / ((la - la.mean()) ** 2).sum()), 3))
    return res


if __name__ == "__main__":
    for stock in sys.argv[1:]:
        bsp = "build/relight-probe/compile/%s_%s.bsp" % (stock.replace("/", "_"), sys.argv[0] and "default")
        print(json.dumps(run(stock, bsp)), flush=True)
