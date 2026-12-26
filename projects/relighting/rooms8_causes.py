"""Attribute signed DC errors to incident components in the actual SH1 stencil."""
import csv
import json
import time
import numpy as np
from .rooms8_field import OUT, ROOT, LAYERS, load, ag, bg, cpu
from .rooms8_neighborhood import NEAR

CAUSES = OUT/"causes"


def examples(data, near):
    truth = data["truth"][:,0]
    error = abs(data["final"][:,0]-truth)
    delta = error-abs(data["base"][:,0]-truth)
    points = data["p"]
    chosen = {}
    for key,metric,limit,mask in [
            ("near",error,4,near["near"]), ("floor",error,6,near["clear"]),
            ("worse",delta,3,near["clear"]), ("better",-delta,3,near["clear"]),
            ("control",error,5,data["group"]==5)]:
        count = 0
        for i in np.argsort(-metric):
            if not np.isfinite(metric[i]) or metric[i]<=.005:
                break
            if not mask[i] or (key!="control" and any(np.linalg.norm(points[i]-points[j])<160 for j in chosen)):
                continue
            chosen[i] = key
            count += 1
            if count>=limit:
                break
    return chosen


def causes(name,manifest):
    data = np.load(OUT/(name+".npz"))
    chosen = examples(data,np.load(NEAR/(name+".npz")))
    if not chosen:
        (CAUSES/(name+".csv")).write_text("")
        return
    scene = ag.Scene(name,ROOT,LAYERS/"maps",bg.bsp.archive_view(),None,manifest)
    reader = scene.reader(load(scene,LAYERS,name))
    points, rows, weights = [], [], []
    for i,group in chosen.items():
        p = data["p"][i]
        info = {}
        actual = ag.metrics(reader.sample(p,details=info))[0]
        np.testing.assert_allclose(actual,data["final"][i,0],atol=1e-8)
        start = len(points)
        points.append(p)
        weights.append(-1.)
        correction = 0.
        levels = []
        for step in info["levels"]:
            mix = step["finalWeight"]
            if mix<=0:
                continue
            levels.append((step["step"][0],round(mix,4)))
            if step["resolvedDisk"] is not None:
                diff = np.subtract(step["resolvedDisk"],step["interpolatedDisk"])
                correction += mix*((diff@reader.sun.sh)[:3]@ag.Y)*.2820947918e-4
            for c in step["corners"]:
                if c["normalized"]>0:
                    points.append(c["end"])
                    weights.append(c["normalized"]*mix)
        rows.append((i,group,start,len(points),correction,levels))
    p = np.array(points)
    weights = np.array(weights)
    src = scene.scene
    env = src["environment"]
    def direct(sources,environment):
        s = dict(src,sources=sources,environment=environment)
        return (bg.illuminate(scene.g,s,scene.cookies,p)[:,0]@ag.Y)*.2820947918e-4
    sun = direct([],dict(env,dome=None))
    dome = direct([],dict(env,directional=None))
    local = np.array([direct([s],dict(env,directional=None,dome=None)) for s in src["sources"]]).reshape(-1,len(p))
    full = ag.metrics(scene.trace(p))[:,0]
    bounce = full-sun-dome-local.sum(axis=0)
    result = []
    for i,group,start,end,correction,levels in rows:
        k = slice(start,end)
        w = weights[k]
        np.testing.assert_allclose(w.sum(),0,atol=1e-8)
        val = data["final"][i,0]
        ref = data["truth"][i,0]
        np.testing.assert_allclose(full[start],ref,atol=1e-7)
        lamps = local[:,k]@w
        parts = dict(disk=sun[k]@w+correction,sky=dome[k]@w,local=lamps.sum(),bounce=bounce[k]@w)
        closure = val-ref-sum(parts.values())
        cpu.require(abs(closure)<1e-5)
        best = int(np.argmax(abs(lamps))) if lamps.size else None
        light = src["sources"][best] if best is not None and abs(lamps[best])>1e-6 else None
        result.append(dict(map=name,index=i,group=group,x=p[start,0],y=p[start,1],z=p[start,2],
            trace=ref,grid=val,error=val-ref,levels=json.dumps(levels),**parts,closure=closure,
            dominant=max(parts,key=lambda x:abs(parts[x])),lamp=light["id"] if light else "",
            shape=light["emitter"]["kind"] if light else "",lampError=lamps[best] if light else 0.))
    with (CAUSES/(name+".csv")).open("w",newline="") as f:
        w = csv.DictWriter(f,fieldnames=result[0].keys())
        w.writeheader()
        w.writerows(result)
    print(name,len(rows),result[0]["dominant"],result[0]["lamp"],flush=True)


if __name__ == "__main__":
    CAUSES.mkdir(exist_ok=True)
    manifest = json.loads((ROOT/"manifest.json").read_bytes())
    todo = {n for n in manifest if not (CAUSES/(n+".csv")).exists()}
    while todo:
        ready = [n for n in sorted(todo) if (NEAR/(n+".npz")).exists()]
        if not ready:
            time.sleep(10)
        for n in ready:
            causes(n,manifest)
            todo.remove(n)
