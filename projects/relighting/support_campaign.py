"""Reuse immutable motion records, resample changed contrast cells and their halos."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from . import full_motion
from .motion_repair import peaks
from .physical_audit import ag,bg,cpu,digest,load


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("physical","history","detail","contrast","root","output"):
        parser.add_argument(k,type=Path)
    a = parser.parse_args()
    files = bg.bsp.archive_view()
    manifest = ag.verify(a.root,files)
    docs = Path("docs/grid-motion")
    with (docs/"detail-maps.csv").open() as f:
        details = {r["map"]:r for r in csv.DictReader(f)}
    with (docs/"physical-layers.csv").open() as f:
        records = list(csv.DictReader(f))
    rows = []
    for r in records:
        name = r["map"]
        folder = a.physical/"physical/maps"/name/"lighting"
        cpu.require(digest(folder/"grid.sh1")==r["layer"] and digest(a.physical/"split"/name/"grid.od2")==r["sha256"])
        old = np.load(a.history/name/"probes.npz")
        p = old["p"]
        before = np.load(a.physical/"audit"/(name+".npz"))["motion"][:,2]
        after = before.copy()
        meta = json.loads((folder/"grid.json").read_bytes())
        layout = [np.array(meta[k]) for k in ("origin","step","dimensions")]
        def coverage(path):
            levels = json.loads(path.read_bytes())["levels"]
            return [(h,{tuple(q) for c in cells for q in c+h*cpu.RING}) for h,cells in levels]
        base = coverage(folder/"grid.sh1")
        active = full_motion.active(layout,[base],p)
        if name in details:
            d = details[name]
            cpu.require(digest(a.detail/"expanded/maps"/name/"lighting/grid.sh1")==d["sh1"]
                        and digest(a.detail/"split2"/name/"grid.od2")==d["od02"])
            cached = np.load(a.detail/"verified"/(name+".npz"))["motion"]
            np.testing.assert_equal(cached[:,0],before)
            after = cached[:,1]
        elif (a.contrast/name/"full.json").exists():
            scene = ag.Scene(name,a.root,a.contrast/"maps",files,None,manifest)
            layer = load(scene,a.contrast,name)
            reader = scene.reader(layer)
            changed = full_motion.active(layout,[[layer[0][1]]],p)
            truth = old["truth"][:,0]
            for i in np.flatnonzero(changed):
                v = reader.sample(p[i])
                after[i] = np.nan if v is None else ag.metrics(v)[0]-truth[i]
            prior = scene.reader(load(scene,a.physical/"physical",name))
            cells = sorted(set(layer[0][1][1])-base[1][1])
            rng = np.random.default_rng(101427)
            q = np.array([x for x in rng.permutation(cells)[:768]+rng.uniform(0,32,(min(len(cells),768),3)) if scene.valid(x)])
            def values(rd):
                return [np.nan if (v:=rd.sample(x)) is None else ag.metrics(v)[0] for x in q]
            test = np.column_stack((q,ag.metrics(scene.trace(q))[:,0],values(prior),values(reader)))
            np.savetxt(a.output.with_suffix(".holdout.csv"),test,delimiter=",")
        valid = np.isfinite(before)&np.isfinite(after)
        outside = ~active & valid
        rows.append(dict(map=name,total=len(p),outside=int((~active).sum()),outsideAvailable=outside.sum(),
                         outsideBefore=abs(before[outside]).sum(),outsideAfter=abs(after[outside]).sum(),
                         pairs=valid.sum(),lost=(np.isfinite(before)&~np.isfinite(after)).sum(),
                         before=abs(before[valid]).sum(),after=abs(after[valid]).sum(),
                         worse025=(abs(after)-abs(before)>.025).sum(),
                         peaksBefore=peaks(old["labels"],before).sum(),peaksAfter=peaks(old["labels"],after).sum()))
        print(name,rows[-1]["worse025"],flush=True)
    with a.output.open("w",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


if __name__=="__main__":
    main()
