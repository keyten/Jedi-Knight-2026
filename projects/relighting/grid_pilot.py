"""Small receiver-only placement audit, never writes game data."""
import csv
import json
from pathlib import Path

import numpy as np

from .bake_grid import ROOT, Geometry, bake, bsp, samples, sha, unit
from .grid_positions import Space, place


def rectangles():
    emitter = dict(kind="rect", size=[128, 64], center=[0, 0, 0],
                   right=[1, 0, 0], direction=[0, 0, 1], luminanceNits=1)
    z = np.array([8., 16., 32., 64.])
    p = np.column_stack((z*0, z*0, z))
    exact = 4*np.arctan(64*32/(z*np.sqrt(z*z+64**2+32**2)))
    for n in (2, 8, 32):
        approx = sum(s[-1] for s in samples(emitter, p, n))
        print(n, "relative error", np.round(approx/exact-1, 5), flush=True)


def evaluate(name, files, rows):
    raw = bsp.read_member(files, "maps/"+name+".bsp")
    world = bsp.Bsp(name, files)
    scene = json.loads((ROOT/(name+".lightscene.json")).read_bytes())
    assert sha(raw) == scene["bspSha256"]
    lumps = bsp.bsp_lumps(raw)
    old = np.frombuffer(lumps[15], "u1").reshape(-1, 30)[np.frombuffer(lumps[17], "<u2")]
    step = np.array(world.worldspawn.get("gridsize", "64 64 128").split(), float)
    origin = np.ceil(world.models[0]["mins"]/step)*step
    dims = (np.floor(world.models[0]["maxs"]/step)-origin/step+1).astype(int)
    positions = [np.fromstring(r["position"], sep=" ") for r in rows if r["map"] == name]
    if name == "t3_stamp":
        positions = np.linspace([-7628, -48, 136], [-4836, 1088, 560], 33)
    if not len(positions):
        views = json.loads((ROOT.parents[1]/name/"survey/index.json").read_bytes())["views"]
        positions = [v["pose"][:3] for v in views[:16]]
    p = np.asarray(positions, float)
    x = (p-origin)/step
    corners = np.floor(x).astype(int)[:, None]+np.indices((2, 2, 2)).reshape(3, -1).T
    inside = ((corners >= 0) & (corners < dims)).all((1, 2))
    x, p, corners = x[inside], p[inside], corners[inside]
    ids, inv = np.unique(np.ravel_multi_index(corners[:, :, ::-1].transpose(2, 0, 1), dims[::-1]),
                         return_inverse=True)
    inv = inv.reshape(-1, 8)
    xyz = origin+np.array(np.unravel_index(ids, dims[::-1]))[::-1].T*step
    geometry = Geometry(world, np.full((32, 3), .25))
    keep, offsets = place(Space(lumps, world.shader_cflags), geometry, xyz)
    style = (old[ids, 24:28] == [0, 255, 255, 255]).all(1)
    weights = np.prod(1-abs(x[:, None]-corners), axis=2)
    bad = ((~style & (old[ids, 24] != 255))[inv] & (weights > 0)).any(1)

    def dc(q):
        return bake(geometry, scene, {}, q)[:, 0] @ [.2126, .7152, .0722]*.282094792e-4

    def interpolate(q, valid, minimum):
        delta = q[inv]-p[:, None]
        _, t = geometry.trace(np.repeat(p, 8, axis=0), unit(delta.reshape(-1, 3)))
        w = weights*valid[inv]*(t.reshape(-1, 8) >= np.linalg.norm(delta, axis=2)-.01)
        total = w.sum(1)
        values = np.zeros(len(ids))
        if valid.any():
            values[valid] = dc(q[valid])
        result = (w*values[inv]).sum(1)/np.maximum(total, 1e-12)
        result[bad | (total < minimum)] = np.nan
        return result

    before = interpolate(xyz, style & old[ids, :24].any(1), .05)
    after = interpolate(xyz+offsets["delta"], style & keep, .25)
    reference = dc(p)
    common = np.isfinite(before+after)
    print(name, len(p), "moved", np.count_nonzero(offsets["reason"]), "fallback",
          np.isnan(before).sum(), np.isnan(after).sum(), "paired", common.sum(),
          "mae", *[abs(v[common]-reference[common]).mean() for v in (before, after)], flush=True)
    if name in ("t3_hevil", "t3_stamp"):
        for i in ([0, -1] if name == "t3_stamp" else np.argsort(
                [-abs(float(r["after"])-float(r["traced"])) for r in rows if r["map"] == name])[:5]):
            print(p[i], before[i], after[i], reference[i], flush=True)


if __name__ == "__main__":
    rectangles()
    files = bsp.archive_view()
    with Path("build/relighting/pass2/receivers.csv").open() as f:
        rows = list(csv.DictReader(f))
    for name in ("t3_hevil", "t3_stamp", "t3_bounty", "kor1", "taspir2", "vjun3"):
        evaluate(name, files, rows)
