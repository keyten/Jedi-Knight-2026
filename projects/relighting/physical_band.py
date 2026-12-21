"""Independent energy audit on both sides of the previous fine footprint."""
import argparse
from pathlib import Path

import numpy as np

from . import campaign_points as cp
from .campaign_points import ag, bg, cpu
from .physical_audit import load


def sample(scene, reader, points):
    solar = sun_dc(reader)
    rows = np.full((len(points),3),np.nan)
    for i,q in enumerate(points):
        detail = {}
        value = reader.sample(q,details=detail)
        if value is None:
            continue
        level = detail["levels"][-1]
        fraction = level["finalWeight"] if level["level"]==4 else 0.
        rows[i] = ag.metrics(value)[0], value[27:]@solar, fraction
    return rows


def sun_dc(reader):
    return ag.metrics(reader.sun.sh)[:,0] if reader.sun else np.zeros(4)


def probe(payload):
    name,args,manifest = payload
    scene = ag.Scene(name,args.root,args.layers/"maps",bg.bsp.archive_view(),None,manifest)
    previous = load(scene,args.previous,name)
    current = load(scene,args.layers,name)
    old, new = [set(layer[0][-1][1]) for layer in (previous,current)]
    rng = np.random.default_rng(961901)
    points, tags = [], []
    for tag,cells in enumerate([old,new-old]):
        keys = sorted(cells)
        for j in rng.permutation(len(keys))[:384]:
            q = np.array(keys[j])+rng.uniform(0,8,3)
            if scene.valid(q):
                points.append(q)
                tags.append(tag)
    ref = scene.trace(np.asarray(points))
    before = sample(scene,scene.reader(previous),points)
    reader = scene.reader(current)
    after = sample(scene,reader,points)
    truth = np.column_stack((ag.metrics(ref)[:,0],ref[:,27:]@sun_dc(reader)))
    np.savez(args.output/(name+".npz"),tag=tags,old=before,new=after,truth=truth)
    return name,len(points)


def report(root):
    ds = [dict(np.load(p)) for p in sorted(root.glob("*.npz"))]
    tag = np.concatenate([d["tag"] for d in ds])
    a,b,t = [np.vstack([d[k] for d in ds]) for k in ("old","new","truth")]
    print("maps",len(ds))
    for i,label in enumerate(("footprint","outer")):
        valid = (tag==i)&np.isfinite(a[:,0]+b[:,0])
        print(label,valid.sum(),"lost",np.sum((tag==i)&np.isfinite(a[:,0])&~np.isfinite(b[:,0])))
        for x in (a,b):
            dc, direct = (x[valid,:2]-t[valid]).T
            print("fine mix, total / disk / rest MAE",x[valid,2].mean(),np.abs(dc).mean(),
                  np.abs(direct).mean(),np.abs(dc-direct).mean())


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("root","layers","previous","output"):
        p.add_argument("--"+key,type=Path,required=True)
    p.add_argument("--maps",nargs="+",required=True)
    p.add_argument("--workers",type=int,default=2)
    args = p.parse_args()
    cpu.require(Path("build").resolve() in args.output.resolve().parents)
    cp.dispatch(probe,args)
    report(args.output)
