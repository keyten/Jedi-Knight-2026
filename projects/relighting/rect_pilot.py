"""Reintegrate direct rectangles on immutable physical-v1 positions, offline only."""
import argparse
import csv
import json
from pathlib import Path
import shutil
from time import perf_counter

import numpy as np

from . import object_campaign as od, object_spot_pair, rect_integral as ri
from .campaign_points import ag,bg,cpu,digest


def build(name,args,manifest,pin):
    begin = perf_counter()
    src = args.source/"maps"/name/"lighting"
    dest = args.output/"maps"/name/"lighting"
    dest.mkdir(parents=True)
    raw = args.root/"maps"/(name+".lightscene.json")
    shutil.copyfile(raw,args.output/"maps"/raw.name)
    cpu.require(digest(src/"grid.sh1")==pin["layer"])
    meta = json.loads((src/"grid.json").read_bytes())
    data = json.loads((src/"grid.sh1").read_bytes())
    cpu.require(data["inputs"]["base"]==digest(src/"grid.json") and data["settings"].get("physical")==1)
    for ext,tag in (("bin","array"),("rho","material"),("pos","placement")):
        cpu.require(digest(src/("grid."+ext))==meta[tag+"Sha256"])
    for ext in ("rho","pos"):
        shutil.copyfile(src/("grid."+ext),dest/("grid."+ext))
    files = bg.bsp.archive_view()
    doc = bg.load_scene(raw.read_bytes())
    cpu.require(meta["sceneSha256"]==digest(raw) and meta["bspSha256"]==doc["bspSha256"])
    g = bg.Geometry(bg.bsp.Bsp(name,files),np.fromfile(src/"grid.rho","<f4").reshape(32,3).astype(float))
    count,p,full = od.arrays(src,meta,data)
    tree = bg.cKDTree(p)
    delta = np.zeros_like(full)
    for s in doc["sources"]:
        e = s["emitter"]
        if e["kind"]!="rect" or not (s["channels"]["objects"] and s["channels"]["direct"]):
            continue
        ids = np.asarray(tree.query_ball_point(e["center"],max(e["size"])*ri.SETTINGS["fade"][1]),int)
        if len(ids):
            delta[ids] += ri.correction(g,s,p[ids])[:,:9].reshape(-1,27)
    changed = np.flatnonzero(np.any(delta,axis=1))
    values = (full+delta).astype("<f4")
    base = np.fromfile(src/"grid.bin",object_spot_pair.ROWS)
    base["sh"] = values[:count].reshape(-1,9,3)
    base.tofile(dest/"grid.bin")
    fingerprint = cpu.sha(cpu.encode(ri.SETTINGS))
    meta.update(generator="offline-rect-"+fingerprint,arraySha256=digest(dest/"grid.bin"))
    (dest/"grid.json").write_bytes(cpu.encode(meta))
    data["inputs"]["base"] = digest(dest/"grid.json")
    data["settings"]["rectIntegral"] = fingerprint
    for row,value in zip(sorted(data["nodes"],key=lambda x:x[:3]),values[count:]):
        row[6:33] = value.tolist()
    data.pop("sha256")
    (dest/"grid.sh1").write_bytes(ag.pack(data))
    seconds = perf_counter()-begin
    print(name,len(changed),seconds,flush=True)
    scene = ag.Scene(name,args.root,args.output/"maps",files,None,manifest)
    layer = cpu.load(dest/"grid.sh1",scene.identity,scene.layout,scene.coarse,cpu.sha(cpu.encode(data["settings"])))
    cpu.require(layer is not None)
    ids = np.unique(np.r_[np.linspace(0,len(p)-1,96,dtype=int),changed[::max(1,len(changed)//128)],
                          np.argsort(-abs(delta[:,0]))[:32]])
    scene.g.rect_correction = ri.correction
    check = scene.trace(p[ids])[:,:27]
    err = abs(check-values[ids])
    cpu.require(np.all(err < .02+2e-5*abs(check)))
    record = dict(layer=digest(dest/"grid.sh1"),base=data["inputs"]["base"],
                  settings=cpu.sha(cpu.encode(data["settings"])),rule=ri.SETTINGS,
                  source=pin["layer"],baseChanged=int(sum(changed<count)),extraChanged=int(sum(changed>=count)),
                  seconds=seconds,verified=len(ids),maxSH=float(err.max()*1e-4))
    (args.output/name).mkdir()
    (args.output/name/"full.json").write_bytes(cpu.encode(record))
    split = argparse.Namespace(source=args.output,output=args.output/"split")
    split.output.mkdir(exist_ok=True)
    print(od.build((name,split,manifest)),flush=True)
    if name=="t3_stamp":
        print(object_spot_pair.prepare(args.root,args.output/"maps",args.output/"pair",name,
                                       ["lintel-2960","lintel-2962"]),flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root","source","output"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--adaptive",action="store_true",required=True)
    parser.add_argument("--maps",nargs="+",choices=["t3_stamp","t2_dpred"],required=True)
    args = parser.parse_args()
    cpu.require(Path("build").resolve() in args.output.resolve().parents)
    args.output.mkdir(parents=True,exist_ok=False)
    manifest = ag.verify(args.root,bg.bsp.archive_view())
    with Path("docs/grid-motion/physical-layers.csv").open() as f:
        pins = {row["map"]:row for row in csv.DictReader(f)}
    for name in args.maps:
        build(name,args,manifest,pins[name])


if __name__=="__main__":
    main()
