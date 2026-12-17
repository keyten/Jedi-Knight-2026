"""Controls for the stock-BSP bake: empty light list, repeatability, lightgrid agreement.

empty  - no light entities: what shader lights, sky and _minlight alone give.
repeat - the same true-light bake twice: run-to-run variation.
grid   - stock lightgrid vs the lightgrid of the true-light bake (data no lightmap fit sees).
"""
import json
import sys

import numpy as np

from tools.rend2.relight_probe.bspdata import Bsp, ROOT, archive_view, read_member
from tools.rend2.relight_probe.compare import compare
from tools.rend2.relight_probe.oracle import bake, lights_only_map, stock_opts, PAIRS
from tools.rend2.relight_probe.sources import parse_map, SRC
from tools.rend2.stock_lights.extract import bsp_lumps

Y = np.array([0.3, 0.59, 0.11])
GRID = np.dtype([("amb", "u1", (4, 3)), ("dir", "u1", (4, 3)), ("styles", "u1", 4), ("ll", "u1", 2)])


def grid_points(data):
    """Per grid point: ambient and directed luminance of style 0, and the light direction."""
    L = bsp_lumps(data)
    g = np.frombuffer(bytes(L[15]), dtype=GRID)
    arr = np.frombuffer(bytes(L[17]), dtype="<u2")
    rec = g[arr]
    s0 = rec["styles"][:, 0] == 0
    amb = np.where(s0, rec["amb"][:, 0].astype(float) @ Y, 0.0)
    dr = np.where(s0, rec["dir"][:, 0].astype(float) @ Y, 0.0)
    lat = rec["ll"][:, 1].astype(float) * (2 * np.pi / 255)
    lng = rec["ll"][:, 0].astype(float) * (2 * np.pi / 255)
    d = np.stack([np.cos(lat) * np.sin(lng), np.sin(lat) * np.sin(lng), np.cos(lng)], 1)
    return amb, dr, d


def grid_compare(stock, bsp_path):
    files = archive_view()
    a = grid_points(read_member(files, "maps/%s.bsp" % stock))
    b = grid_points(open(bsp_path, "rb").read())
    if len(a[0]) != len(b[0]):
        return dict(grid="layout differs", stock_points=len(a[0]), bake_points=len(b[0]))
    ok = (a[0] + a[1] > 0) & (b[0] + b[1] > 0)
    ta, tb = (a[0] + a[1])[ok], (b[0] + b[1])[ok]
    lit = ok & (a[1] > 16) & (b[1] > 16)
    cosang = np.einsum("ij,ij->i", a[2][lit], b[2][lit])
    return dict(grid_points=int(ok.sum()), grid_corr_total=round(float(np.corrcoef(ta, tb)[0, 1]), 3),
                grid_corr_directed=round(float(np.corrcoef(a[1][ok], b[1][ok])[0, 1]), 3),
                grid_dir_median_deg=round(float(np.degrees(np.arccos(np.clip(np.median(cosang), -1, 1)))), 1),
                grid_dir_within_30deg=round(float((cosang > np.cos(np.radians(30))).mean()), 3))


if __name__ == "__main__":
    mode, maps = sys.argv[1], sys.argv[2:]
    rows = []
    for stock in maps:
        ents = parse_map(SRC / PAIRS[stock])
        text, n = lights_only_map(ents)
        if mode == "empty":
            out, rc, dt = bake(stock, '{\n"classname" "worldspawn"\n}\n', "empty", stock_opts(stock))
            r = compare(stock, out, n=12000)
            row = dict(stock=stock, mode=mode, rc=rc, corr=round(r["corr"], 3), r2=round(r["r2_raw"], 3),
                       within8=round(r["within_8_codes"], 3), mean_stock=round(r["mean_stock"], 1), mean_bake=round(r["mean_recompiled"], 1))
        elif mode == "repeat":
            cs = []
            for k in range(2):
                out, rc, dt = bake(stock, text, "repeat%d" % k, stock_opts(stock))
                cs.append(round(compare(stock, out, n=12000)["corr"], 4))
            row = dict(stock=stock, mode=mode, corr_runs=cs)
        else:
            row = dict(stock=stock, mode=mode, **grid_compare(stock, ROOT / ("build/relight-probe/compile/%s_oracle_truth.bsp" % stock.replace("/", "_"))))
        print(json.dumps(row), flush=True)
        rows.append(row)
    p = ROOT / "build/relight-probe/controls.json"
    old = json.loads(p.read_text()) if p.exists() else []
    p.write_text(json.dumps([o for o in old if not (o["mode"] == mode and o["stock"] in maps)] + rows, indent=1))
