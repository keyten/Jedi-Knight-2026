"""Calibrate on a promoted holdout with CPU and actual SP visibility constraints."""
import argparse
import json
import shutil
import time
from pathlib import Path

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import csr_matrix, eye, hstack

from . import full_grid, motion_repair as mr
from .campaign_points import ag, bg, cpu, digest, write
from tools.rend2.grid_peaks_fit import observations, weights


def solve(rows, energy, extended=False):
    # Bound each vertex's change in non-solar DC. Minimize total absolute gain
    # and penalize interval violations before energy changes.
    keys = sorted({k for w, e, lim in rows if abs(e) > lim for k in w})
    if not keys:
        return {}
    affected = set(keys)
    if extended:
        keys = sorted(affected | {k for w,_,_ in rows if affected.intersection(w) for k in w})
    index = {k:i for i, k in enumerate(keys)}
    rr, cc, vv, bounds = [], [], [], []
    for w, err, lim in rows:
        if not np.isfinite(err+lim):
            continue
        for k, a in w.items():
            if k in index:
                rr.append(len(bounds))
                cc.append(index[k])
                vv.append(a*energy[k])
        if rr and rr[-1] == len(bounds):
            bounds.append([lim-err, lim+err])
    m, n = len(bounds), len(keys)
    matrix = csr_matrix((vv, (rr, cc)), shape=(m, n))
    from scipy.sparse import vstack
    A = vstack([hstack([matrix,-matrix,-eye(m)]), hstack([-matrix,matrix,-eye(m)])])
    if not extended:
        result = linprog(np.r_[np.ones(2*n), np.full(m,1e7)], A_ub=A,
                         b_ub=np.array(bounds).T.ravel(), bounds=(0.,.45))
    else:
        result = linprog(np.r_[np.tile(np.maximum(.0003,energy[keys]),2), np.full(m, 1e7)], A_ub=A,
                     b_ub=np.array(bounds).T.ravel(), bounds=[(0.,max(.45, .01/max(1e-9,energy[k]))) for k in keys]+[(0.,1.)]*n+[(0.,None)]*m)
    cpu.require(result.success)
    return dict(zip(keys, result.x[:n]-result.x[n:2*n]))


def positions(d):
    labels, spike, worse = d["labels"], d["peak"], d["worse"]
    affected = np.isin(labels[:, 2], labels[spike, 2])
    crossing = (labels[:, 0] == 5) & (abs(d["new"][:, 0]-d["truth"][:, 0]) > .009)
    return np.unique(d["p"][spike | worse | (crossing & (affected | (spike.sum() >= 3)))], axis=0)


def build(payload):
    name, args, manifest = payload
    start = time.perf_counter()
    dest = args.output/name
    folder = args.output/"maps"/name/"lighting"
    folder.parent.parent.mkdir(parents=True, exist_ok=True)
    source = args.source
    shutil.copytree(source/name, dest)
    shutil.copytree(source/"maps"/name/"lighting", folder)
    scene_file = name+".lightscene.json"
    shutil.copyfile(source/"maps"/scene_file, args.output/"maps"/scene_file)
    record = json.loads((dest/"full.json").read_bytes())
    path = folder/"grid.sh1"
    prior = args.original/"maps"/name/"lighting/grid.sh1"
    cpu.require(digest(path)==record["layer"] and digest(prior)==record["previous"])
    data = json.loads(path.read_bytes())
    data.pop("sha256")
    scene = ag.Scene(name,args.root,args.output/"maps",bg.bsp.archive_view(),None,manifest)
    probes = dict(np.load(dest/"probes.npz"))
    p, truth, base = [probes[k] for k in ("p","truth","base")]
    current, before, records = mr.sample(scene,data,path,p,base,weights=True)
    training = positions(probes)
    lookup = {tuple(q) for q in p}
    def valid(points):
        return np.array([q for q in points if scene.valid(q) and tuple(q) not in lookup]).reshape(-1,3)
    hold = valid(training+[2.125,-1.625,1.375])
    lookup.update(map(tuple,hold))
    independent = valid(training+np.random.default_rng(451).uniform(-6,6,training.shape))
    def eval_points(reader, points):
        values = [reader.sample(q) for q in points]
        return np.array([ag.metrics(v)[:10] if v is not None else np.full(10,np.nan)
                         for v in values]).reshape(-1,10)
    def trace(points):
        return ag.metrics(scene.trace(points))[:,:10] if len(points) else np.empty((0,10))
    target, test = trace(hold), trace(independent)
    prev = scene.reader(cpu.load(prior,scene.identity,scene.layout,scene.coarse,
                                 cpu.sha(cpu.encode(json.loads(prior.read_bytes())["settings"]))))
    bound = abs(eval_points(prev,hold)-target)
    del prev
    old_test = abs(eval_points(current,independent)-test)
    old = abs(eval_points(current,hold)-target)
    mask = np.isfinite(old[:,0]+bound[:,0])
    np.testing.assert_allclose(np.stack([bound[mask],old[mask]],axis=1),
                               np.load(dest/"hold.npz")["errors"],atol=1e-8)
    nbad = int((old[:,0]>bound[:,0]+1e-6).sum())
    nodes = sorted(data["nodes"],key=lambda r:r[:3])
    index = {tuple(v[:3]):i for i,v in enumerate(nodes)}
    values = np.array([v[6:33] for v in nodes])
    if current.sun:
        values -= np.array([v[33:] for v in nodes]) @ current.sun.sh
    energy = ag.metrics(values)[:,0]
    def stencil(corners):
        w = {}
        for q,a in corners:
            if q in index:
                i = index[q]
                w[i] = w.get(i,0.)+a
        return w
    rows = []
    if nbad:
        for q, ref, limit in zip(hold,target,bound):
            info = {}
            val = current.sample(q,details=info)
            if val is None or not np.isfinite(limit[0]):
                continue
            w = stencil((tuple(c["xyz"]), level["finalWeight"]*c["normalized"])
                        for level in info["levels"] if level["finalWeight"] > 0
                        for c in level["corners"] if c["normalized"] > 0)
            err = ag.metrics(val)[0]-ref[0]
            rows.append((w,err,min(limit[0]+2e-7,abs(err)+.001)))
        for i, (_, corners) in records.items():
            err = before[i,0]-truth[i,0]
            rows.append((stencil(corners),err,min(abs(base[i,0]-truth[i,0])+8e-7,abs(err)+.0004)))
        dense = np.load(args.dense/(name+".npz"))
        for tag in ("check","final","new"):
            if list(args.sp.glob(tag+"*/home/base/maps/"+name+"/lighting/grid.sh1")):
                break
        origin, _, h0 = observations(args.sp,"old",name,probes,dense)
        error, blocks, h1 = observations(args.sp,tag,name,probes,dense)
        cpu.require(h0==record["previous"] and h1==record["layer"])
        for err, limit, block in zip(error,abs(origin),blocks):
            rows.append((weights(block),err,min(limit+6e-7,abs(err)+.0004)))
    gain = solve(rows,energy)
    def shift(w):
        return sum(amount*energy[k]*gain.get(k,0.) for k,amount in w.items())
    if any(abs(e+shift(w))>lim+2e-7 for w,e,lim in rows):
        gain = solve(rows,energy,True)
    # Bound localized corrections on shared vertices. Retain the simple solution
    # unless a neighbour regresses or the peak change exceeds .04 scene units.
    regress = any(abs(e+shift(w))>abs(e)+1e-6 for w,e,_ in rows[:int(mask.sum())])
    if regress or any(abs(g*energy[k])>.04 for k,g in gain.items()):
        constraints = [(w,err,min(limit,abs(err)+2e-7)) if i<int(mask.sum()) else (w,err,limit)
                       for i,(w,err,limit) in enumerate(rows)]
        # Unit vectors constrain the maximum change per vertex. Find the
        # smallest feasible bound, keeping all CPU and SP intervals intact.
        fixed = sorted({k for w,e,lim in constraints if abs(e)>lim for k in w})
        nearby = set(fixed)
        nearby.update(k for w,_,_ in constraints if set(fixed).intersection(w) for k in w)
        for cap in (.002,.004,.008,.016,.032,.064,.128):
            problem = constraints+[({k:1.},0.,cap) for k in sorted(nearby)]
            trial = solve(problem,energy,True)
            if all(abs(e+sum(wt*energy[k]*trial.get(k,0.) for k,wt in w.items()))<=limit+1e-7
                   for w,e,limit in problem if np.isfinite(limit+e)):
                gain = trial
                break
    for i,g in gain.items():
        if g:
            nodes[i][6:33] = (nodes[i][6:33]+g*values[i]).astype("f").tolist()
    del records,current
    if gain:
        data["settings"]["motion"]["calibration"] = record["layer"]
    reader, final, _ = mr.sample(scene,data,path,p,base)
    new = abs(eval_points(reader,hold)-target)
    new_test = abs(eval_points(reader,independent)-test)
    np.savez(dest/"validation.npz",hold=hold,original=bound,before=old,after=new,
             independent=independent,testBefore=old_test,testAfter=new_test)
    err = final[:,0]-truth[:,0]
    delta = abs(err)-abs(base[:,0]-truth[:,0])
    report = dict(old=nbad,left=int((new[:,0]>bound[:,0]+1e-6).sum()),
                  lost=int((mask & ~np.isfinite(new[:,0])).sum()), changed=sum(bool(g) for g in gain.values()),
                  peaks=int(mr.peaks(probes["labels"],err).sum()),worse=int((delta>1e-6).sum()))
    print(name,report,flush=True)
    if gain:
        record["native"] = full_grid.replay(scene,folder,reader,dest,args.fixture)
    record["calibration"] = report
    record["parent"] = record["layer"]
    record.update(layer=digest(path),settings=cpu.sha(cpu.encode(data["settings"])),
                  calibrationSeconds=time.perf_counter()-start)
    record["stats"][-1]["bytes"] = path.stat().st_size
    record["motion"].update(peaks=report["peaks"],worse=report["worse"],better=int((delta < -1e-6).sum()),
                            maxWorse=float(np.nanmax(delta)))
    np.savez(dest/"result.npz",final=final,candidate=before)
    np.savez(dest/"hold.npz",errors=np.stack([bound[mask],new[mask]],axis=1))
    write(dest/"full.json",cpu.encode(record))
    return name,"done"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("source","original","root","sp","dense","fixture","output"):
        parser.add_argument("--"+k,type=Path,required=True)
    parser.add_argument("--workers",type=int,default=3)
    parser.add_argument("--maps",nargs="+",required=True)
    args = parser.parse_args()
    cpu.require(Path("build").resolve() in args.output.resolve().parents and len(set(args.maps))==len(args.maps))
    full_grid.cp.dispatch(build,args)
