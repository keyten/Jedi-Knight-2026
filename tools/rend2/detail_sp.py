"""Prepare held-out outliers and peak triplets, then read hidden SP profiles."""
import argparse
from pathlib import Path
import numpy as np

from projects.relighting.motion_repair import peaks
from .campaign_profile_report import times, quant, read
from .grid_peaks_report import extract


def prepare(audit, history, output):
    if Path("build").resolve() not in output.resolve().parents:
        raise ValueError(output)
    for path in sorted(audit.glob("*.npz")):
        name = path.stem
        d = np.load(path)
        old = np.load(history/name/"probes.npz")
        hit = np.flatnonzero(peaks(old["labels"],d["motion"][:,0]))
        ids = (hit[:,None]+np.arange(-1,2)).flatten()
        p = np.vstack([d["outliers"][:,1:4],old["p"][ids]])
        target = output/name
        target.mkdir(parents=True)
        np.savez(target/"probes.npz",p=p,labels=np.full((len(p),1),5),
                 worse=np.zeros(len(p),bool),hit=np.ones(len(p),bool),
                 truth=old["truth"][ids,0],count=len(d["outliers"]))


def report(sp, probes, prefix):
    elapsed, gpu = [], []
    for file in sorted(probes.glob("*/probes.npz")):
        name = file.parent.name
        folder, = list(sp.glob(prefix+"*/home/base/maps/"+name+"/lighting/grid.od2"))
        log = read(sp,folder.parents[5].name)
        if "ObjectDirect split loaded:" not in log.split("BEGIN_"+name+"\n")[0].rsplit("Server Initialization",1)[-1]:
            raise ValueError(name)
        block = log.split("BEGIN_"+name+"\n")[1].split("END_"+name+"\n")[0]
        cpu, view, total, refined = times(block)
        elapsed.extend(cpu)
        gpu.extend(view)
        data = np.load(file)
        dc, steps = extract(log,name,data,np.arange(len(data["p"])))
        if not np.isfinite(dc).all() or not (steps>0).all():
            raise ValueError(name)
        print(name,total,refined,steps,dc,"route errors",dc[int(data["count"]):]-data["truth"])
    print("grid us",len(elapsed),quant(elapsed),"view ms",len(gpu),quant(gpu))


def crowd(sp, first):
    from .campaign_crowd import validate_receivers, samples, summary
    for mode,step in (("parent",8),("deep",1)):
        runs = []
        for n in (first,first+1):
            text = read(sp,mode+str(n))
            if "ObjectDirect split loaded:" not in text:
                raise ValueError("missing ObjectDirect")
            validate_receivers(text,True)
            runs.append(samples(text,"area",step))
        print(mode,summary({k:[x for run in runs for x in run[k]] for k in runs[0]}))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probes",type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare",type=Path,nargs=2)
    action.add_argument("--report",type=Path)
    action.add_argument("--crowd",action="store_true",help="read parent1/2 and deep1/2 in the given directory")
    parser.add_argument("--first",type=int,default=1,help="index of the first of two paired crowd runs")
    parser.add_argument("--prefix",default="map")
    args = parser.parse_args()
    if args.crowd:
        crowd(args.probes,args.first)
    elif args.prepare:
        prepare(*args.prepare,args.probes)
    else:
        report(args.report,args.probes,args.prefix)
