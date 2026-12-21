"""Compare risk penalties and attribute threshold crossings on independent routes."""
import csv
import json
from collections import defaultdict

import numpy as np

from .field_audit import table
from .field_grid import BASE, H, ag, cpu
from .field_blocks_report import compare, intervals, mae
from .field_motion import delta
from .field_tail_diag import PRIOR, OUT, MAPS, TIERS, read, geometry, diagnose, extremes


def quantiles(pooled,count=1000):
    # Same route draws across every method and both budgets, stratified by map.
    rng = np.random.default_rng(15005)
    samples = rng.integers(48,size=(count,4,48))+48*np.arange(4)[None,:,None]
    estimates = {}
    for tier in TIERS:
        for method in ("parent","bridge","tail","planes"):
            if method=="parent" and estimates:
                continue
            errors = np.vstack([row[1] for row in pooled[tier,method,"full"]])
            steps = abs(delta(errors))
            estimates[method] = np.array([np.nanpercentile(steps[ids],[95,99]) for ids in samples])
        for method in ("bridge","tail","planes"):
            for baseline in ("parent","bridge"):
                if method==baseline:
                    continue
                change = estimates[method]-estimates[baseline]
                lo,hi = np.percentile(change,[2.5,97.5],axis=0)
                yield dict(tier=tier,method=method,reference=baseline,
                           low95=lo[0],high95=hi[0],low99=lo[1],high99=hi[1])


def inner_hash(row,planned):
    # RX01 names the canonical payload before the embedded sha256 field.
    # Rebuild it from the same sorted vertex union and verify the packed file too.
    name = row["map"]
    data = json.loads((BASE/"maps"/name/"lighting"/"grid.sh1").read_bytes())
    del data["sha256"]
    data["settings"]["fieldCells"] = len(planned)
    old = data["levels"][2][1]
    data["levels"][2] = [H,sorted(set(map(tuple,old+planned)))]
    nodes = json.loads((PRIOR/(name+".nodes")).read_bytes())
    keys = {tuple(q) for cell in planned for q in cell+H*ag.STENCIL}
    data["nodes"].extend(sorted(n for n in nodes if tuple(n[:3]) in keys))
    if cpu.sha(ag.pack(data))!=row["sh1"]:
        raise ValueError("packed layer mismatch")
    return cpu.sha(cpu.encode(data))


def verify(row,planned,meta):
    receipt = json.loads((meta/"full.json").read_bytes())
    if receipt["added"]!=planned or row["sh1"]!=receipt["layer"]:
        raise ValueError("stale SH1 layer")
    for ext,file in (("od2","od.json"),("rx1","rect.json")):
        if ext=="rx1" and row["map"]!="t3_rift":
            continue
        side = json.loads((meta/file).read_bytes())
        expected = inner_hash(row,planned) if ext=="rx1" else row["sh1"]
        if row[ext]!=side["sha256"] or side["layer"]!=expected:
            raise ValueError("stale "+ext+" layer")


def checked_rows(root,method):
    for name in MAPS:
        plans = json.loads((OUT/(name+".plan")).read_bytes())
        with (root/(name+".bake.csv")).open() as stream:
            rows = list(csv.DictReader(stream))
        if [int(row["tier"]) for row in rows]!=list(TIERS):
            raise ValueError("incomplete bake for "+name)
        for row in rows:
            tier = row["tier"]
            if row["map"]!=name or int(row["bytes"])>int(row["cap"]):
                raise ValueError("wrong map or excess bytes")
            verify(row,plans[tier][method],root/"layers"/tier/"receipts"/name)
            yield row


def main():
    pooled = defaultdict(list)
    results,limits,routes,worse = [],[],[],[]
    for name in MAPS:
        p,b,f,t,r = read(OUT,name)
        with np.load(OUT/(name+".routes.npz")) as d:
            seeds = d["used"]
        before,plans = [json.loads((root/(name+".plan")).read_bytes()) for root in (PRIOR,OUT)]
        for tier in TIERS:
            key = str(tier)
            variants = dict(parent=[],bridge=before[key]["bridge"],**plans[key])
            for method,cells in variants.items():
                g = geometry(cells,p)
                for i,channel in enumerate(("full","residual")):
                    old = (b-t)[:,:,i]
                    gap = (f-b)[:,:,i]
                    e = old+g*r*gap
                    sample = old,e,g,gap
                    results.append(dict(map=name,tier=tier,method=method,channel=channel,**compare(*sample)))
                    if name!="academy1":
                        pooled[tier,method,channel].append(sample)
                    if i or method not in ("parent","bridge","tail","planes"):
                        continue
                    for j,seed in enumerate(seeds):
                        routes.append(dict(map=name,tier=tier,method=method,seed=seed,
                                           start=" ".join(map(str,p[j,0])),end=" ".join(map(str,p[j,-1])),
                                           dc=mae(e[j]),step=mae(delta(e[j]))))
                    if method in ("tail","planes"):
                        for j,k in zip(*np.nonzero(abs(e)-abs(old)>.025)):
                            x,y,z = p[j,k]
                            worse.append(dict(map=name,tier=tier,method=method,seed=seeds[j],x=x,y=y,z=z,
                                              before=abs(old[j,k]),after=abs(e[j,k])))
    for (tier,method,channel),samples in pooled.items():
        b,e,g,gap = map(np.vstack,zip(*samples))
        results.append(dict(map="nonAcademy",tier=tier,method=method,channel=channel,
                            **compare(b,e,g,gap)))
        if method in ("tail","planes"):
            for baseline in ("parent","bridge"):
                ref = np.vstack([a[1] for a in pooled[tier,baseline,channel]])
                lo,hi = intervals(abs(delta(e))-abs(delta(ref)))
                dc_lo,dc_hi = intervals(abs(e)-abs(ref))
                limits.append(dict(tier=tier,method=method,channel=channel,reference=baseline,stepLow=lo,stepHigh=hi,
                                   dcLow=dc_lo,dcHigh=dc_hi))
    rows = []
    for name in MAPS:
        with (OUT/(name+".plan.csv")).open() as stream:
            rows.extend(csv.DictReader(stream))
    table(OUT/"plan.csv",rows)
    table(OUT/"bake.csv",list(checked_rows(OUT,"tail")))
    table(OUT/"planes.csv",list(checked_rows(OUT/"planes","planes")))
    table(OUT/"quantiles.csv",list(quantiles(pooled)))
    table(OUT/"comparison.csv",results)
    table(OUT/"intervals.csv",limits)
    table(OUT/"routes.csv",routes)
    if worse:
        table(OUT/"worse.csv",worse)
    table(OUT/"extremes.csv",[row for tier in TIERS for root,method in
                              ((PRIOR,"bridge"),(OUT,"bridge"),(OUT,"tail"),(OUT,"planes"))
                              for row in extremes(root,tier,method)])
    table(OUT/"diagnosis.csv",[row for tier in TIERS for method in ("bridge","tail","planes")
                               for row in diagnose(OUT,tier,method)])


if __name__=="__main__":
    main()
