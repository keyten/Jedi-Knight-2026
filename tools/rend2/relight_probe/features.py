"""Blind features of stock maps (from the BSP and its lightmap only, no sources, no solver output).

usage: PYTHONPATH=. python -m tools.rend2.relight_probe.features map...   -> build/relight-probe/features/<map>.json
Used to define map classes for the heuristics table (docs/rend2-relighting/heuristics.md).
"""
import json
import sys
import time
from pathlib import Path

import numpy as np

from tools.rend2.relight_probe.bspdata import Bsp, ROOT, archive_view, SURF_SKY
from tools.rend2.relight_probe.solve import spot_targets, flare_points

OUT = ROOT / "build/relight-probe/features"
Y = np.array([0.3, 0.59, 0.11])


def tri_area(xyz, idx):
    a, b, c = xyz[idx[:, 0]], xyz[idx[:, 1]], xyz[idx[:, 2]]
    return 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1).sum()


def features(stock, files):
    t = time.time()
    b = Bsp(stock, files=files)
    xyz = b.verts["xyz"].astype(np.float64)
    sky_area = world_area = 0.0
    surflight = glow = 0
    for s in range(b.world_first, b.world_first + b.world_surface_count):
        idx = b.surface_triangles(s)
        if idx is None:
            continue
        si = b.surfs[s]["shader"]
        a = tri_area(xyz, idx)
        if b.shader_sflags[si] & SURF_SKY:
            sky_area += a
        else:
            world_area += a
            surflight += b.shader_surfacelight(si) > 0
            glow += b.shader_glow(si)
    T = b.texels(slots=(0,))
    rgb = T["rgb"].astype(np.float64)
    lum = rgb @ Y
    lit = lum > 30
    mx, mn = rgb.max(1), rgb.min(1)
    chroma = np.where(mx > 1, (mx - mn) / np.maximum(mx, 1), 0.0)
    lo, hi = np.percentile(T["pos"], 1, 0), np.percentile(T["pos"], 99, 0)
    sun = b.shader_sun()
    styles = int((b.surfs["lmstyles"][:, 1:] != 255).any(1).sum())
    tg = spot_targets(b)
    fl = flare_points(b)
    return dict(
        stock=stock, mp=stock.startswith("mp/"), seconds=round(time.time() - t, 1),
        luxels=int(len(lum)), extent=[round(float(v)) for v in hi - lo],
        volume_k=round(float(np.prod(np.maximum(hi - lo, 1))) / 1e9, 2),
        sky_frac=round(sky_area / max(sky_area + world_area, 1), 3), shader_sun=sun is not None,
        shader_sun_int=None if sun is None else sun["intensity"],
        lum_median=round(float(np.median(lum)), 1), lum_p10=round(float(np.percentile(lum, 10)), 1),
        lum_p90=round(float(np.percentile(lum, 90)), 1),
        lum_cv=round(float(lum.std() / max(lum.mean(), 1)), 3),
        flat=round(float(np.mean(np.abs(lum - np.median(lum)) < 8)), 3),     # share within 8 codes of the median
        sat=round(float(np.mean(mx >= 250)), 4),
        dark=round(float(np.mean(lum < 15)), 3),
        chroma_lit=round(float(np.median(chroma[lit])) if lit.any() else 0.0, 3),
        colored=round(float(np.mean(chroma[lit] > 0.35)) if lit.any() else 0.0, 3),
        surflight_surfs=int(surflight), glow_surfs=int(glow), styled_surfs=styles,
        spot_targets=len(tg), flares=len(fl),
    )


def main(maps):
    OUT.mkdir(parents=True, exist_ok=True)
    files = archive_view()
    for m in maps:
        p = OUT / (m.replace("/", "_") + ".json")
        if p.exists():
            continue
        try:
            r = features(m, files)
        except Exception as e:
            r = dict(stock=m, error=repr(e))
        p.write_text(json.dumps(r, indent=1))
        print(json.dumps(r), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
