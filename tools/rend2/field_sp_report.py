"""Check player traces and the 24-actor counter before reporting SP costs."""
from collections import Counter
import re

import numpy as np

from projects.relighting.field_audit import table
from projects.relighting.field_grid import ROOT, cpu
from .grid_runtime_check import read
from .rect_crowd_report import measure


def players(n, case):
    log = read(ROOT/"play"/n, case)
    first = re.search(r"GridStart \d+ (\S+) 0 ", log)[1]
    counts = Counter()
    for section in log.split("GridStart ")[1:]:
        head, body = section.split("\n", 1)
        frame, key, model, x, y, z = head.split()
        if key != first:
            continue
        outcome = re.search(r"GridEnd "+frame+r" .* (\d)\n", body)[1]
        step = re.search(r"RefineSelected (\S+)", body)
        mode = re.search(r"GridField receiver (\w+)", body)
        counts[x,y,z,outcome,step[1] if step else "",mode[1] if mode else ""] += 1
    for (x,y,z,ok,h,mode), frames in counts.items():
        yield dict(map=n, case=case, x=x,y=y,z=z, accepted=ok, step=h, fieldPath=mode, frames=frames)


def main():
    rows = []
    for case in ("repeat01","repeat00","small11","small10","repeat11","repeat10"):
        log = read(ROOT/"play/t3_rift",case)
        cpu.require("GridRect ready source=321" in log and ("ObjectDirect split loaded" in log)==case.endswith("1"))
        data = measure(log, case)
        row = dict(case=case, frames=len(data["groupUs"]))
        for key, values in data.items():
            row[key+"50"],row[key+"95"] = np.percentile(values,[50,95]).round(4)
        rows.append(row)
    table(ROOT/"crowd.csv",rows)
    controls = [row for n in ("t1_surprise","t2_wedge","t2_dpred","academy1")
                for case in (("sun01","sun11","sun10","fallback11","precise11") if n=="t1_surprise" else ("check11",))
                for row in players(n,case)]
    table(ROOT/"player.csv",controls)


if __name__=="__main__":
    main()
