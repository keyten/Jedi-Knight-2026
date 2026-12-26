"""Rebuild the adaptive layer inside the two recessed pipe bays of t1_fatal."""
import argparse
import csv
from itertools import product
import json
from pathlib import Path
import shutil

import numpy as np

from . import full_grid, full_cones, adaptive_sun
from .motion_repair import bake_vertices
from .tube_sp import NAME, OUT, FILE, BIN, CAMERAS, ag, bg, od, capture

SOURCE = OUT/"surface"
DEST = OUT/"recess"
LIGHTS = Path("maps")/NAME/"lighting"
# The two modules share a 320 x 96 x 64 cavity bounded by trim, floor and glass.
BAYS = np.array([[192, -624, 4224], [-3968, 2960, 4608]])
VIEWS = [CAMERAS["recess-"+str(i)] for i in (124,189)]
TRACK = np.arange(12.5, 320, 8).tolist()


def probes():
    return [[float(x+u), float(y+85.44), float(z+6.16)] for x,y,z in BAYS for u in TRACK]


def cells(h, height):
    return sorted(tuple((corner+offset).tolist()) for corner in BAYS
                  for offset in product(range(0,320,h), range(0,96,h), range(0,height,h)))


def load(sc, path):
    data = json.loads(path.read_bytes())
    layer = ag.cpu.load(path, sc.identity, sc.layout, sc.coarse, bg.sha(ag.cpu.encode(data["settings"])))
    ag.cpu.require(layer is not None)
    return data, layer


def build():
    root = OUT/"campaign"
    manifest = json.loads((root/"manifest.json").read_bytes())
    receipt = json.loads((SOURCE/NAME/"full.json").read_bytes())
    original = SOURCE/LIGHTS/"grid.sh1"
    ag.cpu.require(receipt["layer"] == bg.sha(original.read_bytes()))
    sc = ag.Scene(NAME,root,SOURCE/"maps",bg.bsp.archive_view(),None,manifest)
    data, old = load(sc, original)
    before = sc.reader(old)
    directory = DEST/LIGHTS
    directory.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(SOURCE/"maps"/FILE, DEST/"maps"/FILE)
    for suffix in ("json", "bin", "rho", "pos", "transport.json"):
        f = "grid."+suffix
        shutil.copyfile(SOURCE/LIGHTS/f, directory/f)
    data.pop("sha256")
    cfg = data["settings"]
    cfg["recess"] = dict(source=receipt["layer"], origins=BAYS.tolist(), algorithm="bay-16-8-v1")
    print("verified",len(data["nodes"]),flush=True)
    for h, height in ((16,64),(8,24)):
        keys = cells(h,height)
        if h == 8:
            rejected, peak = full_cones.oversized(sc,keys)
            keys = sorted(set(keys)-set(rejected))
            print("sun",peak,len(rejected),flush=True)
        level = next(level for level in data["levels"] if level[0]==h)
        level[1] = sorted(set(map(tuple,level[1])) | set(keys))
        bake_vertices(sc,data,keys,h)
        print(h,len(keys),len(data["nodes"]),flush=True)
    data["edge"] = adaptive_sun.edge_data(sc,data["levels"][-1][1])
    ag.cpu.require(data["edge"] is not None)
    path = directory/"grid.sh1"
    path.write_bytes(ag.pack(data))
    data, layer = load(sc,path)
    reader = sc.reader(layer)
    targets = np.array([v[:3] for v in VIEWS]+probes())
    rng = np.random.default_rng(124189)
    hold = np.vstack([b+rng.uniform([4,4,2],[316,92,62],(256,3)) for b in BAYS])
    points = np.vstack([targets, [p for p in hold if sc.valid(p)]])
    # Replay the two camera positions, both tracks and independent volume probes.
    native = full_grid.replay_points(sc,directory,reader,DEST,BIN/"rend2_grid_fixture.exe",points)
    print("native",native,flush=True)
    truth = ag.metrics(sc.trace(points))
    rows = []
    for i,p in enumerate(points):
        row = dict(x=p[0],y=p[1],z=p[2],group="camera" if i<2 else "path" if i<len(targets) else "volume",
                   truth=truth[i,0])
        for key,r in [("before",before),("after",reader)]:
            log = []
            v = r.sample(p,log=log)
            row[key] = float(ag.metrics(v)[0]) if v is not None else None
            row[key+"Support"] = max((s[1] for s in log), default=0)
        rows.append(row)
    with (DEST/"cpu.csv").open("w",newline="") as stream:
        writer = csv.DictWriter(stream,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print(rows[:2],flush=True)
    ag.cpu.require(all(r["after"] is not None for r in rows[:2]))
    index,pairs,stats = od.bake_pairs(sc,layer,"sun")
    blob = od.encode_adaptive(sc.identity["base"],data["sha256"],"sun",index,len(sc.coarse),pairs)
    (directory/"grid.od2").write_bytes(blob)
    stats.update(sha256=bg.sha(blob),base=len(sc.coarse),extra=len(layer[1]))
    report = dict(layer=bg.sha(path.read_bytes()),native=native,sun=stats)
    (DEST/"receipt.json").write_bytes(ag.cpu.encode(report))
    print(report,flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["build", "before", "after"])
    args = parser.parse_args()
    if args.action == "build":
        build()
    else:
        prior = args.action == "before"
        capture("surface" if prior else "recess", "bay"+args.action, walk=prior,
                views=VIEWS, points=probes())
