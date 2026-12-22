"""Independent floor, stencil and bidirectional sweep tests for field_grid."""
import csv
import json
import sys
import time

import numpy as np

from .field_grid import BASE, ROOT, MAPS, H, open_scene, groups
from .campaign_points import ag, bg, cpu, digest, save, floors

CONTROLS = dict(t1_surprise=[[1939.25,5267.25,392], [1260,1968,932]],
                t2_dpred=[[3603.25,-2412.75,-73.5625]], academy1=[[-1580.75,-556.75,672]],
                t2_wedge=[[3008,-1536,-80]], t3_rift=[[38.2454,-1630.1415,-2757.967]])
NAMES = ["v2", "current", "24", "96"]


def table(path, rows):
    with path.open("w", newline="") as f:
        if rows:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


def stencil(scene, reader, n):
    rows = []
    for k, point in enumerate(CONTROLS[n]):
        p = np.array(point, float)
        info = {}
        reader.sample(p, details=info)
        for level in info["levels"]:
            if not level.get("finalWeight"):
                continue
            lo, h = np.array(level["cell"]), np.array(level["step"])
            probes = [p]
            for c in level["corners"]:
                if c["end"] is not None:
                    probes.append(c["end"])
            rng = np.random.default_rng(15)
            probes.extend(q for q in lo+h*rng.uniform(.04,.96,(36,3)) if scene.valid(q))
            # Include nearby distinct positions even in thin cavities.
            probes.extend(q for q in p+rng.uniform(-5,5,(32,3)) if
                          np.all((lo < q) & (q < lo+h)) and scene.valid(q))
            points = np.array(probes)
            env = scene.scene["environment"]
            def direct(src, disk, dome):
                model = dict(scene.scene, sources=src, environment=dict(directional=disk, dome=dome))
                return bg.illuminate(scene.g, model, scene.cookies, points)[:,0]@ag.Y*.2820947918e-4
            sun = direct([], env["directional"], None)
            sky = direct([], None, env["dome"])
            lamps = direct(scene.scene["sources"], None, None)
            full = ag.metrics(scene.trace(points))[:,0]
            parts = np.column_stack([sun, sky, lamps, full-sun-sky-lamps])
            i = 1
            estimate = np.zeros(4)
            def add(label, pos, state, weight, v, grid):
                rows.append(dict(map=n, control=k, level=level["level"], kind=label, x=pos[0], y=pos[1],
                                 z=pos[2], state=state, weight=weight, disk=v[0], sky=v[1], local=v[2],
                                 bounce=v[3], dc=sum(v), grid=grid))
            for c in level["corners"]:
                q = c["end"]
                if q is None:
                    add("corner", c["xyz"], "absent", 0, [np.nan]*4, np.nan)
                    continue
                val = ag.metrics(reader.nodes[tuple(c["xyz"])][1])[0]
                np.testing.assert_allclose(val, full[i], atol=2e-5, rtol=1e-5)
                add("corner", q, c["state"], c["normalized"], parts[i], val)
                estimate += c["normalized"]*parts[i]
                i += 1
            if level["resolvedDisk"] is not None:
                diff = np.subtract(level["resolvedDisk"], level["interpolatedDisk"])
                estimate[0] += (diff@reader.sun.sh)[:3]@ag.Y*.2820947918e-4
            add("interpolated", p, "", level["finalWeight"], estimate, np.nan)
            for j in [0, *range(i, min(len(points), i+6))]:
                value = reader.sample(points[j])
                add("target" if j == 0 else "inside", points[j], "", 1, parts[j],
                    np.nan if value is None else ag.metrics(value)[0])
    table(ROOT/(n+".stencil.csv"), rows)


def extend(reader, n, data, tier):
    dest = ROOT/str(tier)
    receipt = json.loads((dest/n/"full.json").read_bytes())
    path = dest/"maps"/n/"lighting/grid.sh1"
    cpu.require(receipt["layer"] == digest(path))
    layer = json.loads(path.read_bytes())
    sha = layer.pop("sha256")
    cpu.require(cpu.sha(cpu.encode(layer)) == sha and layer["inputs"] == data["inputs"])
    cpu.require(layer["disk"] == data["disk"] and layer.get("edge") == data.get("edge"))
    cpu.require(layer["levels"][:2] == data["levels"][:2] and layer["levels"][3:] == data["levels"][3:])
    cells = set(map(tuple, data["levels"][2][1])).union(map(tuple, receipt["added"]))
    cpu.require(sorted(cells) == list(map(tuple, layer["levels"][2][1])))
    old = len(data["nodes"])
    cpu.require(layer["nodes"][:old] == data["nodes"])
    for row in layer["nodes"][old:]:
        q = tuple(row[:3])
        reader.nodes[q] = np.add(q,row[3:6]), np.array(row[6:])
    h, lookup = reader.levels[2]
    cpu.require(h == H)
    for c in receipt["added"]:
        q = np.array(c)
        for offset in cpu.RING:
            boxes = lookup.setdefault(tuple(q+h*offset), [])
            if not any(np.array_equal(q,v) for v in boxes):
                boxes.append(q)
    return receipt["added"]


def audit(n):
    scene, reader, data, world, _ = open_scene(n)
    stencil(scene, reader, n)
    print("stencil", n, flush=True)
    floor, _ = floors(world, scene.g, scene.space, 96, 27.75, 1024, 995)
    # Second local XY lattice around the chosen cells, intersect floors again.
    centers = np.array(json.loads((ROOT/"96"/n/"full.json").read_bytes())["added"])+8.
    p = centers+[2.75,-3.25,12.]
    down = np.tile([0.,0.,-1.], (len(p),1))
    tri, dist = scene.g.trace(p, down)
    use = (tri>=0) & (dist>18) & (dist<76) & (abs(scene.g.normal[tri,2])>=.65)
    extra = p[use]+dist[use,None]*down[use]
    extra = np.array([q for q in extra if all(scene.valid(q+[0,0,z]) for z in (1,30,46,56))
                      and scene.visible(q+[0,0,1],q+[0,0,56])]).reshape(-1,3)
    kind = groups(scene, world, np.vstack([floor,extra]))
    labels = np.tile(np.where(np.arange(len(kind))<len(floor), "floor", "local"),2)
    points = np.vstack([np.vstack([floor,extra])+[0,0,z] for z in (30,46)])
    routes = []
    for j, c in enumerate(centers[:8]):
        d = np.eye(3)[j%2]
        routes.append(c+[.125,2.875,-1.25]+np.arange(-25,25.1,.5)[:,None]*d)
    points = np.vstack([points,*routes])
    labels = np.r_[labels,np.full(len(routes)*101,"route")]
    kind = np.r_[kind,kind,np.full(len(routes)*101,"route")]
    truth = np.full((len(points),10), np.nan)
    valid = np.array([scene.valid(p) for p in points])
    ids = np.flatnonzero(valid)
    for i in range(0,len(ids),1024):
        batch = ids[i:i+1024]
        truth[batch] = ag.metrics(scene.trace(points[batch]))[:,:10]
    values = np.full((4,len(points),10), np.nan)
    statuses = np.full((4,len(points)), "solid", dtype="U12")
    costs = []
    for j, name in enumerate(NAMES):
        if j>=2:
            extend(reader,n,data,int(name))
        begin = time.perf_counter()
        for i in ids:
            info = {}
            a = reader.sample(points[i], depth=0 if not j else 9, details=info)
            statuses[j,i] = info["result"]
            if a is not None:
                values[j,i] = ag.metrics(a)[:10]
        costs.append(time.perf_counter()-begin)
    save(ROOT/(n+".audit.npz"), p=points, group=kind, label=labels, truth=truth,
         values=values, status=statuses, seconds=costs)
    print(n, costs, flush=True)


if __name__ == "__main__":
    for n in sys.argv[1:] or MAPS:
        audit(n)
