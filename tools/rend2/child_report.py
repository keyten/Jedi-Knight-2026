"""Verify every original route after child subdivision, including the shifted probes."""
import argparse
from pathlib import Path
import re

import numpy as np

from .interior_replay import read_logs, require, solid, dc


def compare(old, new):
    require(len(old)==len(new) and len(old)>0,"incomplete replay")
    fixed=[]
    errors=[]
    for a,b in zip(old,new):
        pos=a.splitlines()[0].split()[-3:]
        require(pos==b.splitlines()[0].split()[-3:] and solid(a)==solid(b),"route or collision changed")
        if solid(a):
            require(not np.isfinite(dc(b)),"solid leak")
            continue
        require(np.isfinite(dc(b)),"lost or unsupported "+" ".join(pos))
        if np.isfinite(dc(a)):
            errors.append(abs(dc(a)-dc(b)))
        else:
            step=re.search(r"RefineSelected ([^\s]+)",b)
            require(step and float(step[1])>0,"no refinement")
            fixed.append((tuple(pos),step[1]))
    return fixed,errors


def main(previous,current):
    old,now=map(read_logs,(previous,current))
    require(now and now.keys()<=old.keys(),"missing routes")
    for name,rows in now.items():
        fixed,errors=compare(old[name],rows)
        print(name,len(rows),"recovered",len(fixed),"distinct",sorted(set(fixed)),
              "shared",len(errors),"abs DC change p50/p95/max",np.percentile(errors,[50,95,100]))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous",type=Path)
    parser.add_argument("current",type=Path)
    main(**vars(parser.parse_args()))
