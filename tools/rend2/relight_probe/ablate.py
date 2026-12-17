"""How exact must a light list be? Degrade the Raven lights and re-bake on the stock BSP.

Variants: merge point lights that share a grid cell of size R (energy-weighted centroid,
summed colour*intensity), and jitter every light origin by a fixed distance.
The score is the usual stock-vs-bake lightmap comparison.
"""
import json
import sys

import numpy as np

from tools.rend2.relight_probe.bspdata import ROOT
from tools.rend2.relight_probe.compare import compare
from tools.rend2.relight_probe.oracle import bake, stock_opts, PAIRS
from tools.rend2.relight_probe.sources import parse_map, SRC, num, vec


def to_text(lights):
    return '{\n"classname" "worldspawn"\n}\n' + "".join(
        "{\n" + "".join('"%s" "%s"\n' % kv for kv in e.items()) + "}\n" for e in lights)


def merge(lights, r):
    keep, cells = [], {}
    for e in lights:
        plain = not ("target" in e or e.get("_sun") or "style" in e or "targetname" in e or "radius" in e)
        if not plain or "origin" not in e:
            keep.append(e)
            continue
        o = vec(e["origin"])
        cells.setdefault(tuple(np.floor(o / r).astype(int)), []).append(e)
    for group in cells.values():
        i = np.array([num(e.get("light"), 300) for e in group])
        c = np.array([vec(e.get("_color", "1 1 1"), np.ones(3)) for e in group])
        o = np.array([vec(e["origin"]) for e in group])
        rgb = (c * i[:, None]).sum(0)
        m = max(rgb.max(), 1e-6)
        pos = (o * i[:, None]).sum(0) / max(i.sum(), 1e-6)
        e = {k: v for k, v in group[int(i.argmax())].items() if k not in ("origin", "light", "_color")}
        e.update(origin="%.1f %.1f %.1f" % tuple(pos), light="%.1f" % m, _color="%.4f %.4f %.4f" % tuple(rgb / m))
        keep.append(e)
    return keep


def jitter(lights, d, seed=0):
    rng = np.random.default_rng(seed)
    out = []
    for e in lights:
        e = dict(e)
        if "origin" in e and not e.get("_sun"):
            v = rng.normal(size=3)
            e["origin"] = "%.1f %.1f %.1f" % tuple(vec(e["origin"]) + d * v / np.linalg.norm(v))
        out.append(e)
    return out


if __name__ == "__main__":
    stock = sys.argv[1]
    lights = [e for e in parse_map(SRC / PAIRS[stock]) if e.get("classname", "").lower().startswith("light")]
    variants = [("truth", lights)] + [("merge%d" % r, merge(lights, r)) for r in (96, 192, 384)] + \
               [("jitter%d" % d, jitter(lights, d)) for d in (16, 48)]
    rows = []
    for tag, ls in variants:
        out, rc, dt = bake(stock, to_text(ls), "abl_" + tag, stock_opts(stock))
        r = compare(stock, out, n=12000)
        row = dict(stock=stock, variant=tag, lights=len(ls), rc=rc, corr=round(r["corr"], 3), r2=round(r["r2_raw"], 3),
                   gain=round(r["gain"], 3), within8=round(r["within_8_codes"], 3))
        print(json.dumps(row), flush=True)
        rows.append(row)
    p = ROOT / "build/relight-probe/ablate.json"
    old = json.loads(p.read_text()) if p.exists() else []
    p.write_text(json.dumps([o for o in old if o["stock"] != stock] + rows, indent=1))
