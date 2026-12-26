"""Summarize the campaign with explicit populations, denominators and coordinates."""
import csv
import json
import numpy as np
from .rooms8_field import OUT, WORK, ROOT, GROUPS, cpu, digest
from .rooms8_neighborhood import NEAR
from .rooms8_causes import CAUSES
from .rooms8_refine_trial import TRIAL

def table(filename, rows):
    with (OUT/filename).open("w",newline="",encoding="utf-8") as f:
        w = csv.DictWriter(f,fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)


def stats(name,group,d,mask):
    t,b,g = [d[k][mask] for k in ("truth","base","final")]
    status = d["status"][mask]
    ok = status=="ok"
    paired = ok & np.isfinite(b[:,0])
    refined = d["level"][mask]>0
    cpu.require(np.array_equal(ok,np.isfinite(g[:,0])))
    base = abs(b[:,0]-t[:,0])
    delta = g[:,0]-t[:,0]
    e = abs(delta)
    axes = abs(g[:,4:10]-t[:,4:10]).max(axis=1)
    rgb = abs(g[:,1:4]-t[:,1:4]).max(axis=1)
    def mean(a):
        return float(a.mean()) if a.size else None
    def q(a,p):
        return float(np.percentile(a[ok],p)) if ok.any() else None
    return dict(map=name,group=group,n=len(t),accepted=ok.sum(),
                **{s:(status==s).sum() for s in ("outside","solid","style","support")},
                refined=refined.sum(),recovered=(ok & ~paired).sum(),lost=(~ok & np.isfinite(b[:,0])).sum(),
                median=q(e,50),p95=q(e,95),p99=q(e,99),peak=q(e,100),
                axes95=q(axes,95),rgb95=q(rgb,95),
                bright=(delta>.05).sum(),dark=(delta<-.05).sum(),
                large=(e>.05).sum(),largeUnrefined=((e>.05)&~refined).sum(),
                paired=paired.sum(),before=mean(base[paired]),after=mean(e[paired]),
                improved=(base-e>.025).sum(),worse=(e-base>.025).sum(),
                changedPairs=(refined & paired).sum(),fineBefore=mean(base[paired & refined]),
                fineAfter=mean(e[paired & refined]))


def masks(d):
    return dict(floor=d["group"]<2,clear=d["clear"],near=d["near"],low=d["group"]==0,
                high=d["group"]==1,edges=(d["group"]>=2)&(d["group"]<=4),
                controls=d["group"]==5,spatial=d["group"]!=5)


def coords(name, d):
    t,b,g = [d[k][:,0] for k in ("truth","base","final")]
    error = abs(t-g)
    for i in np.flatnonzero((error>.05) | ~np.isfinite(g) | (error-abs(t-b)>.025)):
        x,y,z = d["p"][i]
        yield dict(map=name,index=i,x=x,y=y,z=z,group=GROUPS[d["group"][i]],
                   clear=int(d["clear"][i]),near=int(d["near"][i]),status=d["status"][i],
                   maxSupport=d["support"][i],level=d["level"][i],trace=t[i],
                   base=b[i] if np.isfinite(b[i]) else "",grid=g[i] if np.isfinite(g[i]) else "",
                   error=g[i]-t[i] if np.isfinite(g[i]) else "")


def trials(manifest):
    rows = []
    for name in sorted(manifest):
        with (TRIAL/(name+".csv")).open() as f:
            items = list(csv.DictReader(f))
        data = dict(np.load(OUT/(name+".npz")))
        # Stratified sampling can select the same integer at adjacent bin edges.
        unique = {}
        for r in items:
            old = unique.setdefault((r["index"],r["h"]),r)
            cpu.require(old["group"]==r["group"])
            np.testing.assert_allclose(float(old["estimate"]),float(r["estimate"]),atol=1e-7,equal_nan=True)
        items = list(unique.values())
        a = {(r["group"],r["index"]) for r in items if r["h"]=="32"}
        b = {(r["group"],r["index"]) for r in items if r["h"]=="8"}
        cpu.require(a==b and len(items)==2*len(a))
        for r in items:
            i = int(r["index"])
            cpu.require(name==r["map"] and data["truth"][i,0]==float(r["trace"]))
            r.update(zip("xyz",data["p"][i]))
        rows.extend(items)
    table("trial.csv",rows)
    result = []
    for h in ("32","8"):
        for group in ("large","other","missing"):
            sample = [r for r in rows if r["group"]==group and r["h"]==h]
            t,b,g = np.array([[float(r[k]) for k in ("trace","prior","estimate")] for r in sample]).T
            prior = abs(b-t)
            error = abs(g-t)
            result.append(dict(group=group,h=h,count=len(t),accepted=np.isfinite(g).sum(),
                               before=prior.mean() if group!="missing" else "",
                               after=np.nanmean(error),large=(error>.05).sum(),
                               better=(prior-error>.025).sum(),worse=(error-prior>.025).sum()))
    table("trial-summary.csv",result)


def run(partial=False):
    manifest = json.loads((ROOT/"manifest.json").read_bytes())
    with (WORK/"interiors/campaign.csv").open() as f:
        package = {r["map"]:r for r in csv.DictReader(f)}
    fields,rows,contrast,sites,attribution = [],[],[],[],[]
    for name in sorted(manifest):
        filename = name+".npz"
        if partial and not (NEAR/filename).exists():
            continue
        meta = json.loads((OUT/(name+".json")).read_bytes())
        data = dict(np.load(OUT/filename))
        near = np.load(NEAR/filename)
        cpu.require(meta["data"]==digest(OUT/filename)==str(near["data"]))
        spec = package[name]
        cpu.require(meta["layer"]==spec["layer"] and
                    all(meta["scene"][k]==spec[k] for k in ("bsp","scene")))
        data.update(clear=near["clear"],near=near["near"])
        cpu.require(not (data["near"] & ~data["clear"]).any())
        fields.append(data)
        rows.extend(stats(name,g,data,m) for g,m in masks(data).items())
        sites.extend(coords(name,data))
        values,disk,ids = near["values"],near["disk"],near["ids"]
        for j in np.unique(ids,return_index=True)[1]:
            i = ids[j]
            observed = np.isfinite(values[j])
            span = np.ptp(values[j,observed])
            changed = np.ptp(disk[j,observed],axis=0).any()
            contrast.append(dict(map=name,index=i,highError=int(abs(data["final"][i,0]-data["truth"][i,0])>.05),
                                 neighbors=int(observed.sum()-1),span=span,diskChange=int(changed)))
        path = CAUSES/(name+".csv")
        if partial and not path.exists():
            continue
        with path.open() as f:
            for r in csv.DictReader(f):
                i = int(r["index"])
                cpu.require(abs(float(r["grid"])-data["final"][i,0])<1e-7)
                r.update(split=spec["key"],splitKind=spec["kind"])
                attribution.append(r)
    all_data = {k:np.concatenate([field[k] for field in fields]) for k in fields[0]}
    totals = [stats("campaign",g,all_data,m) for g,m in masks(all_data).items()]
    for row in totals:
        print(row["group"],row["n"],row["accepted"],row["large"],row["before"],row["after"])
    if not partial:
        cpu.require(len(fields)==34 and totals[-2]["n"]==117)
        trials(manifest)
        table("maps.csv", rows)
        table("summary.csv", totals)
        table("review.csv",sites)
        table("contrast.csv",contrast)
        table("causes.csv",attribution)
    return rows,totals,contrast,attribution


if __name__=="__main__":
    run()
