"""Recheck the largest rectangle discrepancies with 10B at the receiver only."""
import csv
import json
import time
import numpy as np
from .rooms8_causes import CAUSES
from .rooms8_field import OUT,ROOT,LAYERS,bg,cpu
from .rect_quadrature_audit import metrics,ri

RECT = OUT/"rect"


def compare(name,manifest):
    with (CAUSES/(name+".csv")).open() as f:
        rows = [r for r in csv.DictReader(f) if r["shape"]=="rect" and abs(float(r["lampError"]))>.05]
    if not rows:
        (RECT/(name+".csv")).write_text("")
        return
    files = bg.bsp.archive_view()
    scene = (LAYERS/"maps"/(name+".lightscene.json")).read_bytes()
    cpu.require(bg.sha(scene)==manifest[name]["sha256"])
    doc = bg.load_scene(scene)
    cpu.require(bg.sha(bg.bsp.read_member(files,"maps/"+name+".bsp"))==doc["bspSha256"])
    g = bg.Geometry(bg.bsp.Bsp(name,files),np.ones((32,3)))
    lamps = {s["id"]:s for s in doc["sources"]}
    for r in rows:
        p = np.array([[float(r[k]) for k in "xyz"]])
        s = lamps[r["lamp"]]
        for k in (2,128,256,"adaptive"):
            r["n"+str(k)] = metrics(ri.integrate(g,s,p,k))[0,0]
        r["pilot"] = r["n2"]+metrics(ri.correction(g,s,p))[0,0]
        r["adjustedTrace"] = float(r["trace"])+r["n256"]-r["n2"]
    with (RECT/(name+".csv")).open("w",newline="") as f:
        w = csv.DictWriter(f,fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(name,len(rows),flush=True)


if __name__=="__main__":
    RECT.mkdir(exist_ok=True)
    manifest = json.loads((ROOT/"manifest.json").read_bytes())
    pending = {name for name in manifest if not (RECT/(name+".csv")).exists()}
    while pending:
        ready = [n for n in sorted(pending) if (CAUSES/(n+".csv")).exists()]
        if not ready:
            time.sleep(10)
        for name in ready:
            compare(name,manifest)
            pending.remove(name)
    records = []
    for f in sorted(RECT.glob("*.csv")):
        with f.open() as source:
            records.extend(csv.DictReader(source))
    with (OUT/"rect.csv").open("w",newline="") as f:
        w = csv.DictWriter(f,fieldnames=records[0].keys())
        w.writeheader()
        w.writerows(records)
