"""Extend the campaign SH1 for an isolated 24-actor stress test."""
import argparse
import json
from pathlib import Path
import shutil

import numpy as np

from projects.relighting import motion_repair as mr
from projects.relighting.campaign_points import ag, bg, cpu, digest, write
from .sun_crowd import NAME, POINTS
from .sun_crowd_report import samples, summary


def prepare(root, source, dest):
    cpu.require(Path("build").resolve() in dest.resolve().parents)
    files = bg.bsp.archive_view()
    scene = ag.Scene(NAME, root, source/"maps", files, None, ag.verify(root, files))
    folder = dest/"maps"/NAME/"lighting"
    shutil.copytree(source/"maps"/NAME/"lighting", folder)
    filename = NAME+".lightscene.json"
    shutil.copyfile(source/"maps"/filename, dest/"maps"/filename)
    path = folder/"grid.sh1"
    receipt = json.loads((source/NAME/"full.json").read_bytes())
    cpu.require(digest(path) == receipt["layer"])
    data = json.loads(path.read_bytes())
    data.pop("sha256")
    data["settings"]["stress"] = dict(parent=receipt["layer"], targets=POINTS)
    origin = scene.layout[0]
    points = np.asarray(POINTS)
    detail = data["levels"][4:]
    data["levels"] = data["levels"][:4]
    for h, cells in data["levels"][:-1]:
        keys = sorted(set(map(tuple, (origin+(points-origin)//h*h).tolist()))-set(map(tuple, cells)))
        cells.extend(map(list, keys))
        cells.sort()
        mr.bake_vertices(scene, data, keys, h)
    mr.expand(scene, data, points)
    for h, cells in detail:
        keys = sorted(set(map(tuple, (origin+(points-origin)//h*h).tolist()))-set(map(tuple,cells)))
        cells.extend(map(list,keys))
        cells.sort()
        mr.bake_vertices(scene,data,keys,h)
        data["levels"].append([h,cells])
    write(path, ag.pack(data))
    receipt.update(layer=digest(path), settings=cpu.sha(cpu.encode(data["settings"])))
    cpu.require(cpu.load(path, scene.identity, scene.layout, scene.coarse, receipt["settings"]) is not None)
    (dest/NAME).mkdir()
    write(dest/NAME/"full.json", cpu.encode(receipt))
    print(receipt["layer"], len(data["nodes"]), path.stat().st_size)


def validate_receivers(text, direct):
    for section in text.split("TRACE_BEGIN")[1:]:
        for item in section.split("TRACE_END")[0].split("GridStart ")[1:]:
            if "SunArea " in item:
                frame = item.split()[0]
                if (f"ObjectDirect receiver {frame} source -1 slot -1 sun " in item) != direct:
                    raise ValueError("wrong direct receiver for penumbra")


def report(root):
    hashes = set()
    for mode in ("area", "direct"):
        runs = []
        for folder in sorted(root.glob(mode+"[0-9]")):
            text = (folder/"home/base/qconsole.log").read_text(errors="replace")
            if ("ObjectDirect split loaded:" in text) != (mode == "direct"):
                raise ValueError(folder)
            validate_receivers(text, mode=="direct")
            hashes.add(digest(folder/"home/base/maps"/NAME/"lighting/grid.sh1"))
            runs.append(samples(text,"area"))
        cpu.require(len(runs) >= 2)
        print(mode, summary({k: [x for run in runs for x in run[k]] for k in runs[0]}))
    cpu.require(len(hashes)==1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--prepare",type=Path,nargs=2,metavar=("ROOMS","CAMPAIGN"))
    args = parser.parse_args()
    if args.prepare:
        prepare(*args.prepare, args.output)
    else:
        report(args.output)
