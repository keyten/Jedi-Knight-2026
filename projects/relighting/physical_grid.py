"""Bake SH1 from immutable coverage and scene geometry. No calibration inputs."""
import argparse
import json
from pathlib import Path
import shutil
import time
from itertools import product

import numpy as np

from . import adaptive_sun, full_cones, full_grid
from .campaign_points import ag, bg, cpu, digest, write
from .motion_repair import bake_vertices


def expand(layout, cores):
    origin, step, dims = layout
    upper = origin+step*(dims-1)-8
    return sorted({tuple(q.tolist()) for c in cores for q in c+8*cpu.RING
                   if np.all(q>=origin) and np.all(q<=upper)})


def bake(scene, levels, path, *, expanded=False):
    # Only cell bounds cross the import boundary. Discard every inherited
    # radiance, displacement, visibility mask, solver setting and probe.
    initial = [tuple(c) for c in levels[-1][1]]
    cpu.require([h for h,_ in levels]==[64,32,16,8])
    grown = initial if expanded else expand(scene.layout,initial)
    if grown and scene.scene["environment"]["directional"]:
        bad, _ = full_cones.oversized(scene,grown)
        grown = sorted(set(grown)-set(bad))
    cpu.require(set(initial).issubset(grown))
    for cells in ([grown] if grown==initial else [grown, initial]):
        cfg = dict(depth=4, generator="rooms4-adaptive-1", sparseLevels=True,
                   nodes=64000, memory=64<<20, sunEdges=True, physical=1)
        if getattr(scene, "transport_hash", None):
            cfg["tubeTransport"] = scene.transport_hash
        if getattr(scene, "alpha_hash", None):
            cfg["alphaVisibility"] = scene.alpha_hash
        data = dict(version=1, inputs=scene.identity, settings=cfg, disk=scene.masks,
                    nodes=[], levels=levels[:-1]+[[8,cells]])
        for h, keys in data["levels"]:
            bake_vertices(scene,data,keys,h)
        if len(data["nodes"])>cfg["nodes"]:
            continue
        if cells and scene.scene["environment"]["directional"]:
            edge = adaptive_sun.edge_data(scene,cells)
            cpu.require(edge is not None)
            data["edge"] = edge
        blob = ag.pack(data)
        if len(blob)>cfg["memory"]:
            continue
        write(path,blob)
        settings = cpu.sha(cpu.encode(cfg))
        layer = cpu.load(path, scene.identity, scene.layout, scene.coarse, settings)
        cpu.require(layer is not None)
        return scene.reader(layer), data, settings
    raise ValueError("physical layer over budget")


def contrast_cells(scene, limit):
    """Cover the interpolation footprint of isolated bright base vertices."""
    origin, step, dims = scene.layout
    if np.any(step % 32):
        return []
    end = origin+step*(dims-1)
    dc = np.array([v[1][:3] for v in scene.coarse.values()]) @ ag.Y * .2820947918e-4
    lookup = dict(zip(scene.coarse, dc))
    offsets = bg.AXES.astype(int)*step
    peaks = []
    for key in sorted(lookup,key=lookup.get,reverse=True):
        if lookup[key] < .25 or len(peaks) >= limit:
            break
        near = [lookup[tuple(q)] for q in key+offsets if tuple(q) in lookup]
        if len(near) >= 3 and lookup[key] > 2*max(near):
            peaks.append(key)
    stencil = 32*np.array(list(product(*(range(-n,n) for n in step//32))))
    return sorted({tuple(q.tolist()) for key in peaks for q in key+stencil
                   if np.all(q>=origin) and np.all(q+32<=end)})


def build(payload):
    name, args, manifest = payload
    start = time.perf_counter()
    dest = args.output/name
    dest.mkdir()
    rel = Path("maps")/name/"lighting"
    src, folder = args.source/rel, args.output/rel
    folder.mkdir(parents=True)
    meta = args.source/name/"full-base.json"
    record = json.loads((args.source/name/"full.json").read_bytes())
    cpu.require(digest(meta)==record["source"] and record["layer"]==digest(src/"grid.sh1"))
    shutil.copyfile(meta,dest/meta.name)
    for ext, sha in json.loads(meta.read_bytes())["files"].items():
        cpu.require(ext in ("bin","json","rho","pos","alpha.json"))
        f = "grid."+ext
        cpu.require(digest(src/f)==sha)
        shutil.copyfile(src/f,folder/f)
    scene_path = Path("maps")/(name+".lightscene.json")
    if manifest[name].get("tubeTransport") is not None:
        shutil.copyfile(src/"grid.transport.json",folder/"grid.transport.json")
    shutil.copyfile(args.source/scene_path,args.output/scene_path)
    scene = ag.Scene(name,args.root,args.output/"maps",bg.bsp.archive_view(),None,manifest)
    source = json.loads((src/"grid.sh1").read_bytes())
    signature = source.pop("sha256")
    cpu.require(source["inputs"]==scene.identity and signature==cpu.sha(cpu.encode(source))
                and cpu.sha(cpu.encode(source["settings"]))==record["settings"])
    cpu.require(source["settings"].get("alphaVisibility")==scene.alpha_hash)
    levels = source["levels"]
    # Rebaking a physical handoff must not expand its footprint a second time.
    expanded = source["settings"].get("physical")==1
    path = folder/"grid.sh1"
    if getattr(args,"contrast",0):
        cpu.require(expanded and args.contrast > 0 and len(levels)>=4)
        levels[1][1] = sorted(set(map(tuple,levels[1][1])) | set(contrast_cells(scene,args.contrast)))
        bake_vertices(scene,source,levels[1][1],32)
        source["settings"]["contrastPeaks"] = args.contrast
        blob = ag.pack(source)
        cpu.require(len(blob)<=source["settings"]["memory"])
        write(path,blob)
        settings = cpu.sha(cpu.encode(source["settings"]))
        layer = cpu.load(path,scene.identity,scene.layout,scene.coarse,settings)
        cpu.require(layer is not None)
        reader, data = scene.reader(layer),source
    else:
        reader, data, settings = bake(scene,levels,path,expanded=expanded)
    native = full_grid.replay(scene,folder,reader,dest,args.fixture)
    receipt = dict(map=name, scope="physical-v1", source=record["source"], footprint=record["layer"],
                   layer=digest(path), settings=settings, native=native, nodes=len(data["nodes"]),
                   original=len(levels[-1][1]), cells=len(data["levels"][-1][1]),
                   seconds=round(time.perf_counter()-start,2))
    write(dest/"full.json",cpu.encode(receipt))
    return name,receipt


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("root","source","output","fixture"):
        p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--workers",type=int,default=3)
    p.add_argument("--maps",nargs="+",required=True)
    p.add_argument("--contrast",type=int,default=0,help="cover up to N isolated coarse peaks at step 32")
    args = p.parse_args()
    cpu.require(Path("build").resolve() in args.output.resolve().parents and len(set(args.maps))==len(args.maps))
    full_grid.cp.dispatch(build,args)
