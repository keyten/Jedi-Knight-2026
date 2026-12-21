"""Verify paired SP captures and compare against the independent CPU audit."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from projects.relighting.campaign_points import cpu, digest
from projects.relighting.half_audit import summarize
from .campaign_profile_report import quant, times, read
from .grid_peaks_report import extract


def report(root, probes, name, od, rect, outliers=None):
    data = np.load(probes/name/"probes.npz")
    receipt = json.loads((od/name/"od.json").read_bytes())
    rx = json.loads((rect/name/"rect.json").read_bytes())
    results = []
    for case,field in (("base","before"),("rect","after")):
        log = read(root,case)
        path = root/case/"home/base/maps"/name/"lighting"
        cpu.require(digest(path/"grid.sh1")==receipt["layer"] and
                    digest(path/"grid.od2")==receipt["sha256"])
        cpu.require(("ObjectDirect split loaded: source %d,"%receipt["index"]) in log)
        if case=="rect":
            cpu.require(digest(path/"grid.rx1")==rx["sha256"] and
                        ("GridRect ready source=%d "%rx["index"]) in log and "GridRect gain 1 " in log)
        else:
            cpu.require("GridRect ready" not in log)
        dc,levels = extract(log,name,data,np.arange(len(data["p"])))
        results.append(dc[:,None])
        diff = abs(dc-data[field])
        block = log.split("BEGIN_"+name+"\n")[1].split("END_"+name+"\n")[0]
        us,ms,n,active = times(block)
        print(case,"step",np.unique(levels,return_counts=True),"reader delta",np.nanpercentile(diff,[50,95,100]))
        print("grid us",len(us),quant(us),"main ms",len(ms),quant(ms),"queries",n,active)
    n = int(data["reported"])
    if outliers:
        with outliers.open("x",newline="",encoding="utf8") as stream:
            writer = csv.writer(stream,lineterminator="\n")
            writer.writerow(["x","y","z","truth","cpu_before","cpu_after","sp_before","sp_after"])
            writer.writerows(np.column_stack((data["p"],data["truth"],data["before"],
                                              data["after"],*results))[:n])
    for label,part in (("reported",slice(0,n)),("unseen",slice(n,None))):
        truth = data["truth"][part,None]
        print("largest increase",np.max(abs(results[1][part]-truth)-abs(results[0][part]-truth)))
        summarize(label,results[0][part],results[1][part],data["truth"][part,None])
    print("difference of corrections",np.nanpercentile(abs((results[1]-results[0]).ravel()-
          (data["after"]-data["before"])),[50,95,100]))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root","probes","od","rect"):
        parser.add_argument(key,type=Path)
    parser.add_argument("name")
    parser.add_argument("--outliers",type=Path)
    report(**vars(parser.parse_args()))
