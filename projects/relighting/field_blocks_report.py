"""Paired errors for connected, isolated and parent SH1 on identical crossings."""
from collections import defaultdict
import csv
import json
import sys

import numpy as np

from .field_grid import ROOT, MAPS, TIERS, bg, cp, cpu
from .field_blocks_cache import OUT, PRIOR
from .field_motion import halo, describe, mid, delta
from .field_audit import table


def mae(a):
    valid = np.isfinite(a)
    return float(abs(a[valid]).mean()) if valid.any() else None


def compare(b,e,g,gap):
    step = delta(e)
    np.testing.assert_allclose(step,-delta(e[:,::-1])[:,::-1],atol=1e-12)
    difference = abs(e)-abs(b)
    diff_step = abs(step)-abs(delta(b))
    per_route = np.nansum(diff_step,axis=1)
    seam = (abs(delta(g))>1e-10)&np.isfinite(step)
    touched = (abs(difference)>1e-8).any(1)
    return dict(**describe("dc",e),**describe("step",step),
                dcGain=np.nanmean(abs(b))-np.nanmean(abs(e)),
                stepGrowth=np.nanmean(diff_step), touched=int(touched.sum()),
                routesBetter=int((per_route< -1e-9).sum()), routesWorse=int((per_route>1e-9).sum()),
                better=int((difference<-.025).sum()), worse=int((difference>.025).sum()),
                changing=int(seam.sum()), gap=float(abs(mid(gap)[seam]).mean()) if seam.any() else None,
                seamGrowth=float(diff_step[seam].mean()) if seam.any() else None)


def intervals(change):
    # Resample entire routes within maps. Adjacent half-steps are correlated.
    rng = np.random.default_rng(15004)
    blocks = change.reshape(-1,48,change.shape[-1])
    sums = np.nansum(blocks,axis=2)
    counts = np.isfinite(blocks).sum(axis=2)
    ids = rng.integers(48,size=(4000,len(blocks),48))
    groups = np.arange(len(blocks))[:,None]
    stat = sums[groups,ids].sum((1,2))/counts[groups,ids].sum((1,2))
    return np.percentile(stat,[2.5,97.5])


def evaluate(name,pooled,route_rows,outliers):
    plans = json.loads((OUT/(name+".plan")).read_bytes())
    motion = json.loads((PRIOR/(name+".plan")).read_bytes())
    with np.load(OUT/(name+".routes.npz")) as d:
        p,used = d["p"],d["used"]
        b,f,t = [d[k].reshape(*p.shape[:2],2) for k in ("b","f","t")]
        ramp = d["r"].reshape(p.shape[:2])
    for tier in TIERS:
        # Validate the placement against the emitted metadata whenever available.
        receipt = OUT/"layers"/str(tier)/"receipts"/name/"full.json"
        if receipt.exists() and json.loads(receipt.read_bytes())["added"] != plans[str(tier)]["bridge"]:
            raise ValueError("stale block layer")
        static = json.loads((ROOT/str(tier)/name/"full.json").read_bytes())["added"]
        variants = dict(parent=[],static=static,motion=motion[str(tier)],**plans[str(tier)])
        for method,cells in variants.items():
            g = halo(bg.cKDTree(np.array(cells)+8).query(p,p=np.inf)[0]) if cells else np.zeros_like(ramp)
            for i,channel in enumerate(("full","residual")):
                old = b[:,:,i]-t[:,:,i]
                gap = f[:,:,i]-b[:,:,i]
                e = old+g*ramp*gap
                if name!="academy1":
                    pooled[tier,method,channel].append((old,e,g,gap))
                yield dict(map=name,tier=tier,method=method,channel=channel,**compare(old,e,g,gap))
                if channel=="full" and method=="bridge":
                    for j,k in zip(*np.nonzero(abs(e)-abs(old)>.025)):
                        x,y,z = p[j,k]
                        outliers.append(dict(map=name,tier=tier,seed=used[j],x=x,y=y,z=z,
                                             before=abs(old[j,k]),after=abs(e[j,k]),weight=g[j,k]*ramp[j,k]))
                if channel=="full" and method in ("parent","seedsOnly","bridge"):
                    for j,seed in enumerate(used):
                        route_rows.append(dict(map=name,tier=tier,method=method,seed=seed,
                                               start=" ".join(map(str,p[j,0])),end=" ".join(map(str,p[j,-1])),
                                               valid=int(np.isfinite(e[j]).sum()),
                                               dc=mae(e[j]),step=mae(delta(e[j]))))


def main(names):
    pooled = defaultdict(list)
    results,route_rows,outliers,limits = [],[],[],[]
    for name in names:
        results.extend(evaluate(name,pooled,route_rows,outliers))
    for (tier,method,channel),samples in pooled.items():
        b,e,g,gap = map(np.vstack,zip(*samples))
        results.append(dict(map="nonAcademy",tier=tier,method=method,channel=channel,
                            **compare(b,e,g,gap)))
        if method=="bridge":
            for baseline in ("parent","seedsOnly"):
                ref = np.vstack([a[1] for a in pooled[tier,baseline,channel]])
                lo,hi = intervals(abs(delta(e))-abs(delta(ref)))
                dc_lo,dc_hi = intervals(abs(e)-abs(ref))
                limits.append(dict(tier=tier,channel=channel,reference=baseline,stepLow=lo,stepHigh=hi,
                                   dcLow=dc_lo,dcHigh=dc_hi))
    table(OUT/"comparison.csv",results)
    table(OUT/"routes.csv",route_rows)
    table(OUT/"intervals.csv",limits)
    table(OUT/"worse.csv",outliers)
    for kind in ("plan","bake"):
        rows = []
        for name in names:
            path = OUT/(name+"."+kind+".csv")
            if path.exists():
                with path.open() as f:
                    rows.extend(csv.DictReader(f))
        if kind=="bake":
            for row in rows:
                folder = OUT/"layers"/row["tier"]/"maps"/row["map"]/"lighting"/"field"
                for ext in ("sh1","od2","rx1"):
                    if row[ext]:
                        cpu.require(cp.digest(folder/("grid."+ext))==row[ext])
        if rows:
            table(OUT/(kind+".csv"),rows)


if __name__=="__main__":
    main(sys.argv[1:] or MAPS)
