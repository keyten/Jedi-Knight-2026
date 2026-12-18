"""Compare eye/foot locations from the relighting survey in linear preview units."""
import json
from itertools import product
from pathlib import Path
import sys

import numpy as np
from scipy.spatial import cKDTree

from .bake_grid import ROOT, Geometry, basis, bsp, stats, unit


def decode(rgb):
    x = rgb/255
    return np.where(x <= .04045, x/12.92, ((x+.055)/1.055)**2.4)


def audit(name, survey, files):
    out = ROOT/name/"lighting"
    doc = json.loads((out/"grid.json").read_bytes())
    nodes = np.fromfile(out/"grid.bin", dtype=[("id", "<u4"), ("sh", "<f4", (9, 3))])
    dims = doc["dimensions"]
    lookup = np.full(np.prod(dims), -1)
    lookup[nodes["id"]] = np.arange(len(nodes))
    shifted = doc["version"] == 2
    if shifted:
        from .grid_positions import POSITION
        from .bake_grid import sha
        data = (out/"grid.pos").read_bytes()
        if sha(data) != doc["placementSha256"] or len(data) != len(nodes)*POSITION.itemsize:
            raise ValueError("invalid placement data")
        offsets = np.frombuffer(data, POSITION)["delta"]
    world = bsp.Bsp(name, files)
    g = Geometry(world, np.zeros((32, 3)))
    lumps = bsp.bsp_lumps(bsp.read_member(files, "maps/"+name+".bsp"))
    old = np.frombuffer(lumps[15], "u1").reshape(-1, 30)[np.frombuffer(lumps[17], "<u2")]
    views = json.loads((survey/name/"survey/index.json").read_bytes())["views"]
    eyes = np.unique([v["pose"][:3] for v in views], axis=0)
    # Restrict rasterization to the vicinity of the survey.
    tree = cKDTree(eyes)
    near = tree.query(world.verts["xyz"])[0] < 256
    surfaces = [i for i, s in enumerate(world.surfs[:world.world_surface_count])
                if near[s["fv"]:s["fv"]+s["nv"]].any()]
    lm = world.texels(slots=(0,), surfaces=surfaces)
    texels = cKDTree(lm["pos"])
    corners = np.array(list(product((0, 1), repeat=3)))
    for label, z in (("foot", -46), ("head", 0)):
        errors = []
        for p in eyes+[0, 0, z]:
            x = (p-doc["origin"])/doc["step"]
            cell = np.floor(x).astype(int)+corners
            if (cell < 0).any() or (cell >= dims).any():
                continue
            ids = np.ravel_multi_index(cell[:, ::-1].T, dims[::-1])
            weights = np.prod(1-abs(cell-x), axis=1)
            if ((old[ids, 25:28] != 255).any(1) & (weights > 0)).any():
                continue
            delta = cell*doc["step"]+doc["origin"]-p
            if shifted:
                delta += offsets[lookup[ids]]
            _, t = g.trace(np.tile(p, (8, 1)), unit(delta))
            weights[(t < np.linalg.norm(delta, axis=1)) | (lookup[ids] < 0)] = 0
            if weights.sum() < (.25 if shifted else .05):
                continue
            weights /= weights.sum()
            coeff = np.einsum("i,ijk->jk", weights, nodes["sh"][lookup[ids]])
            legacy = weights@decode(old[ids, :3]+old[ids, 12:15]*.25)
            distance, i = texels.query(p)
            if distance > 128:
                continue
            d = lm["pos"][i]-p
            _, t = g.trace(p[None], unit(d)[None])
            if t[0]+1 < distance:
                continue
            value = np.maximum(0, basis(unit(lm["nrm"][i:i+1]))@coeff)*.0001
            errors.append([abs(coeff[0]*.282094792*.0001-legacy), abs(value[0]-decode(lm["rgb"][i]))])
        if errors:
            print(name, label, len(errors), "of", len(eyes), "DC vs old", stats(np.array(errors)[:, 0]),
                  "normal vs nearest luxel", stats(np.array(errors)[:, 1]))


if __name__ == "__main__":
    files = bsp.archive_view()
    for name in ("t3_bounty", "t3_stamp"):
        audit(name, Path(sys.argv[1]), files)
