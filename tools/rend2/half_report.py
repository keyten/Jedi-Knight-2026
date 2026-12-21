"""Read paired hidden SP logs, checking that both bound OD02 layers loaded."""
import argparse
import json
from pathlib import Path
import re

import numpy as np

from projects.relighting.campaign_points import cpu, digest
from projects.relighting.half_audit import summarize
from .campaign_profile_report import quant, times, read
from .grid_peaks_report import extract


def report(root, probes, name, unit, half, prefix):
    data = np.load(probes/name/"probes.npz")
    results = []
    for case,field,od in (("unit","before",unit),("half","after",half)):
        log = read(root,prefix+case)
        path = root/(prefix+case)/"home/base/maps"/name/"lighting"
        receipt = json.loads((od/name/"od.json").read_bytes())
        cpu.require(digest(path/"grid.sh1")==receipt["layer"] and
                    digest(path/"grid.od2")==receipt["sha256"])
        split = re.findall(r"ObjectDirect split loaded: source (-?\d+), (\d+) nodes, OD02, (\d+) bytes",log)
        count = receipt["base"]+receipt["extra"]
        cpu.require(split and tuple(map(int,split[-1]))==(receipt["index"],count,108*count))
        dc,levels = extract(log,name,data,np.arange(len(data["p"])))
        cpu.require(np.any((levels>0)&(levels<1))==(case=="half"))
        results.append(dc[:,None])
        diff = abs(dc-data[field])
        block = log.split("BEGIN_"+name+"\n")[1].split("END_"+name+"\n")[0]
        us,ms,n,active = times(block)
        print(case,"step",np.unique(levels,return_counts=True),"reader delta",np.nanpercentile(diff,[50,95,100]))
        print("grid us",len(us),quant(us),"main ms",len(ms),quant(ms),"queries",n,active)
    n = int(data["reported"]) if "reported" in data else len(data["p"])-384
    print("reported",np.column_stack([data["truth"],*results])[:n])
    summarize("SP",results[0][n:],results[1][n:],data["truth"][n:,None])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root","probes","unit","half"):
        parser.add_argument(key,type=Path)
    parser.add_argument("name")
    parser.add_argument("--prefix",default="")
    report(**vars(parser.parse_args()))
