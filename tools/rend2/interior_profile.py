"""Require actual recovery at each of 24 actors and compare matched ABBA frames."""
import argparse
from collections import defaultdict
import re
from pathlib import Path

import numpy as np

from .interior_crowd import EDGE,rect_crowd,read,require


def actors(text,positions,edge):
    frames=defaultdict(dict)
    for row in text.split("GridStart ")[1:]:
        frame,key,model,*xyz=row.splitlines()[0].split()
        if model!="0" or not np.any(np.max(abs(positions-np.array(xyz,float)),axis=1)<.008):
            continue
        require(("GridRecovery " in row)==edge and re.search(r"GridEnd "+frame+r" [^\n]* 1\n",row),
                "unexpected search or rejection "+str(xyz))
        require(key not in frames[frame],"duplicate actor")
        frames[frame][key]=tuple(xyz)
    require(len(frames)==3,"missing trace")
    group=next(iter(frames.values()))
    require(len(group)==24 and len(set(group.values()))==24 and all(f==group for f in frames.values()),
            "incomplete actor set")
    return group


def paired(text,group,edge,visibility=False,constant=None):
    modes,frames={},defaultdict(dict)
    searches=re.findall(r"GridSearch (\d+) (\S+) (\d+) (\d+) (\d+)",text)
    times=re.findall(r"GridActor (\d+) ([\d.]+) (\d+) (\S+)",text)
    require(0<len(searches)==len(times)<16384 and "GridStart " not in text,"invalid sample count")
    for (frame,key,mode,tries,accepted),(index,us,refined,actor) in zip(searches,times):
        require((frame,key)==(index,actor),"unpaired actor")
        if key not in group:
            continue
        f=int(frame)
        enabled=(f%4 in (1,2)) if constant is None else constant
        require(int(mode)==enabled and (int(tries)>0)==(edge and (enabled or visibility)),"wrong search")
        require(int(accepted)==int(refined)==(enabled or visibility or not edge),"wrong support")
        require(key not in frames[f],"duplicate NPC")
        frames[f][key]=float(us)
        modes[f]=enabled
    ids=sorted(frames)
    require(len(ids)==128 and ids==list(range(ids[0],ids[0]+128)) and
            all(set(frames[i])==set(group) for i in ids),"incomplete profile")
    totals=np.array([sum(frames[i].values()) for i in ids])
    on=np.array([modes[i] for i in ids])
    delta=[]
    for i in ids:
        if constant is None and i%4==0 and i+3<=ids[-1]:
            a,b,c,d=totals[i-ids[0]:i-ids[0]+4]
            delta.append((b+c-a-d)/2)
    return totals[~on],totals[on],np.array(delta)


def traces(output,case,edge):
    from .occlusion_report import signature
    log=read(output,case)
    positions=np.array(EDGE if edge else rect_crowd.POINTS)
    samples=defaultdict(list)
    for part in log.split("TRACE_BEGIN")[1:]:
        text=part.split("TRACE_END")[0]
        group=actors(text,positions,edge)
        for row in text.split("GridStart ")[1:]:
            _,key,model,*xyz=row.splitlines()[0].split()
            if model=="0" and group.get(key)==tuple(xyz):
                body=row.split("GridEnd ")[0]
                samples[tuple(xyz)].append(signature(body)+re.findall(
                    r"(?:GridRecovery|GridRect|RefineStep|ObjectDirect|SunArea) [^\n]+",body))
    require(len(samples)==24 and all(len(v)==6 and all(v) for v in samples.values()),"missing comparison")
    return samples


def report(output,edge,cases,visibility=False,reference=None):
    results=[]
    positions=np.array(EDGE if edge else rect_crowd.POINTS)
    for case in cases:
        if reference:
            require(traces(reference,case,edge)==traces(output,case,edge),"lighting changed "+case)
        log=read(output,case)
        require("GridOcclusion ready" in log and "ObjectDirect split loaded" in log and
                (edge or "GridRect ready" in log),"missing layer")
        before,rest=log.split("PERF_BEGIN")
        perf,after=rest.split("PERF_END")
        a,b=[actors(x.split("TRACE_BEGIN")[1].split("TRACE_END")[0],positions,edge) for x in (before,after)]
        require(a==b,"actors moved")
        r=paired(perf,a,edge,visibility)
        print(case,"median us",*[np.median(v) for v in r])
        results.append(r)
    for label,samples in zip(("off","on","paired delta"),zip(*results)):
        values=np.concatenate(samples)
        print(label,len(values),np.percentile(values,[5,50,95,100]))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("cases",nargs="+")
    parser.add_argument("--edge",action="store_true")
    parser.add_argument("--visibility",action="store_true")
    parser.add_argument("--reference",type=Path)
    report(**vars(parser.parse_args()))
