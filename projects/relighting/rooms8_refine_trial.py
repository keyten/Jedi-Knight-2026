"""Local regular-cell counterfactual. This does not build or modify a game layer."""
import argparse
import csv
import json
import time
import numpy as np
from .rooms8_field import OUT, ROOT, LAYERS, cpu, bg, cp, ag
from .rooms8_neighborhood import NEAR

TRIAL = OUT/"trial"
MAPS = ("academy1","hoth2","kor2","t1_fatal","t1_surprise","t2_dpred","t2_wedge","t3_hevil")


def grid(scene,p,h):
    origin = scene.layout[0]
    u = (p-origin)/h
    lo = np.floor(u)
    weights = np.prod(np.where(cpu.CORNERS, (u-lo)[:,None], 1-(u-lo)[:,None]),axis=-1)
    nodes,ix = np.unique((origin+(lo[:,None]+cpu.CORNERS)*h).reshape(-1,3),axis=0,return_inverse=True)
    keep, move = ag.place(scene.space,scene.g,nodes)
    xyz = nodes+move["delta"]
    ids = ix.reshape(-1,8)
    for i,j in zip(*np.nonzero(weights)):
        k = ids[i,j]
        if not keep[k] or not scene.visible(p[i],xyz[k]):
            weights[i,j] = 0.
    total = weights.sum(axis=1)
    used = np.unique(ids[weights>0])
    dc = np.zeros(len(nodes))
    if len(used):
        dc[used] = ag.metrics(scene.trace(xyz[used]))[:,0]
    v = (weights*dc[ids]).sum(axis=1)/np.maximum(total,1e-10)
    return v,total


def test(name,manifest):
    data = np.load(OUT/(name+".npz"))
    audit = np.load(NEAR/(name+".npz"))
    scene = ag.Scene(name,ROOT,LAYERS/"maps",bg.bsp.archive_view(),None,manifest)
    missing = cp.limit(np.flatnonzero(audit["clear"] & (data["status"]=="support")),64,1487)
    ids = np.r_[audit["ids"],missing]
    p = data["p"][ids]
    t = data["truth"][ids,0]
    g = data["final"][ids,0]
    rows = []
    for h in (32,8):
        dc,support = grid(scene,p,h)
        for j,i in enumerate(ids):
            prior = g[j]
            group = "missing" if np.isnan(prior) else "large" if abs(prior-t[j])>.05 else "other"
            # Interior-only synthetic level, no halo or disk correction.
            x = np.clip((support[j]-.25)/.25,0,1)
            mix = x*x*(3-2*x)
            result = dc[j] if group=="missing" else prior+mix*(dc[j]-prior)
            rows.append(dict(map=name,index=i,group=group,h=h,level=data["level"][i],
                             trace=t[j],prior=prior,support=support[j],
                             estimate=result if group!="missing" or support[j]>=.25 else np.nan))
    target = TRIAL/(name+".csv")
    temp = target.with_suffix(".partial")
    with temp.open("w",newline="") as f:
        w = csv.DictWriter(f,fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    temp.replace(target)
    print(name,len(ids),flush=True)


if __name__=="__main__":
    TRIAL.mkdir(exist_ok=True)
    manifest = json.loads((ROOT/"manifest.json").read_bytes())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subset",choices=["pilot","remaining","all"],default="all")
    mode = parser.parse_args().subset
    names = sorted(manifest) if mode=="all" else MAPS if mode=="pilot" else sorted(set(manifest)-set(MAPS))
    for name in names:
        if (TRIAL/(name+".csv")).exists() and (TRIAL/(name+".csv")).stat().st_size:
            continue
        while not (NEAR/(name+".npz")).exists():
            time.sleep(10)
        test(name,manifest)
