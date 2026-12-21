"""Read-only, post-bake comparison of adaptive SH fields against scene traces."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from . import campaign_points as cp, full_motion
from .campaign_points import ag, bg, cpu, digest
from .motion_repair import peaks


def load(scene, folder, name):
    path = folder/"maps"/name/"lighting/grid.sh1"
    receipt = json.loads((folder/name/"full.json").read_bytes())
    cpu.require(digest(path)==receipt["layer"])
    layer = cpu.load(path,scene.identity,scene.layout,scene.coarse,receipt["settings"])
    cpu.require(layer is not None)
    return layer


def validation(scene, layer, excluded, seed):
    # Draw throughout each occupied fine cell and its transition band,
    # independent of previous probe distribution or observed errors.
    rng = np.random.default_rng(seed)
    cells = sorted(layer[0][-1][1])
    points = []
    for i in rng.permutation(len(cells)):
        p = np.array(cells[i])+rng.uniform(0,8,3)
        if tuple(p) not in excluded and scene.valid(p):
            points.append(p)
        if len(points)==512:
            break
    return np.array(points).reshape(-1,3)


def errors(reader, points, ref):
    result = np.full((len(points),10),np.nan)
    for i, p in enumerate(points):
        v = reader.sample(p)
        if v is not None:
            result[i] = abs(ag.metrics(v)[:10]-ref[i,:10])
    return result


def probe(payload):
    name,args,manifest = payload
    scene = ag.Scene(name,args.root,args.layers/"maps",bg.bsp.archive_view(),None,manifest)
    current = load(scene,args.layers,name)
    previous = load(scene,args.previous,name)
    # Ablate expansion with exactly the original lookup, masks and geometry.
    raw = (previous[0],{q:current[1][q] for q in previous[1]},*previous[2:])
    v = np.load(args.previous/name/"validation.npz")
    old = np.load(args.previous/name/"probes.npz")
    used = set(map(tuple,np.vstack([old["p"],v["hold"],v["independent"],v["blind"]])))
    fresh = validation(scene,previous,used,args.seed)
    sets = [v["hold"],v["independent"],v["blind"],fresh]
    points = np.vstack(sets)
    ref = ag.metrics(scene.trace(points))
    # Check the stored historical values on their own quadrature.
    rows = []
    for layer in (previous,raw,current):
        reader = scene.reader(layer)
        rows.append(errors(reader,points,ref))
    groups = np.split(np.stack(rows,axis=1),np.cumsum(list(map(len,sets)))[:-1])
    for group,k in zip(groups,("after","testAfter","blindAfter")):
        np.testing.assert_allclose(group[:,0],v[k],atol=1e-7)
    # No candidate selection, optimization or write access to the layer.
    active = full_motion.active(scene.layout,current,old["p"])
    estimate = old["base"][:,0].copy()
    for i in np.flatnonzero(active):
        sample = reader.sample(old["p"][i])
        estimate[i] = ag.metrics(sample)[0] if sample is not None else np.nan
    truth = old["truth"][:,0]
    motion = estimate-truth
    prior = np.load(args.previous/name/"result.npz")["final"][:,0]-truth
    baseline = old["base"][:,0]-truth
    keys = sorted(current[1])
    points = np.array([current[1][k][0] for k in keys])
    # Directly check the SH1 interpolation invariant at physical vertices.
    actual = np.array([current[1][k][1] for k in keys])
    traced = scene.trace(points).astype("f")
    np.testing.assert_allclose(actual,traced,rtol=2e-5,atol=1e-4)
    changed = sum(not np.array_equal(previous[1][q][1],current[1][q][1]) for q in previous[1])
    np.savez(args.output/(name+".npz"),anchors=groups[0],jitter=groups[1],history=groups[2],
             fresh=groups[3],motion=np.column_stack((baseline,prior,motion)),
             spikes=[peaks(old["labels"],e).sum() for e in (baseline,prior,motion)],
             nodes=[len(keys),changed])
    return name,len(keys),changed


def stats(a):
    dc = a[:,:,0]
    ok = np.isfinite(dc).all(axis=1)
    x = dc[ok]
    means = x.mean(axis=0).tolist() if len(x) else [None]*3
    delta = x[:,2]-x[:,0]
    return dict(pairs=int(ok.sum()),lost=int((np.isfinite(dc[:,0])&~np.isfinite(dc[:,2])).sum()),
                gained=int((~np.isfinite(dc[:,0])&np.isfinite(dc[:,2])).sum()),
                better=int((delta < -1e-6).sum()),worse=int((delta>1e-6).sum()),
                old=means[0],raw=means[1],new=means[2])


def report(folder):
    data = {p.stem:dict(np.load(p)) for p in sorted(folder.glob("*.npz"))}
    rows = []
    for name,d in data.items():
        row = dict(map=name,nodes=d["nodes"][0],restored=d["nodes"][1],peaks=d["spikes"][2])
        for tag in ("history","fresh"):
            row.update({tag+"_"+k:v for k,v in stats(d[tag]).items()})
        rows.append(row)
    print(len(rows),np.sum([d["nodes"] for d in data.values()],axis=0),
          "peaks",np.sum([d["spikes"] for d in data.values()],axis=0))
    for tag in ("anchors","jitter","history","fresh","motion"):
        a = np.vstack([d[tag] for d in data.values()])
        if tag=="motion":
            a = np.abs(a[:,[1,0,2],None])  # previous, coarse, new
            print("motion raw column is the v2 base")
        print(tag,stats(a))
        v = a[np.isfinite(a[:,:,0]).all(axis=1)]
        if not len(v):
            continue
        print(np.percentile(v[:,:,0],[50,95,100],axis=0))
        if tag!="motion":
            print("RGB",v[:,:,1:4].max(2).mean(0),"axes",v[:,:,4:].max(2).mean(0))
    return rows


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root","layers","previous","output"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--maps",nargs="+",required=True)
    parser.add_argument("--workers",type=int,default=2)
    parser.add_argument("--seed",type=int,default=320127)
    args = parser.parse_args()
    cpu.require(Path("build").resolve() in args.output.resolve().parents)
    cp.dispatch(probe,args)
    rows = report(args.output)
    with (args.output/"report.csv").open("w",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
