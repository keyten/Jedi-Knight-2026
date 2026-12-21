"""Require identical actors before/after profiling and verify OC01 versus CPU."""
import argparse
from collections import defaultdict, Counter
import csv
from pathlib import Path
import re

import numpy as np

from .grid_runtime_check import read
from .grid_peaks_report import extract
from .rect_crowd import NAME, POINTS


def require(ok,message):
    if not ok:
        raise ValueError(message)


def actors(section,rect):
    frames = defaultdict(dict)
    for item in section.split("GridStart ")[1:]:
        head,body = item.split("\n",1)
        frame,key,model,*coords = head.split()
        p = tuple(map(float,coords))
        if p not in POINTS:
            continue
        step = re.search(r"RefineSelected (\S+)",body)
        gain = re.findall(r"GridRect gain (\S+)",body)
        require(model=="0" and step and float(step[1]) in (.25,.5,1) and
                re.search(r"GridEnd "+frame+r" [^\n]* 1\n",body),"missing refinement")
        require((len(gain)==1 and float(gain[0])>.99) if rect else not gain,"wrong RX01 gain")
        require(key not in frames[frame],"duplicate NPC")
        frames[frame][key] = (p,float(step[1]))
    require(len(frames)==3,"short trace")
    first = next(iter(frames.values()))
    require(len(first)==24 and set(p for p,_ in first.values())==set(POINTS)
            and all(row==first for row in frames.values()),"incomplete crowd")
    return first


def measure(log,case):
    before,rest = log.split("PERF_BEGIN")
    perf,after = rest.split("PERF_END")
    rows = [actors(section.split("TRACE_BEGIN")[1].split("TRACE_END")[0],case[0]!="a")
            for section in (before,after)]
    require(rows[0]==rows[1],"actors changed")
    data = re.findall(r"GridActor (\d+) ([\d.]+) (\d+) (\S+)",perf)
    main = [float(v) for v in re.findall(r"Main View \d+: ([\d.]+)ms",perf)]
    total = defaultdict(float)
    groups = defaultdict(dict)
    for frame,us,refined,key in data:
        total[frame] += float(us)
        if key in rows[0]:
            require(key not in groups[frame] and refined=="1","invalid actor sample")
            groups[frame][key] = float(us)
    require(len(data)<16384 and "GridStart" not in perf and len(main)==len(total)>=100,"bad profile")
    full = [list(row.values()) for row in groups.values() if len(row)==24]
    require(len(full)>=len(total)*.9,"too few full frames")
    print(case,len(total),len(full),Counter(step for _,step in rows[0].values()))
    return dict(npcUs=np.ravel(full),groupUs=np.sum(full,axis=1),gridUs=list(total.values()),mainMs=main)


def report(root,rect,cases,outliers=None):
    probes = np.load(rect/"check"/NAME/"probes.npz")
    results = defaultdict(lambda:defaultdict(list))
    reference = {}
    for case in cases:
        mode = case[0]
        log = read(root,case)
        require(("GridOcclusion ready" in log)==(mode!="b") and
                ("GridRect ready" in log)==(mode!="a") and "ObjectDirect split loaded" in log,
                "inconsistent layers")
        dc,_ = extract(log,NAME,probes,np.arange(len(probes["p"])))
        cpu = probes["before" if mode=="a" else "after"]
        err = abs(dc-cpu)
        require(np.isfinite(err).all() and (mode=="b" or err.max()<1e-5),"CPU mismatch")
        print(case,"errors >1e-5",sum(err>1e-5),"max",err.max())
        if mode in reference:
            np.testing.assert_allclose(dc,reference[mode],rtol=0,atol=1e-6)
        reference[mode] = dc
        for k,v in measure(log,case).items():
            results[mode][k].extend(v)
    for mode,stats in results.items():
        for k,v in stats.items():
            print(mode,k,len(v),np.percentile(v,[50,95,100]))
    if outliers:
        bad = abs(reference["b"]-probes["after"])>1e-5
        with outliers.open("x",newline="") as stream:
            writer = csv.writer(stream,lineterminator="\n")
            writer.writerow(["index","x","y","z","truth","cpu","collision","oc01"])
            writer.writerows(np.column_stack((np.arange(len(bad)),probes["p"],probes["truth"],
                                              probes["after"],reference["b"],reference["c"]))[bad])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("rect",type=Path)
    parser.add_argument("cases",nargs="+")
    parser.add_argument("--outliers",type=Path)
    report(**vars(parser.parse_args()))
