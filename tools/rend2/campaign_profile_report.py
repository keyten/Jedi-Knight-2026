"""Read CPU profiles and GPU timer queries from completed hidden sessions."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re

import numpy as np

from .grid_runtime_check import read
from .grid_peaks_report import compare
from .sun_crowd import POINTS
from projects.relighting.campaign_points import digest, cpu


def times(block):
    perf = block.split("PERF_BEGIN",1)[1].split("PERF_END",1)[0]
    cpu.require("GridStart " not in perf)
    frames = defaultdict(float)
    rows = re.findall(r"GridCpu (\d+) ([\d.]+) (\d+)",perf)
    for frame, us, active in rows:
        frames[int(frame)] += float(us)
    gpu = [float(v) for v in re.findall(r"Main View \d+: ([\d.]+)ms",perf)]
    cpu.require(len(rows)<8192 and len(gpu)>0)
    return list(frames.values()), gpu, len(rows), sum(int(r[2]) for r in rows)


def quant(values):
    return np.percentile(values,[50,95,99,100]).round(5).tolist() if len(values) else [None]*4


def campaign(args):
    results, samples = [], []
    for folder in sorted(args.layers.glob("*/full.json")):
        name = folder.parent.name
        path = "home/base/maps/"+name+"/lighting/"
        matches = list(args.sp.glob("*/"+path+"grid.od2"))
        receipt = json.loads((args.split/name/"od.json").read_bytes())
        matches = [p for p in matches if p.parents[5].name.startswith(("od","fresh"))
                   and digest(p.with_name("grid.sh1")) == receipt["layer"]]
        cpu.require(len(matches)==1 and digest(matches[0])==receipt["sha256"])
        log = read(args.sp,matches[0].parents[5].name)
        startup = log.split("BEGIN_"+name+"\n")[0].rsplit("Server Initialization",1)[-1]
        loaded = re.findall(r"ObjectDirect split loaded: source (-?\d+), (\d+) nodes, OD02, (\d+) bytes",startup)
        cpu.require(loaded and tuple(map(int,loaded[-1])) == (receipt["index"],receipt["base"]+receipt["extra"],
                                                            (receipt["base"]+receipt["extra"])*108))
        block = log.split("BEGIN_"+name+"\n")[1].split("END_"+name+"\n")[0]
        elapsed, gpu, queries, refined = times(block)
        probes = np.load(folder.parent/"probes.npz")
        dense = np.load(args.history/"dense"/(name+".npz"))
        prev = next(args.history.glob("sp/old*/"+path+"grid.sh1"))
        row, delta = compare(name,probes,dense,dict(old=read(args.history/"sp",prev.parents[5].name),current=log))
        row.update(queries=queries,refined=refined,gridFrames=len(elapsed),gpuFrames=len(gpu),
                   gridUs50=quant(elapsed)[0],gridUs95=quant(elapsed)[1],
                   viewMs50=quant(gpu)[0],viewMs95=quant(gpu)[1],
                   residuals=block.count("GridResidualSH 0 "))
        samples.append(delta)
        results.append(row)
    cpu.require(len(results)==34)
    with args.csv.open("w",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)
    print({k:sum(r[k] for r in results) for k in results[0] if isinstance(results[0][k],int)})
    errors = np.vstack(samples)
    print("paired",np.nanmean(abs(errors[np.isfinite(errors).all(1)]),axis=0))


def crowd(root):
    expected = {(x,y,z+.12) for x,y,z in POINTS}
    for case in ("small","big","split"):
        a,b = [],[]
        for d in sorted(root.glob(case+"[0-9]")):
            log = read(root,d.name)
            elapsed,gpu,queries,refined = times(log)
            frames = defaultdict(set)
            for trace in log.split("TRACE_BEGIN")[1:]:
                for item in trace.split("TRACE_END")[0].split("GridStart ")[1:]:
                    frame, entity, model, *xyz = item.splitlines()[0].split()
                    point = tuple(map(float,xyz))
                    if model=="0" and point in expected:
                        frames[int(frame)].add(point)
            cpu.require(frames and all(v==expected for v in frames.values()) and len(elapsed)==len(gpu))
            print(d.name,len(frames),len(elapsed),queries,refined,quant(elapsed),quant(gpu))
            a.extend(elapsed)
            b.extend(gpu)
        print(case,"grid us",quant(a),"main ms",quant(b))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("sp","history","layers","split","csv"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--crowd",action="store_true")
    args = parser.parse_args()
    crowd(args.sp) if args.crowd else campaign(args)
