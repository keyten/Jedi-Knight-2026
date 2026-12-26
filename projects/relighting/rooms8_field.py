"""Offline paired spatial test of rooms8 SH1 and v2 against fresh scene traces."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import csv
import json
import time
import numpy as np
from . import campaign_points as cp
from .physical_audit import load
from .rooms8_campaign import ROOT, WORK, ag, bg, cpu, digest
from .rooms8_interiors import LAYERS

OUT = WORK/"field"
GROUPS = ["low", "high", "wall", "stair", "drop", "control"]


def scan(name):
    start = time.monotonic()
    manifest = json.loads((ROOT/"manifest.json").read_bytes())
    files = bg.bsp.archive_view()
    scene = ag.Scene(name, ROOT, LAYERS/"maps", files, None, manifest)
    layer = load(scene, LAYERS, name)
    reader = scene.reader(layer)
    world = bg.bsp.Bsp(name, files)
    groups, counts = [], []
    for i in range(2):
        floor, stats = cp.floors(world, scene.g, scene.space, 128, 19.25+64*i, 4000, 301+i)
        counts.append(stats)
        groups.extend([(0, floor+[0,0,24]), (1, floor+[0,0,56])])
        groups.extend(enumerate(cp.edges(scene.g, scene.space, floor, 400), 2))
    with (WORK/"play/controls.csv").open() as f:
        controls = [[float(row[k]) for k in "xyz"] for row in csv.DictReader(f)
                    if row["map"] == name and row["group"] == "rooms8"]
    groups.append((5, np.array(controls).reshape(-1,3)))
    points = np.vstack([p for _,p in groups])
    kinds = np.concatenate([np.full(len(p),k) for k,p in groups])
    _, ids = np.unique(points, axis=0, return_index=True)
    points, kinds = points[ids], kinds[ids]
    print(name, len(points), "start", flush=True)
    truth = np.vstack([ag.metrics(scene.trace(points[i:i+2048]))[:,:10]
                       for i in range(0,len(points),2048)])
    cpu.require(np.isfinite(truth).all())
    base = np.full_like(truth, np.nan)
    final = base.copy()
    level = np.full(len(points), -1)
    support = np.zeros(len(points))
    status = []
    for i,p in enumerate(points):
        info = {}
        value = reader.sample(p, details=info)
        status.append(info["result"])
        steps = info["levels"]
        support[i] = max((s.get("support",0) for s in steps), default=0)
        if value is not None:
            final[i] = ag.metrics(value)[:10]
            level[i] = max(s["level"] for s in steps if s.get("finalWeight",0)>0)
        coarse = reader.sample(p, depth=0) if len(steps)>1 else value
        if coarse is not None:
            base[i] = ag.metrics(coarse)[:10]
    cpu.require(np.array_equal(np.isfinite(final[:,0]), np.array(status)=="ok"))
    cp.save(OUT/(name+".npz"), p=points, group=kinds, status=np.array(status), level=level,
            support=support, truth=truth, base=base, final=final)
    cp.write(OUT/(name+".json"), cpu.encode(dict(scene=scene.identity, counts=counts,
        layer=digest(LAYERS/"maps"/name/"lighting/grid.sh1"), data=digest(OUT/(name+".npz")))))
    print(name, "done", round(time.monotonic()-start,1), flush=True)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    maps = sorted(json.loads((ROOT/"manifest.json").read_bytes()))
    with ProcessPoolExecutor(3, max_tasks_per_child=1) as pool:
        tasks = {m:pool.submit(scan,m) for m in maps if not (OUT/(m+".json")).exists()}
        for name, task in tasks.items():
            task.result()
