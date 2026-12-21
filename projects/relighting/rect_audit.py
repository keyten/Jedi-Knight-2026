"""Read-only paired replay of RX01 on archived and unseen spatial queries."""
import argparse
import json
from pathlib import Path

import numpy as np

from .rect_grid import ag, bg, cpu, direct, distance, decode
from .physical_audit import load
from .half_audit import summarize


def corrected(reader,scene,source,rows,p):
    d = distance(source["emitter"],p)
    t = np.clip((8-d)/4,0,1)
    gain = t*t*(3-2*t)
    flux = direct(scene,source,p)
    result = np.full((len(p),10),np.nan)
    for j,q in enumerate(p):
        sample = reader.sample(q,rect=(rows,flux[j],gain[j]) if gain[j] else None)
        if sample is not None:
            result[j] = ag.metrics(sample)[:10]
    return result


def run(args):
    name = args.map
    fs = bg.bsp.archive_view()
    manifest = ag.verify(args.root,fs)
    cpu.require(name in manifest and len(manifest)==34 and Path("build").resolve() in args.output.resolve().parents)
    src = args.source
    scene = ag.Scene(name,args.root,src/"maps",fs,None,manifest)
    layer = load(scene,src,name)
    reader = scene.reader(layer)
    data = json.loads((src/"maps"/name/"lighting/grid.sh1").read_bytes())
    keys = list(scene.coarse)+sorted(layer[1])
    meta,tri,records = decode((args.rect/name/"grid.rx1").read_bytes(),scene.identity,data["sha256"],len(keys))
    source = scene.scene["sources"][meta["index"]]
    cpu.require(meta["key"]==source["id"])
    rows = {keys[i]:a.astype(float) for i,a in records}
    dest = args.output/name
    dest.mkdir(parents=True)
    levels = data["levels"]
    ring = sorted(set(layer[0][7][1])-set(map(tuple,levels[7][1])))
    groups = (("quarter",levels[8][1],.25,512),("fine",levels[7][1],.5,1024),
              ("ring",ring,.5,512),("unit",levels[6][1],1.,2048))
    excluded = set()
    for folder in ("fresh","check","checkQ"):
        for path in (args.previous/folder/name).glob("*.npz"):
            excluded.update(map(tuple,np.load(path)["p"]))
    rng = np.random.default_rng(args.seed)
    probes = []
    for fresh in (False,True):
        summary = []
        for label,cells,h,n in groups:
            if fresh:
                points = []
                for j in rng.permutation(len(cells)):
                    q = (cells[j]+h*rng.random(3)).astype("f").astype(float)
                    if tuple(q) not in excluded and np.any(q*4!=np.floor(q*4)) and scene.valid(q):
                        excluded.add(tuple(q))
                        points.append(q)
                    if len(points)==n:
                        break
                p = np.array(points)
                cpu.require(len(p)==n)
                truth = ag.metrics(scene.trace(p))[:,:10]
                before = np.array([ag.metrics(reader.sample(q))[:10] for q in p])
                ids = np.arange(128)
            else:
                old = np.load(args.previous/"fresh"/name/(label+".npz"))
                p,truth,before = old["p"],old["truth"],old["after"]
                ids = np.flatnonzero(abs(before[:,0]-truth[:,0])-abs(old["before"][:,0]-truth[:,0])>.025)
            after = corrected(reader,scene,source,rows,p)
            tag = ("new-" if fresh else "old-")+label
            np.savez(dest/(tag+".npz"),p=p,before=before,after=after,truth=truth,ids=ids)
            summarize(tag,before,after,truth)
            summary.append((before,after,truth))
            probes.append(np.column_stack((p[ids],truth[ids,0],before[ids,0],after[ids,0])))
        summarize("overall",*(np.vstack(col) for col in zip(*summary)))
    if args.unit:
        unit = scene.reader(load(scene,args.unit,name))
        baseline = []
        for label,_,_,_ in groups:
            p = np.load(dest/("new-"+label+".npz"))["p"]
            baseline.extend(ag.metrics(unit.sample(q))[:10] for q in p)
        before,after,truth = (np.vstack(col) for col in zip(*summary))
        for label,x in (("fractional",before),("rect",after)):
            summarize(label,np.array(baseline),x,truth)
    a = np.vstack(probes)
    np.savez(dest/"probes.npz",p=a[:,:3],reported=len(a)-512,truth=a[:,3],before=a[:,4],after=a[:,5],
             labels=np.full((len(a),1),5),hit=np.ones(len(a),bool),worse=np.zeros(len(a),bool))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("root","source","rect","previous","output"):
        parser.add_argument("--"+k,type=Path,required=True)
    parser.add_argument("--unit",type=Path,help="compare new queries with a seven-level SH1")
    parser.add_argument("--map",required=True)
    parser.add_argument("--seed",type=int,required=True)
    run(parser.parse_args())
