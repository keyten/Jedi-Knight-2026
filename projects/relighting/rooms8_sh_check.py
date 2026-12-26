"""Independent route checks after the full bake, without changing scene or SH."""
import csv
import json
import time
import numpy as np
from .rooms8_campaign import BASE,ROOT,ag,bg,cpu,digest
from .physical_audit import load
from .rooms8_sp import poses
from .support_audit import CASES

def check(name,manifest,files):
    src=BASE/json.loads((BASE/"split"/name/"verified.json").read_bytes())["stage"]
    scene=ag.Scene(name,ROOT,src/"maps",files,None,manifest)
    reader=scene.reader(load(scene,src,name))
    places={"rooms8":list(dict.fromkeys(tuple(p[:3]) for p in poses(name)))}
    if name in CASES:
        places["10A"]=CASES[name]
    if name=="t1_fatal":
        places["11"]=[[-768,128,4848],[-3744.5,2911.5,4696],[-288.5,223.5,4856]]
    if name=="t1_inter":
        places["bounds"]=[[-192,-696,h] for h in (120,127,128,132)]
    rows=[]
    for group,points in places.items():
        points=np.asarray(points,float)
        truth=ag.metrics(scene.trace(points))[:,0]
        for p,dc in zip(points,truth):
            info={}
            v=reader.sample(p,details=info)
            base=reader.sample(p,depth=0)
            def value(t):
                return None if t is None else float(ag.metrics(t)[0])
            rows.append(dict(map=name,group=group,x=p[0],y=p[1],z=p[2],valid=bool(scene.valid(p)),
                             trace=dc,base=value(base),final=value(v),
                             levels=json.dumps([(r["level"],r.get("support"),r.get("finalWeight")) for r in info.get("levels",[])])))
    return rows

def main():
    manifest=json.loads((ROOT/"manifest.json").read_bytes())
    files=bg.bsp.archive_view()
    dest=BASE/"audit"
    dest.mkdir(exist_ok=True)
    pending=set(manifest)
    while pending:
        ready=sorted(n for n in pending if (BASE/"split"/n/"verified.json").exists())
        if not ready: time.sleep(30)
        for name in ready:
            path=dest/(name+".csv")
            if path.exists() and path.stat().st_mtime>(BASE/"split"/name/"verified.json").stat().st_mtime and len(path.read_text().splitlines())>=3:
                pending.remove(name)
                continue
            rows=check(name,manifest,files)
            with path.open("w",newline="") as f:
                w=csv.DictWriter(f,fieldnames=rows[0].keys())
                w.writeheader()
                w.writerows(rows)
            print(name,len(rows),flush=True)
            pending.remove(name)
    with (BASE/"controls.csv").open("w",newline="") as f:
        for i,name in enumerate(sorted(manifest)):
            with (dest/(name+".csv")).open(newline="") as src:
                if i:next(src)
                f.write(src.read())

if __name__=="__main__":
    main()
