"""Collect campaign receipts, FX context and 08D motion metrics."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from .campaign_points import digest, cpu


def read(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open(encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def table(path, data):
    with path.open("w",encoding="utf-8",newline="") as stream:
        writer = csv.DictWriter(stream, list(data[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)


def fx_context(name, scene, targets, instances, links):
    lights = {s["id"]:s for s in scene["sources"]}
    by_id = {int(row["entity"]):row for row in instances if row["map"]==name}
    if name=="kor1":
        cpu.require(by_id and all(r["file"]=="maps/kor1.ent" for r in by_id.values()))
    markers = []
    for link in links:
        if link["map"]!=name:
            continue
        s = lights[link["id"]]
        for key in link["entities"].split():
            effect = by_id[int(key)]
            cpu.require(effect["effect"]==link["effect"])
            if link["role"]=="direct":
                cpu.require(not any(s["channels"].values()) and s["origin"]["fxEntity"]==int(key))
                markers.append((s["id"],np.fromstring(effect["origin"],sep=" ")))
    static = []
    for s in lights.values():
        c = s["channels"]
        if c["objects"] and (c["direct"] or c["indirect"]):
            e = s["emitter"]
            center = e["center"] if "center" in e else np.add(e["start"],e["end"])*.5
            static.append((s["id"],center))
    data = [dict(map=name,x=x,y=y,z=z) for x,y,z in targets]
    for group, label in ((static,"static"),(markers,"disabledFX")):
        tree = cKDTree([p for _,p in group]) if group else None
        for row,p in zip(data,targets):
            d, i = tree.query(p) if tree else (0,0)
            row[label] = group[i][0] if tree else ""
            row[label+"Distance"] = round(float(d),3) if tree else ""
    return data


def report(root, output):
    summary, candidates = [], []
    instances, links = rows(root/"instances.csv"),rows(root/"links.csv")
    for name in sorted(read(root/"manifest.json")):
        dest = output/name
        folder = output/"maps"/name/"lighting"
        base = read(dest/"full-base.json")
        grid = read(folder/"grid.json")
        layer = read(folder/"grid.sh1")
        candidates += fx_context(name,read(output/"maps"/(name+".lightscene.json")),
                                 layer["settings"]["targets"],instances,links)
        r = read(dest/"full.json")
        motion = read(dest/"motion.json")
        cpu.require(r["layer"]==digest(folder/"grid.sh1")==motion["layer"])
        row = dict(map=name, axes=" ".join(map(str,grid["step"])), nodes=base["count"],
                   baseBytes=base["count"]*128, extras=len(layer["nodes"]), bytes=r["stats"][-1]["bytes"],
                   cores=" ".join(str(len(c)) for h,c in layer["levels"]), sun=r["stats"][-1]["sunCells"],
                   seconds=round(base["seconds"]+r["seconds"],2), native=r["native"]["checked"],
                   selected=r["native"].get("selected",0), maxSH=r["native"].get("maxSH",0),
                   n=motion["n"], checked=motion["checked"], better=motion["better"], worse=motion["worse"])
        for mode in ("v2","pilot","full"):
            item = motion[mode]
            for key in ("missing","routes","up","down","spike"):
                row[mode+key.title()] = item[key]
            for k,axis in enumerate(("DC","RGB","N")):
                for j,rank in enumerate(("50","95","Max")):
                    row[mode+axis+rank] = round(item["abs"][j][k],7)
        row.update(bsp=base["inputs"]["bsp"],scene=base["inputs"]["scene"],base=base["inputs"]["base"],
                   settings=r["settings"],layer=r["layer"])
        summary.append(row)
    table(output/"maps.csv",summary)
    table(output/"candidates.csv",candidates)
    print({k:sum(row[k] for row in summary) for k in summary[0] if type(summary[0][k]) in (int,float)
           and not any(m in k for m in ("DC","RGB","N","maxSH"))})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    report(args.root,args.output)
