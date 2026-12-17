"""Forward-model parity: forward.py against the compiler, on the true Raven lights.

Point and spot subsets are baked with -area 0 -sky 0 and without the worldspawn floor, so the baked
lightmap holds nothing but those lights. The model is evaluated on the baked BSP's own luxels,
which removes any position mismatch. The sun subset keeps the sky and is compared above an empty bake
on the stock luxels.

usage: parity.py [-nosolid] [-reuse] [-patch] [-filter] [-nofiltermodel] map...
-filter: bake with -filter and apply the lightmap filter in the model (-nofiltermodel: bake only)
-patch: bake with -patchshadows and let patches cast shadows in the model too
"""
import json
import sys

import numpy as np

from tools.rend2.relight_probe.bspdata import Bsp, ROOT
from tools.rend2.relight_probe.compare import baked_values
from tools.rend2.relight_probe.forward import Scene, parse_lights, responses, total
from tools.rend2.relight_probe.oracle import bake, lights_only_map, strip_minlight, OPTS, PAIRS
from tools.rend2.relight_probe.sources import parse_map, SRC

EMPTY = '{\n"classname" "worldspawn"\n}\n'


def stats(P, v):
    """R2 of the model against baked codes on unsaturated luxels where either side is lit; k is the best gain."""
    ok = ~np.isnan(v).any(1) & (v.max(1) < 250) & (P.max(1) < 250) & ((v.max(1) > 2) | (P.max(1) > 2))
    p, q = P[ok].ravel(), v[ok].ravel()
    if not len(p):
        return dict(luxels=0)
    k = float((p * q).sum() / max((p * p).sum(), 1e-9))
    ref = max(float((q ** 2).sum()), 1e-9)
    both = (v[ok].max(1) > 2) & (P[ok].max(1) > 2)
    return dict(luxels=int(ok.sum()), corr=round(float(np.corrcoef(p, q)[0, 1]), 3), gain=round(k, 3),
                r2=round(1 - float(((q - p) ** 2).sum()) / ref, 3), r2_at_gain=round(1 - float(((q - k * p) ** 2).sum()) / ref, 3),
                model_only=round(float(((P[ok].max(1) > 2) & (v[ok].max(1) <= 2)).mean()), 3),
                bake_only=round(float(((v[ok].max(1) > 2) & (P[ok].max(1) <= 2)).mean()), 3), both=round(float(both.mean()), 3))


def run(stock, solid=True, n_lux=20000, rebake=True, patch=False, filt=False, filt_model=True):
    opts = list(OPTS.get(stock, ()))
    opt_scale = float(opts[opts.index("-scale") + 1]) if "-scale" in opts else 1.0
    opts = [o for o in opts if o not in ("-bounce", "1", "2", "-filter")] if "-bounce" in opts or "-filter" in opts else opts
    ents = [e for e in parse_map(SRC / PAIRS[stock]) if e.get("classname", "").lower() == "light" and "origin" in e and "style" not in e]
    base = Scene(stock, n_lux=n_lux)
    sfx = ("_p" if patch else "") + ("_f" if filt else "")
    opts = opts + (["-patchshadows"] if patch else []) + (["-filter"] if filt else [])
    lights = parse_lights(ents, base.targets, opt_scale)
    rows = []
    for key in ("point", "spot"):
        ls = [L for L in lights if L["kind"] == key]
        if not ls:
            continue
        out, rc = ROOT / ("build/relight-probe/compile/%s_oracle_par_%s%s.bsp" % (stock.replace("/", "_"), key, sfx)), 0
        if rebake or not out.exists():
            out, rc, dt = bake(stock, lights_only_map([L["ent"] for L in ls])[0], "par_" + key + sfx, opts + ["-area", "0", "-sky", "0"],
                               slot="_par", edit=strip_minlight)
        sc = Scene(stock, n_lux=n_lux, luxel_bsp=out, patch_shadows=patch, lm_filter=filt and filt_model)
        ls = sc.nudge(ls)
        P = total(sc, ls, responses(sc, ls, "par_%s_%s" % (sc.tag, key), solid=solid))
        row = dict(stock=stock, subset=key, solid=solid, patch=patch, filter=filt, filter_model=filt and filt_model, lights=len(ls),
                   nudged=sc.nudged, dropped=sc.dropped, rc=rc,
                   **stats(P, sc.T["rgb"].astype(np.float64)))
        print(json.dumps(row), flush=True)
        rows.append(row)
    ls = [L for L in lights if L["kind"] == "sun"]
    if ls:
        # suns need the sky, so the background stays: compare above an empty bake, on the sun bake's own luxels
        o = opts + ["-area", "0"]
        name = stock.replace("/", "_")
        out0 = ROOT / ("build/relight-probe/compile/%s_oracle_par_sun0%s.bsp" % (name, sfx))
        out, rc = ROOT / ("build/relight-probe/compile/%s_oracle_par_sun%s.bsp" % (name, sfx)), 0
        if rebake or not out.exists() or not out0.exists():
            out0, rc, _ = bake(stock, EMPTY, "par_sun0" + sfx, o, slot="_par", edit=strip_minlight)
            out, rc, _ = bake(stock, lights_only_map([L["ent"] for L in ls])[0], "par_sun" + sfx, o, slot="_par", edit=strip_minlight)
        sc = Scene(stock, n_lux=n_lux, luxel_bsp=out, patch_shadows=patch, lm_filter=filt and filt_model)
        v0 = baked_values(sc.T, Bsp(stock, sc.files, path=out), Bsp(stock, sc.files, path=out0))
        v = sc.T["rgb"].astype(np.float64) - v0
        P = total(sc, ls, responses(sc, ls, "par_%s_sun" % sc.tag))
        row = dict(stock=stock, subset="sun", solid=solid, patch=patch, filter=filt, filter_model=filt and filt_model, lights=len(ls), rc=rc,
                   **stats(P, v))
        print(json.dumps(row), flush=True)
        rows.append(row)
    return rows


if __name__ == "__main__":
    args = sys.argv[1:]
    solid = "-nosolid" not in args
    maps = [a for a in args if not a.startswith("-")]
    rows = []
    for stock in maps:
        rows += run(stock, solid, rebake="-reuse" not in args, patch="-patch" in args, filt="-filter" in args,
                    filt_model="-nofiltermodel" not in args)
    p = ROOT / "build/relight-probe/parity.json"
    old = json.loads(p.read_text()) if p.exists() else []
    done = {(r["stock"], r["subset"]) for r in rows}
    old = [o for o in old if not ((o["stock"], o["subset"]) in done and o.get("solid", None) == solid and o.get("patch", False) == ("-patch" in args)
                                   and o.get("filter", False) == ("-filter" in args)
                                   and o.get("filter_model", False) == ("-filter" in args and "-nofiltermodel" not in args))]
    p.write_text(json.dumps(old + rows, indent=1))
