"""Aggregate paired results. Never substitute a black sample for a rejection."""
import csv
import json


import numpy as np

from .field_grid import ROOT, MAPS, digest
from .field_audit import NAMES, table


def percentiles(x):
    if not len(x):
        return [None]*4
    return [round(float(v), 8) for v in (x.mean(), *np.percentile(x, [95,99,100]))]


def summarize(errors, ok, status, selected, current, group, variant):
    active = selected & ok
    pair = active & np.isfinite(current)
    dc = errors[:,0]
    result = dict(group=group, variant=variant, total=int(selected.sum()), accepted=int(active.sum()),
                  lost=int((selected & ~ok & np.isfinite(current)).sum()),
                  gained=int((active & ~np.isfinite(current)).sum()),
                  worse=int((pair & (dc-current>.025)).sum()), better=int((pair & (current-dc>.025)).sum()))
    for key in ("outside","style","support","solid"):
        result[key] = int((selected & (status==key)).sum())
    result["pairedMAE"] = percentiles(dc[pair])[0]
    result["currentMAE"] = percentiles(current[pair])[0]
    for key, vals in [("dc",dc), ("rgb",errors[:,1:4].max(1)), ("axis",errors[:,4:].max(1))]:
        for metric, value in zip(("MAE","95","99","max"),percentiles(vals[active])):
            result[key+metric] = value
    if active.any():
        result.update(zip("RGBxyzXYZ", np.round(errors[active,1:].mean(0),8)))
    else:
        result.update(dict.fromkeys("RGBxyzXYZ"))
    return result


def main():
    costs, stencils, outliers, motion, stats = [], [], [], [], []
    records, rank, hashes = [], [], []
    for n in MAPS:
        d = np.load(ROOT/(n+".audit.npz"))
        with (ROOT/(n+".rank.csv")).open() as f:
            rank.extend(csv.DictReader(f))
        with (ROOT/(n+".stencil.csv")).open() as f:
            stencils.extend(csv.DictReader(f))
        c = json.loads((ROOT/(n+".cost")).read_bytes())
        scores = json.loads((ROOT/(n+".scores")).read_bytes())
        for i, t in enumerate(c["tiers"]):
            k = t["cells"]
            selected = sorted(scores,key=lambda a:(-a["interior"],a["cell"]))[:k]
            span = sorted(scores,key=lambda a:(-a["span"],a["cell"]))[:k]
            mask = sorted(scores,key=lambda a:(-a["mask"],a["cell"]))[:k]
            folder = ROOT/str(t["tier"])/"maps"/n/"lighting"
            hashes.append(dict(map=n, tier=t["tier"], **{ext:digest(folder/("grid."+ext))
                               if (folder/("grid."+ext)).exists() else "" for ext in ("sh1","od2","rx1")}))
            resident = sum(f.stat().st_size for f in folder.iterdir() if f.suffix in (".sh1",".od2",".rx1"))
            costs.append(dict(map=n, tier=t["tier"], probes=c["probes"], cells=k, nodes=t["nodes"],
                              disk=resident, bytes=sum(t["bytes"].values()), sh=t["bytes"][".sh1"], od=t["bytes"][".od2"],
                              rx=t["bytes"].get(".rx1",0), selection=round(c["selection"],3),
                              bake=round(t["totalSeconds"],3), queries=int((d["status"][0]!="solid").sum()),
                              **{key+"Seconds":round(v,4) for key,v in zip(NAMES,d["seconds"])},
                              flat=sum(r["span"]<=.0125 for r in selected),
                              mixed=sum(r["mask"] for r in selected),
                              **{key:round(np.mean([r["interior"] for r in rows]),6)
                                 for key,rows in (("contrast",span),("mask",mask),("probe",selected))}))
        e = d["values"]-d["truth"]
        route = d["label"]=="route"
        for i, name in enumerate(NAMES):
            for j in ([0,1] if i>1 else [0] if i else []):
                delta = abs(e[i,:,0])-abs(e[j,:,0])
                for ix in np.flatnonzero(delta>.025):
                    x,y,z = d["p"][ix]
                    outliers.append(dict(map=n, sample=d["label"][ix], group=d["group"][ix],
                                         x=x,y=y,z=z, reference=NAMES[j], variant=name,
                                         before=abs(e[j,ix,0]), after=abs(e[i,ix,0]), delta=delta[ix]))
            for direction in (1,-1):
                v = e[i,route,0].reshape(-1,101)[:,::direction]
                step = abs(np.diff(v,axis=1))
                steps = step[np.isfinite(step)]
                matched = np.isfinite(np.diff(e[1,route,0].reshape(-1,101)[:,::direction],axis=1))
                common = step[matched & np.isfinite(step)]
                motion.append(dict(map=n, variant=name, direction=direction, count=len(steps),
                                   paired=len(common), pairedMAE=percentiles(common)[0],
                                   **dict(zip(("MAE","p95","p99","max"),percentiles(steps)))))
        records.append((np.full(len(route),n),d["label"],d["group"],abs(e).transpose(1,0,2),d["status"].T))
    n, label, group, errors, status = map(np.concatenate,zip(*records))
    for sample in ("floor","local","route"):
        for m in [*MAPS, "nonAcademy"]:
            for g in ("all","near","tight","remote") if sample!="route" else ("all",):
                sel = (label==sample) & ((n==m) if m in MAPS else (n!="academy1"))
                if g!="all":
                    sel &= group==g
                if sel.any():
                    for i, name in enumerate(NAMES):
                        stats.append(summarize(errors[:,i],status[:,i]=="ok",status[:,i],sel,
                                               errors[:,1,0],f"{m}/{sample}/{g}",name))
    for key,rows in (("cost",costs),("motion",motion),("worse",outliers),("metrics",stats),
                     ("stencil",stencils),("rank",rank),("hashes",hashes)):
        table(ROOT/(key+".csv"),rows)


if __name__ == "__main__":
    main()
