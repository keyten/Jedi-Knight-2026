"""Post-bake holdouts and interpolation comparison for the half-unit SH tier."""
import argparse
import json
from pathlib import Path

import numpy as np

from .campaign_points import ag, bg, cpu
from .physical_audit import validation, load


def summarize(label, before, after, truth):
    ok = np.isfinite(before[:,0]) & np.isfinite(after[:,0])
    a,b = (abs(x[ok]-truth[ok]) for x in (before,after))
    d = b[:,0]-a[:,0]
    print(label,len(ok),ok.sum(),"lost",sum(np.isfinite(before[:,0]) & ~ok),
          "better/worse/large",sum(d< -1e-6),sum(d>1e-6),sum(d>.025),
          "mean",a[:,0].mean(),b[:,0].mean(),"p50/95/max",
          np.percentile([a[:,0],b[:,0]],[50,95,100],axis=1),flush=True)


def interpolate(p, corners, h):
    # Corner order is 4*x+2*y+z. Compare trilinear with the tetrahedron
    # selected by sorting the three local coordinates.
    u = p/h-np.floor(p/h)
    weights = np.prod(np.where(cpu.CORNERS,u[:,None,:],1-u[:,None,:]),axis=2)
    order = np.argsort(-u,axis=1)
    f = np.take_along_axis(u,order,1)
    v = np.cumsum(np.array([4,2,1])[order],axis=1)
    values = np.take_along_axis(corners,v,1)
    tetra = corners[:,0]*(1-f[:,0]) + np.sum(values[:,:2]*(f[:,:2]-f[:,1:]),axis=1)+values[:,2]*f[:,2]
    return (corners*weights).sum(1),tetra


def compare(scene,p,truth):
    # Compare only intact stencils, without relocation or surface crossings.
    good = np.ones(len(p),bool)
    table = []
    for h in (1,.5,.25):
        q = (np.floor(p[:,None,:]/h)+cpu.CORNERS)*h
        xyz,ids = np.unique(q.reshape(-1,3),axis=0,return_inverse=True)
        keep,rec = ag.place(scene.space,scene.g,xyz)
        intact = keep & (rec["delta"]==0).all(1)
        good &= intact[ids.reshape(-1,8)].all(1)
        for i in np.flatnonzero(good):
            good[i] = all(scene.visible(p[i],c) for c in q[i])
        dc = np.zeros(len(xyz))
        dc[intact] = ag.metrics(scene.trace(xyz[intact]))[:,0]
        table.extend(interpolate(p,dc[ids.reshape(-1,8)],h))
    err = abs(np.array(table)-truth)
    print("intact",good.sum(),"linear/tetra for 1,1/2,1/4",
          "mean",err[:,good].mean(1),"p95",np.percentile(err[:,good],95,axis=1),flush=True)


def run(args):
    name = args.map
    fs = bg.bsp.archive_view()
    manifest = ag.verify(args.root,fs)
    cpu.require(name in manifest and len(manifest)==34 and Path("build").resolve() in args.output.resolve().parents)
    scene = ag.Scene(name,args.root,args.layers/"maps",fs,None,manifest)
    unit = load(scene,args.unit,name)
    half = load(scene,args.layers,name)
    cpu.require(len(half[0]) in (8,9) and len(unit[0])==7)
    history = args.history/name
    old = np.load(history/"probes.npz")
    v = np.load(history/"validation.npz")
    known = set(map(tuple,np.vstack([old["p"],v["hold"],v["independent"],v["blind"]])))
    original = validation(scene,load(scene,args.history,name),known,320127)
    known.update(map(tuple,original))
    rng = np.random.default_rng(args.seed)
    levels = json.loads((args.layers/"maps"/name/"lighting/grid.sh1").read_bytes())["levels"]
    core = levels[6][1]
    ring = sorted(set(half[0][7][1])-set(map(tuple,levels[7][1])))
    previous = np.load(args.previous/(name+".npz"))
    bad = np.flatnonzero(previous["history"][:,1,0]-previous["history"][:,0,0]>.025)
    groups = {"history":original}
    for label,cells,h,n in (("unit",core,1,2048),("ring",ring,.5,512),("fine",levels[7][1],.5,1024)):
        points = []
        for j in rng.permutation(len(cells)):
            p = (cells[j]+rng.random(3)*h).astype("f").astype(float)
            if tuple(p) not in known and np.any(p*2!=np.floor(p*2)) and scene.valid(p):
                points.append(p)
                known.add(tuple(p))
            if len(points)==n:
                break
        groups[label] = np.array(points)
    if len(levels)==9:
        q = np.asarray(levels[-1][1])
        pts = q[rng.permutation(len(q))]+rng.random(q.shape)*.25
        groups["quarter"] = np.array([p for p in pts.astype("f").astype(float)
                                      if tuple(p) not in known and scene.valid(p)][:512])
    folder = args.output/name
    folder.mkdir(parents=True)
    readers = scene.reader(unit),scene.reader(half)
    probes = []
    holdout = []
    for label,p in groups.items():
        truth = ag.metrics(scene.trace(p))[:,:10]
        values = []
        for reader in readers:
            result = np.full_like(truth,np.nan)
            for i,x in enumerate(p):
                a = reader.sample(x)
                if a is not None:
                    result[i] = ag.metrics(a)[:10]
            values.append(result)
        if label=="history":
            np.testing.assert_allclose(abs(values[0][:,0]-truth[:,0]),previous["history"][:,1,0],atol=1e-7)
            print("reported",bad,truth[bad,0],values[0][bad,0],values[1][bad,0])
        summarize(label,*values,truth)
        if label != 'history':
            holdout.append((*values,truth))
        np.savez(folder/(label+".npz"),p=p,before=values[0],after=values[1],truth=truth)
        ids = bad if label=="history" else np.arange(min(128,len(p)))
        probes.append(np.column_stack([p[ids],truth[ids,0],values[0][ids,0],values[1][ids,0]]))
        if label=="fine":
            compare(scene,p[:256],truth[:256,0])
    summarize("overall",*(np.vstack(rows) for rows in zip(*holdout)))
    a = np.vstack(probes)
    np.savez(folder/"probes.npz",p=a[:,:3],reported=len(bad),truth=a[:,3],before=a[:,4],after=a[:,5],
             labels=np.full((len(a),1),5),hit=np.ones(len(a),bool),worse=np.zeros(len(a),bool))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("root","unit","layers","history","previous","output"):
        parser.add_argument("--"+k,type=Path,required=True)
    parser.add_argument("--map",required=True)
    parser.add_argument("--seed",type=int,required=True)
    run(parser.parse_args())
