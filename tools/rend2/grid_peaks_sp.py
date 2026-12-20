"""Replay motion probes with the renderer and stock collision in isolated hidden SP."""
import argparse
import json
import shutil
from pathlib import Path

import numpy as np

from . import grid_runtime
from .grid_08d_sp import loose
from projects.relighting.campaign_points import bg, digest


def commands(name, case, records, *, records_root):
    setup = grid_runtime.commands(name, "routes", {name: []})
    setup = setup[:setup.index("r_lightSceneGridTrace 1")]
    points = np.load(records_root/name/"probes.npz")
    ids = np.flatnonzero((points["labels"][:, 0] == 5) | points["worse"] | points["hit"])
    xyz = points["p"][ids]
    lines = ["r_lightSceneInfo "+" ".join("%.9g" % x for x in p) for p in xyz]
    if sum(len(line)+2 for line in lines) > 120000:
        raise ValueError(name+" exceeds command buffer")
    return setup+["echo START_PROBES", "r_lightSceneGridTrace 1"]+lines+[
        "r_lightSceneGridTrace 0", "echo STOP_PROBES", "r_lightSceneInfo", "echo END_"+name, "fx_freeze 0"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("campaign", "binaries", "records", "output", "case"):
        parser.add_argument(key, type=str if key == "case" else Path)
    parser.add_argument("--maps", nargs="+", required=True)
    args = parser.parse_args()
    from functools import partial
    out = args.output.resolve()
    base = out/"assets"
    (base/"base").mkdir(parents=True, exist_ok=True)
    for i in range(4):
        path = bg.bsp.BASE/("assets%d.pk3" % i)
        dst = base/"base"/path.name
        if not dst.exists():
            shutil.copyfile(path, dst)
        if dst.stat().st_size != path.stat().st_size:
            raise ValueError(dst)
    for name in args.maps:
        receipt = json.loads((args.campaign/name/"full.json").read_bytes())
        if digest(args.campaign/"maps"/name/"lighting/grid.sh1") != receipt["layer"]:
            raise ValueError(name)
    grid_runtime.run(args.campaign/"maps", out, args.case, map_names=args.maps,
                     executable_dir=args.binaries, install=loose, make_commands=partial(commands, records_root=args.records),
                     basepath=base, overrides=dict(r_lightSceneGridSparseLevels=1,
                     r_lightSceneGridSunEdge=1, r_lightSceneGridSunArea=1,
                     r_lightSceneObjectDirect=0, r_lightSceneGridGuard=0))
