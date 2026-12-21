"""Keep the original controls and choose free segments using collision only."""
import re

import numpy as np

from .occlusion_report import check, probes, solid
from .rect_crowd_report import require


def candidates(layer,original,neighbors=8):
    # Coordinates come exclusively from the immutable, pre-patch footprint.
    h,core = next((level[0],level[1]) for level in reversed(layer["levels"]) if level[1])
    n = len(original)//3
    cells = np.asarray(core,float)
    centers = cells+h*np.array([.41,.47,.53])
    extra = set()
    for p in original[:n]:
        distance = np.sum((centers-p)**2,axis=1)
        order = np.argsort(distance,kind="stable")
        extra.update(order[1:neighbors+1])
    spare = centers[sorted(extra)]
    a,b,_ = np.split(original,3)
    unused = [p for p in spare if not np.any(np.all(p.astype("f")==a,axis=1))]
    if not unused:
        return original
    a = np.vstack((a,unused))
    b = np.vstack((b,np.array(unused)+[.03*h,0,0]))
    return np.vstack((a,b,a)).astype("f")


def choose(p,rows,count):
    # Never look at lighting or support when ordering the alternatives.
    n = len(rows)//3
    require(len(rows)==len(p)==3*n and n>=count,"invalid route")
    obstructed = {i for i in range(n) if any(solid(rows[i+j*n]) for j in range(3))}
    available = set(range(count,n))-obstructed
    chosen = []
    for i in range(count):
        if i not in obstructed:
            chosen.append(i)
            continue
        require(bool(available),"not enough collision-free cells")
        j = min(available,key=lambda k:(np.sum((p[k]-p[i])**2),k))
        chosen.append(j)
        available.remove(j)
    return chosen


def audit(log,name,p,count):
    rows = probes(log,name)
    check(rows)
    n = len(rows)//3
    chosen = choose(p,rows,count)
    def select(ids):
        return [rows[j*n+i] for j in range(3) for i in ids]
    original = select(range(count))
    live = select(chosen)
    skipped,blocked = check(original)
    invalid,inside = check(live)
    require(not inside and all("GridSH 0 " not in row for row in original if solid(row)),
            "solid origin accepted")
    distance = np.linalg.norm(p[chosen]-p[:count],axis=1)
    return dict(original=len(original),originalSolid=blocked,originalUnsupported=skipped-blocked,
                replacements=sum(i!=j for i,j in enumerate(chosen)),maxMove=round(float(distance.max()),4),
                live=len(live),liveAccepted=len(live)-invalid,
                liveRefined=sum(bool(re.search(r"RefineSelected [0-9.]+\n",r)) and
                                "RefineSelected 0\n" not in r and "GridSH 0 " in r for r in live))
