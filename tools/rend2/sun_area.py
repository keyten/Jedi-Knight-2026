"""Refresh only the disk geometry of a verified 08C layer, preserving every SH node."""
import argparse
import json
from pathlib import Path
import shutil

import numpy as np

from projects.relighting import adaptive_sun, campaign_bake
from projects.relighting.campaign_points import ag, cpu, digest, write
from .sun_report import dense_disk


def prepare(root, source, output):
    name = "t3_hevil"
    files = ag.bg.bsp.archive_view()
    manifest = ag.verify(root, files)
    meta = campaign_bake.checked(source/name, manifest)
    scene = ag.Scene(name, root, source/"maps", files, None, manifest)
    src = source/"maps"/name/"lighting"
    data = json.loads((src/"grid.sh1").read_bytes())
    del data["sha256"]
    edge = adaptive_sun.edge_data(scene, data["levels"][-1][1])
    if edge is None:
        raise ValueError("no cone geometry")
    data["edge"] = edge
    path = output/"maps"/name/"lighting"/"grid.sh1"
    path.parent.mkdir(exist_ok=False, parents=True)
    for filename in meta["files"]:
        if filename != path.name:
            shutil.copyfile(src/filename, path.parent/filename)
    shutil.copyfile(source/"maps"/(name+".lightscene.json"), output/"maps"/(name+".lightscene.json"))
    write(path, ag.pack(data))
    layer = cpu.load(path, scene.identity, scene.layout, scene.coarse, meta["settings"])
    if layer is None:
        raise ValueError("layer rejected")
    print("sha256", digest(path), "bytes", path.stat().st_size,
          "triangles", len(edge["triangles"]), "cells", len(edge["cells"]), flush=True)
    # Independent cone reference for the native test. Cover all ring cells and
    # the real SP crossing from the previous capture, using float32 positions.
    keys = np.repeat([row[:3] for row in edge["cells"]], 4, axis=0)
    probe = keys+np.random.default_rng(2026).uniform(.01, 7.99, keys.shape)
    walk = np.loadtxt("docs/grid-motion/sun-check/motion.csv", delimiter=",", skiprows=1, usecols=(1,2,3))
    points = np.vstack((probe, walk)).astype("f").astype(float)
    keys = np.vstack((keys, (walk//8*8).astype(int)))
    masks = scene.disk(points) @ [1,2,4,8]
    with (output/"area.txt").open("x") as f:
        print(scene.identity["bsp"], scene.identity["scene"], len(scene.coarse), len(points), file=f)
        for axis in zip(*scene.layout):
            print(*axis, file=f)
        for start in range(0,len(points),64):
            block = points[start:start+64]
            coverage,_ = dense_disk(scene, block, 4096)
            for j, value in enumerate(coverage, start):
                print(*keys[j], *points[j], masks[j], value, file=f)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("root","source","output"):
        parser.add_argument(field, type=Path)
    prepare(**vars(parser.parse_args()))
