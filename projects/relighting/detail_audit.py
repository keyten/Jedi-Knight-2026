"""Independent replay of the physical campaign and a new spatial holdout."""
from pathlib import Path
import argparse
import csv
import numpy as np

from . import campaign_points as cp, full_motion
from .campaign_points import ag, bg, cpu
from .physical_audit import validation, load, errors
from .motion_repair import peaks


def probe(payload):
    name,args,manifest = payload
    scene = ag.Scene(name,args.root,args.layers/"maps",bg.bsp.archive_view(),None,manifest)
    physical = load(scene,args.base/"physical",name)
    detail = load(scene,args.layers,name)
    older = load(scene,args.history,name)
    history = args.history/name
    old = np.load(history/"probes.npz")
    v = np.load(history/"validation.npz")
    baseline = np.load(args.base/"audit"/(name+".npz"))
    excluded = set(map(tuple,np.vstack([old["p"],v["hold"],v["independent"],v["blind"]])))
    original = validation(scene,older,excluded,320127)
    excluded.update(map(tuple,original))
    fresh = validation(scene,physical,excluded,713441)
    pts = np.vstack((original,fresh))
    truth = ag.metrics(scene.trace(pts))
    base = errors(scene.reader(physical),pts,truth)
    np.testing.assert_allclose(base[:len(original)],baseline["fresh"][:,2],atol=1e-7)
    reader = scene.reader(detail)
    if args.fixture:
        from . import full_grid
        dest = args.output/name
        dest.mkdir()
        native = full_grid.replay(scene,args.layers/"maps"/name/"lighting",reader,dest,args.fixture)
        (dest/"native.json").write_bytes(cpu.encode(native))
    result = errors(reader,pts,truth)
    bad = baseline["fresh"][:,2,0]-baseline["fresh"][:,0,0]>.025
    # Include the ray/level attribution for each reported outlier.
    out = []
    for i in np.flatnonzero(bad):
        info = {}
        reader.sample(original[i],details=info)
        level = max(s["level"] for s in info["levels"] if s["finalWeight"]>0)
        out.append([i,*original[i],baseline["fresh"][i,0,0],base[i,0],result[i,0],128/(1<<level)])
    print(name,"outliers",np.asarray(out).round(7).tolist(),flush=True)
    labels = old["labels"]
    motion = baseline["motion"][:,2].copy()
    # All modified levels are contained within the parent lookup.
    mask = full_motion.active(scene.layout,physical,old["p"])
    for i in np.flatnonzero(mask):
        value = reader.sample(old["p"][i])
        motion[i] = ag.metrics(value)[0]-old["truth"][i,0] if value is not None else np.nan
    before = peaks(labels,baseline["motion"][:,2])
    after = peaks(labels,motion)
    np.savez(args.output/(name+".npz"),outliers=np.asarray(out).reshape(-1,8),
             history=np.stack([base[:len(original)],result[:len(original)]],1),
             fresh=np.stack([base[len(original):],result[len(original):]],1),
             motion=np.column_stack((baseline["motion"][:,2],motion)),
             peaks=np.array([before.sum(),after.sum()]),indices=np.flatnonzero(after))
    return name,before.sum(),after.sum()


def regressions(root, base, path):
    count, tot = 0, 0
    with path.open("x",newline="") as f:
        writer = csv.writer(f)
        writer.writerow(("map","id","x","y","z","calibrated","physical","detail","step"))
        for file in sorted(root.glob("*.npz")):
            with np.load(file) as data, np.load(base/"audit"/file.name) as prior:
                old = prior["fresh"][:,0,0]
                current = data["history"][:,1,0]
                tot += int(np.sum(current-old>.025))
                for i,x,y,z,a,b,c,h in data["outliers"]:
                    count += 1
                    writer.writerow((file.stem,int(i),*np.round([x,y,z,a,b,c],9),float(h) if h<1 else int(h)))
    print("vs calibrated",count,tot)


def report(root):
    data = [dict(np.load(p)) for p in sorted(root.glob("*.npz"))]
    print(len(data),"maps",sum(d["peaks"] for d in data))
    for key in ("history","fresh","motion"):
        arr = np.vstack([d[key] for d in data])
        if key=="motion":
            arr = abs(arr[:,:,None])
        ok = np.isfinite(arr[:,:,0])
        a = arr[ok.all(1)]
        diff = a[:,1,0]-a[:,0,0]
        print(key,len(diff),"lost/gained",sum(ok[:,0]&~ok[:,1]),sum(~ok[:,0]&ok[:,1]),
              "better/worse",sum(diff< -1e-6),sum(diff>1e-6),"large",sum(diff>.025),
              "MAE",a[:,:,0].mean(0),"p50/p95/max",np.percentile(a[:,:,0],[50,95,100],axis=0))


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("root","base","history","layers","output"):
        p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--workers",type=int,default=2)
    p.add_argument("--maps",nargs="+",required=True)
    p.add_argument("--fixture",type=Path)
    p.add_argument("--csv",type=Path)
    args = p.parse_args()
    cpu.require(Path("build").resolve() in args.output.resolve().parents)
    cp.dispatch(probe,args)
    report(args.output)
    if args.csv:
        regressions(args.output,args.base,args.csv)
