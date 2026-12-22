"""Replay local v2/SH1 samples with two native fixture binaries."""
import argparse
import json
from pathlib import Path
from contextlib import ExitStack
import numpy as np

from projects.relighting.sh17 import Resources, ag, cpu, bg, verify
from projects.relighting.full_grid import replay_points


def run(args):
    root = args.source/"input"
    with ExitStack() as stack:
        files = Resources(args.base,stack)
        manifest = ag.verify(root,files)
        for stage in sorted((args.source/"local").iterdir()):
            name = stage.name
            receipt = json.loads((stage/"receipt.json").read_bytes())
            verify(stage,name,receipt["inputs"])
            scene = ag.Scene(name,root,stage/"maps",files,None,manifest)
            folder = stage/"maps"/name/"lighting"
            path = folder/"grid.sh1"
            data = json.loads(path.read_bytes())
            layer = cpu.load(path,scene.identity,scene.layout,scene.coarse,bg.sha(cpu.encode(data["settings"])))
            cpu.require(layer is not None)
            queries = [np.array(p) for p in receipt["queries"]]
            queries.extend(np.array(q)+h*.5 for h,cells in data["levels"] for q in cells)
            results = []
            for i, fixture in enumerate(args.fixture):
                dest = args.output/name/str(i)
                dest.mkdir(parents=True,exist_ok=True)
                stats = replay_points(scene,folder,scene.reader(layer),dest,fixture,queries)
                results.append((dest/"native.txt").read_bytes())
            cpu.require(len(set(results))==1)
            print(name,stats,bg.sha(results[0]),flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("base",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("fixture",type=Path,nargs="+")
    run(p.parse_args())
