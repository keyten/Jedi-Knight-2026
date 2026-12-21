"""Compare all original and spare probes, preserving order and solid controls."""
import argparse
import csv
from pathlib import Path
import re

import numpy as np

from .coverage_report import read_logs
from .occlusion_report import check,require,solid


def dc(row):
    return float(re.search(r"GridSum \S+ (\S+)",row)[1]) if "GridSH 0 " in row else np.nan


def report(previous,current,output):
    old = read_logs(previous/"play")
    old.update(read_logs(previous/"near"))
    now = read_logs(current)
    require(now and now.keys()<=old.keys(),"unexpected map")
    summary = []
    for name,rows in sorted(now.items()):
        ref = old[name]
        require(len(ref)==len(rows),"route size")
        skipped,blocked = check(rows)
        for a,b in zip(ref,rows):
            require(a.splitlines()[0].split()[-3:]==b.splitlines()[0].split()[-3:] and
                    solid(a)==solid(b),"query or collision changed")
            require(not solid(b) or not np.isfinite(dc(b)),"solid leak")
        a,b = (np.array(list(map(dc,r))) for r in (ref,rows))
        require(not np.any(np.isfinite(a)&~np.isfinite(b)),"lost support")
        recovered = ~np.isfinite(a)&np.isfinite(b)
        diff = abs(b-a)
        summary.append(dict(map=name,queries=len(a),solid=blocked,remaining=skipped-blocked,
                            recovered=int(recovered.sum()),kernel=sum("GridRecovery" in r and ok
                            for r,ok in zip(rows,recovered)),maxRecoveredDC=max(abs(b[recovered]),default=0),
                            changed=int(sum(diff>1e-6)),maxDCChange=np.nanmax(diff)))
        print(summary[-1])
    with output.open("x",newline="") as stream:
        w = csv.DictWriter(stream,fieldnames=summary[0],lineterminator="\n")
        w.writeheader()
        w.writerows(summary)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("previous","current","output"):
        parser.add_argument(key,type=Path)
    report(**vars(parser.parse_args()))
