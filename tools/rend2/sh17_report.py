"""Collect numerical evidence from private sh17_sp sessions under build/."""
import argparse
import csv
import json
import re
from pathlib import Path

import numpy as np
from projects.relighting.sh17 import cpu, file_hash


def read(root, case):
    path = root/case/"home/base/qconsole.log"
    text = path.read_text(errors="replace")
    cpu.require("SH_DONE" in text)
    result = {}
    for name, body in re.findall(r"BEGIN_(\w+)\s+(.*?)END_\1", text, re.S):
        rows = re.findall(r"Grid probe (.*?) legacy=\S+ L2=(\S+).*? status=(\S+)",body)
        cpu.require(rows and "GridRefine ready" in body)
        result[name] = rows
    return result


def report(build):
    active = read(build/"sp17more","enabled")
    cpu.require(active==read(build/"sp17more","nood"))
    baseline = read(build/"sp17zero","legacy")
    support = read(build/"sp17check","support")
    cpu.require(read(build/"sp17check","both")["t2_dpred"]==baseline["t2_dpred"])
    fault = read(build/"sp17fault","fault")
    cpu.require(fault==dict(active,t2_dpred=baseline["t2_dpred"]))
    blocks = read(build/"sp17blocks","field")
    simple = read(build/"sp17blocks","legacy")
    diff = {}
    for name, rows in blocks.items():
        before = simple[name]
        cpu.require([x[0] for x in rows]==[x[0] for x in before])
        delta = [abs(float(a[1])-float(b[1])) for a,b in zip(rows,before)]
        diff[name] = dict(count=len(delta),changed=int(np.count_nonzero(delta)),maxDC=max(delta))
    print(diff)
    out = build/"verified17"
    with (out/"sp.csv").open("w",newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["case","map","xyz","L2","status"])
        for label,data in [("main",dict(baseline,**simple)),("enabled",active),("support",support),("field",blocks)]:
            for name, rows in data.items():
                writer.writerows([label,name,*r] for r in rows)
    for extra in ["sp17stamp/pair","sp17rx/missingrx","sp17pair/pairfault"]:
        read(build,extra)
    checks = {}
    for path in sorted((out/"local").glob("*/receipt.json")):
        name = path.parent.name
        receipt = json.loads(path.read_bytes())
        other = build/"rooms17/local"/name/"receipt.json"
        if other.exists():
            cpu.require(receipt["files"]==json.loads(other.read_bytes())["files"])
        if name in baseline or name in blocks:
            other = build/"profile17/local"/name/"receipt.json"
            if other.exists():
                cpu.require(receipt["files"]==json.loads(other.read_bytes())["files"])
        checks[name] = dict(scene=receipt["scene"],files=receipt["files"])
    with (out/"measure.csv").open("w",newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["map","mode","N","direct","bounce","DC","peakMiB","seconds","grid"])
        for path in sorted((build/"sh17/measure").glob("*/*.json")):
            if path.stem in ("opaque","point","bilinear"):
                stats = json.loads(path.read_bytes())
                with path.with_suffix(".csv").open() as rows:
                    count = len(list(csv.DictReader(rows)))
                writer.writerow([path.parent.name,path.stem,count,*stats["mean"],stats["peakMiB"],
                                 stats["seconds"],stats["grid"]])
    with (out/"checks.json").open("w") as f:
        json.dump(dict(maps=checks,archive=file_hash(out/"local.zip"),blocks=diff),f,indent=2)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build",type=Path)
    report(parser.parse_args().build)
