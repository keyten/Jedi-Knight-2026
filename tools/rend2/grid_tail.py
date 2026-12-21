"""Attribute wall-clock tails to individual draws without clipping outliers."""
import argparse
from collections import defaultdict
import csv
from pathlib import Path
import re

import numpy as np

from .interior_profile import EDGE,actors,paired,read,rect_crowd,require,traces


def samples(text,group,edge,constant=None):
    paired(text,group,edge,True,constant)
    casts=re.findall(r"GridWork (\d+) (\S+) (\d+) (\d+) (\d+)",text)
    times=re.findall(r"GridActor (\d+) ([\d.]+) (\d+) (\S+)",text)
    require(len(casts)==len(times),"missing work counters")
    frames=defaultdict(list)
    peers=defaultdict(list)
    for (frame,key,collisions,misses,cycles),(index,us,_,actor) in zip(casts,times):
        require((frame,key)==(index,actor),"unpaired work counters")
        if key in group:
            require(int(cycles)>0,"thread clock unavailable")
            sample=(float(us),int(cycles),int(collisions),int(misses))
            policy=int(frame)%4 in (1,2) if constant is None else constant
            peers[key,policy].append(sample)
            frames[int(frame)].append(((key,policy),sample))
    typical={key:tuple(np.median(values,axis=0)) for key,values in peers.items()}
    return {f:[row+typical[key] for key,row in values] for f,values in frames.items()}


def summarize(case,frames,constant=None):
    for f,values in sorted(frames.items()):
        data=np.array(values)
        slow=data[data[:,0].argmax()]
        us,cycles,casts,misses=data[:,:4].sum(axis=0)
        yield dict(case=case,frame=f,enabled=int(f%4 in (1,2) if constant is None else constant),ms=us/1000,
                   Mcycles=cycles/1e6,casts=int(casts),misses=int(misses),
                   slowMs=slow[0]/1000,slowMcycles=slow[1]/1e6,
                   slowCasts=int(slow[2]),slowMisses=int(slow[3]),
                   usualMs=slow[4]/1000,usualMcycles=slow[5]/1e6,
                   usualCasts=slow[6],usualMisses=slow[7])


def report(output,edge,cases,reference=None,steady=False):
    rows=[]
    positions=np.array(EDGE if edge else rect_crowd.POINTS)
    deltas=[]
    for case in cases:
        log=read(output,case)
        require("GridBaseMismatch" not in log and "GridOcclusion ready" in log and
                "ObjectDirect split loaded" in log and (edge or "GridRect ready" in log),"layer or ray")
        if reference:
            require(traces(reference,case,edge)==traces(output,case,edge),"lighting "+case)
        before,rest=log.split("PERF_BEGIN")
        perf,after=rest.split("PERF_END")
        a,b=[actors(x.split("TRACE_BEGIN")[1].split("TRACE_END")[0],positions,edge) for x in (before,after)]
        require(a==b,"actors moved")
        constant=case.startswith("on") if steady else None
        if steady:
            require(case.startswith(("on","off")),"use on/off case names")
            require(traces(output,case,edge)==traces(output,cases[0],edge),"steady trace changed")
        frames=samples(perf,a,edge,constant)
        rows.extend(summarize(case,frames,constant))
        if steady:
            continue
        delta=paired(perf,a,edge,True)[2]/1000
        deltas.extend(delta)
        print(case,"delta ms",np.median(delta))
    if deltas:
        print("ABBA",len(deltas),np.percentile(deltas,[5,50,95,100]))
    for mode in (0,1):
        group=[r for r in rows if r["enabled"]==mode]
        print("on" if mode else "off",len(group))
        for key in ("ms","Mcycles","casts","misses","slowMs","slowMcycles"):
            print(key,np.percentile([r[key] for r in group],[50,95,99,100]))
        print("worst",max(group,key=lambda r:r["ms"]))
    with (output/("edge.csv" if edge else "control.csv")).open("w",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=rows[0],lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("cases",nargs="+")
    parser.add_argument("--edge",action="store_true")
    parser.add_argument("--reference",type=Path)
    parser.add_argument("--steady",action="store_true")
    report(**vars(parser.parse_args()))
