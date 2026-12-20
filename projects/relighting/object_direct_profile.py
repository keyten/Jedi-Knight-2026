"""Summarize delayed GPU timestamps and front-end grid samples from object_direct_sp."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

import numpy as np


def quant(values):
    return [len(values), *np.percentile(values, [50, 95]).round(4).tolist()] if values else None


def summarize(path):
    text = (path/"home/OpenJK/qconsole.log").read_text(errors="replace")
    if "OD_DONE" not in text:
        raise ValueError("incomplete run "+str(path))
    result = {}
    clocks = path/"clocks.csv"
    records = clocks.read_text().splitlines() if clocks.exists() else []
    for label, block in re.findall(r"OD_BEGIN_(\w+)\s(.*?)OD_END_\1", text, re.S):
        grid = defaultdict(float)
        for frame, us in re.findall(r"GridCpu (\d+) ([\d.]+) \d+", block):
            grid[int(frame)] += float(us)
        views = defaultdict(list)
        for name, ms in re.findall(r"(Main View|Sunshadow Cascade|Pointlight Shadow) \d+: ([\d.]+)ms", block):
            views[name].append(float(ms))
        if len(views["Main View"]) < 100 or not grid:
            raise ValueError("missing measurements "+label)
        result[label] = {k: quant(v) for k, v in views.items()}
        # The engine's delayed ring holds 8192 queries. Drop a possibly
        # truncated final frame, and report CPU and GPU counts separately.
        result[label]["gridUs"] = quant(list(grid.values())[:-1])
        if records:
            times = re.findall(r"(\d\d:\d\d:\d\d) OD_(?:BEGIN|END)_"+label, text)
            clocks_mhz = []
            for line in records:
                fields = line.split(",")
                if len(fields) == 5 and times[0] <= fields[0][-12:-4] <= times[-1]:
                    clocks_mhz.append(float(fields[1]))
            result[label]["gpuMHz"] = quant(clocks_mhz)
    if len(result) != 6:
        raise ValueError("expected solo, actors and near on both maps")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps({run.name: summarize(run) for run in args.runs}, indent=2))
