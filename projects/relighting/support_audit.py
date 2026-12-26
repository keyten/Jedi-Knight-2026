"""Read-only support diagnostics on SHA-pinned physical and detail layers."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from . import full_grid
from .physical_audit import ag, bg, cpu, digest, load

CASES = dict(t1_fatal=[[-2912.5,-992.5,4904]],
             t3_hevil=[[-1066.609,1746.871,537.861], *ag.PILOTS["t3_hevil"]],
             hoth2=[[1132,-7997,840]], t1_inter=[[-192,-696,97]])


def paths(points):
    offsets = np.linspace(-16,16,33)
    return np.vstack([p+offsets[:,None]*d for p in points for d in np.eye(3)])


def source_dc(scene, points):
    rows = []
    for s in [None,*scene.scene["sources"]]:
        if s and s["emitter"]["kind"] != "tube":
            e = s["emitter"]
            if np.linalg.norm(points-e["center"],axis=1).min() > s["rangeWorld"]+np.linalg.norm(e.get("size",[0]))/2:
                continue
        one = dict(scene.scene,sources=[s],environment=dict(directional=None,dome=None)) if s else dict(scene.scene,sources=[])
        values = bg.illuminate(scene.g,one,scene.cookies,points)
        dc = values[:,0]@ag.Y*.2820947918e-4
        if dc.max()>1e-7:
            rows.append((s["id"] if s else "sky",dc))
    return sorted(rows,key=lambda row:-row[1].max())


def motion(scene,reader,layer,od,points,dest):
    # Replace only the queried SH, including the relocated positions' original masks.
    pairs = np.memmap(od,dtype="<f4",mode="r",offset=272).reshape(-1,2,27)
    cpu.require(len(pairs)==len(reader.nodes))
    from itertools import chain
    indices = {key:i for i,key in enumerate(chain(scene.coarse,sorted(layer[1])))}
    valid = np.array([scene.valid(p) for p in points])
    ref = np.full(len(points),np.nan)
    ref[valid] = ag.metrics(scene.trace(points[valid]))[:,0]
    used = set()
    def evaluate(order):
        out = np.full(len(points),np.nan)
        for i in order:
            log = {}
            v = reader.sample(points[i],details=log)
            if v is not None:
                out[i] = ag.metrics(v)[0]
                used.update(tuple(c["xyz"]) for s in log["levels"] for c in s["corners"] if c["normalized"])
        return out
    forward = range(len(points))
    sh = evaluate(forward)
    np.testing.assert_equal(sh,evaluate(reversed(forward)))
    for key in used:
        p,v = reader.nodes[key]
        reader.nodes[key] = p,np.r_[pairs[indices[key]].sum(0),v[27:]]
    split = evaluate(forward)
    np.testing.assert_equal(split,evaluate(reversed(forward)))
    np.testing.assert_allclose(split,sh,atol=1e-6)
    np.savetxt(dest/"motion.csv",np.column_stack((points,ref,sh,split)),delimiter=",",header="x,y,z,trace,sh,od_sum",comments="")


def audit(name, args, files, manifest):
    src = args.layers
    folder = src/"maps"/name/"lighting"
    dest = args.output/name
    dest.mkdir(parents=True, exist_ok=True)
    od = args.split/name/"grid.od2"
    if args.catalog:
        with args.catalog.open() as f:
            row = next(r for r in csv.DictReader(f) if r["map"]==name)
        cpu.require(digest(folder/"grid.sh1")==row.get("sh1",row.get("layer")))
        cpu.require(digest(od)==row.get("od02",row.get("sha256")))
    with od.open("rb") as f:
        cpu.require(f.read(132)==b"OD02"+digest(folder/"grid.json").encode()+json.loads((folder/"grid.sh1").read_bytes())["sha256"].encode())
    scene = ag.Scene(name,args.root,src/"maps",files,None,manifest)
    layer = load(scene,src,name)
    reader = scene.reader(layer)
    points = np.array(CASES[name],float)
    truth = ag.metrics(scene.trace(points))[:,0]
    report = []
    for p,dc in zip(points,truth):
        row = dict(xyz=p.tolist(),trace=dc,valid=bool(scene.valid(p)))
        row["standing"] = row["valid"] and all(
            np.any(d > np.maximum(n*[15,15,24],-n*[15,15,40]).sum(1))
            for n,d in scene.space.nearby(p,50))
        v = reader.sample(p,details=row)
        row["grid"] = None if v is None else ag.metrics(v)[0]
        if len(reader.levels)>4:
            # Preserve the detail reader's support rule, suppress only new children.
            parent = reader.sample(p,depth=4)
            row["supportOnly"] = None if parent is None else ag.metrics(parent)[0]
        print(name,p,dc,row["grid"],row["standing"],[(s["level"],s["support"],s.get("finalWeight")) for s in row["levels"]],flush=True)
        corners = [c for s in row["levels"] for c in s["corners"] if c["normalized"]]
        sample = np.array([p]+[c["end"] for c in corners])
        row["direct"] = {k:v.tolist() for k,v in source_dc(scene,sample)[:10]}
        row["cornerDC"] = [ag.metrics(reader.nodes[tuple(c["xyz"])][1])[0] for c in corners]
        report.append(row)
    (dest/"support.json").write_text(json.dumps(report,indent=2))
    route = paths(points)
    if name=="t1_inter":
        route = np.vstack((route,points[0]+np.arange(17,65)[:,None]*[0,0,1]))
    print(full_grid.replay_points(scene,folder,reader,dest,args.fixture,np.vstack((points,route))),flush=True)
    motion(scene,reader,layer,od,route,dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root","layers","output","fixture","split"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--catalog",type=Path)
    parser.add_argument("--maps",nargs="+",default=list(CASES))
    args = parser.parse_args()
    files = bg.bsp.archive_view()
    cpu.require(digest(args.root/"manifest.json")=="23b01c72eb4de7364e1b95a83b4127cfaca6d6f304cd47ece5efad6509c12599")
    manifest = ag.verify(args.root,files)
    for name in args.maps:
        audit(name,args,files,manifest)


if __name__ == "__main__":
    main()
