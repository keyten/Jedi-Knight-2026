"""08C independent spatial sampling, including superimposed floors and routes."""
import argparse
import concurrent.futures
import json
from pathlib import Path
import time
from unittest.mock import patch

import numpy as np

from . import adaptive_grid as ag
from .adaptive_grid import bg, cpu


def digest(path):
    return bg.sha(path.read_bytes())


def write(path, data):
    temp = path.with_suffix(path.suffix+".tmp")
    temp.write_bytes(data)
    temp.replace(path)


def save(path, **arrays):
    temp = path.with_suffix(".tmp")
    with temp.open("wb") as f:
        np.savez_compressed(f, **arrays)
    temp.replace(path)


def available(space, points):
    # Same closed-brush rejection as 08A, grouped by BSP leaf.
    node = np.zeros(len(points), int)
    idx = np.arange(len(points))
    while len(idx):
        entry = space.nodes[node[idx]]
        plane = space.planes[entry[:, 0]]
        behind = bg.dot(plane[:, :3], points[idx]) < plane[:, 3]
        node[idx] = entry[np.arange(len(idx)), 1+behind.astype(int)]
        idx = idx[node[idx] >= 0]
    leaf = ~node
    ok = (space.leaves[leaf, :2] >= 0).all(1)
    order = np.flatnonzero(ok)
    if len(order):
        order = order[np.argsort(leaf[order], kind="stable")]
        for group in np.split(order, np.flatnonzero(np.diff(leaf[order]))+1):
            start, count = space.leaves[leaf[group[0]], 10:]
            for b in space.refs[start:start+count]:
                planes = space.brushes[b]
                if planes is not None:
                    ok[group] &= (points[group]@planes[:, :3].T > planes[:, 3]).any(1)
    return ok


def limit(rows, cap, seed):
    if cap and len(rows) > cap:
        # Random phase within each equally populated interval of spatial order.
        rng = np.random.default_rng(seed)
        return rows[((np.arange(cap)+rng.random(cap))*len(rows)/cap).astype(int)]
    return rows


def floors(w, g, space, step, offset, cap, seed):
    lo, hi = w.models[0]["mins"], w.models[0]["maxs"]
    axes = [np.arange(np.ceil((a-offset)/step)*step+offset, b, step) for a,b in zip(lo[:2],hi[:2])]
    xy = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 2)
    z = np.arange(np.floor(lo[2]/64)*64+32.25, hi[2]+64, 64)
    down = np.array([0., 0., -1.])
    hits = []
    for start in range(0, len(xy), 1024):
        block = xy[start:start+1024]
        p = np.column_stack([np.repeat(block, len(z), axis=0), np.tile(z, len(block))])
        tri, t = g.trace(p, np.broadcast_to(down, p.shape))
        keep = (tri >= 0) & ~g.sky[tri] & (t > 0) & (t <= 64) & (abs(g.normal[tri, 2]) >= .65)
        hits.append(p[keep]+t[keep, None]*down)
    floor = np.concatenate(hits) if hits else np.empty((0, 3))
    count = len(floor)
    floor = floor[available(space, floor-down)]
    # Require standing clearance. A column may have several walkable storeys.
    _, ceiling = g.trace(floor-down, np.broadcast_to(-down, floor.shape))
    floor = floor[ceiling > 56]
    floor = floor[available(space, floor-24*down) & available(space, floor-56*down)]
    stats = dict(columns=len(xy), levels=len(z), hits=count, clear=len(floor))
    floor = limit(floor, cap, seed)
    stats["used"] = len(floor)
    return floor, stats


def edges(g, space, floor, budget):
    # Probe close to door jambs, changes in tread height and unguarded drops.
    if not len(floor):
        return []
    p = np.repeat(floor+[0,0,32], 4, axis=0)
    d = np.tile(bg.AXES[[0,1,3,4]], (len(floor), 1))
    _, t = g.trace(p, d)
    jamb = (t >= 18) & (t < 64)
    near = p[jamb]+(t[jamb,None]-10)*d[jamb]
    q = p+d*32
    hit, dz = g.trace(q, np.broadcast_to([0.,0.,-1.], q.shape))
    stair = (t > 32) & (hit >= 0) & ~g.sky[hit] & (abs(dz-32) >= 3) & (abs(dz-32) <= 20)
    ledge = (t > 32) & (dz > 72)
    out = []
    for k, pts in enumerate([near, q[stair], p[ledge]+16*d[ledge]]):
        out.append(limit(pts[available(space, pts)], budget, 551+k))
    return out


def anchors(w, space):
    values = []
    for ent in w.entities:
        keys = ent["keys"]
        if keys.get("classname", "").lower().startswith(("waypoint", "info_player", "npc_")):
            xyz = np.fromstring(keys.get("origin",""), sep=" ")
            if xyz.shape == (3,) and np.isfinite(xyz).all():
                values.append(xyz+[0,0,24])
    p = np.unique(np.array(values).reshape(-1, 3), axis=0)
    return p[available(space, p)]


def routes(g, space, seeds):
    paths = []
    for center in seeds:
        for axis in np.eye(3)[:2]:
            p = center+np.arange(-64, 65, 8)[:,None]*axis
            ok = available(space, p)
            # No links across an occluder or a rejected sample.
            run = []
            for q, clear in zip(p, ok):
                if not clear or (run and not (ag.open_segment(space.nearby(run[-1], 8.01), q-run[-1])
                                              and g.trace(run[-1][None], axis[None])[1][0] >= 8)):
                    if len(run) >= 5:
                        paths.append(np.array(run))
                    run = []
                if clear:
                    run.append(q)
            if len(run) >= 5:
                paths.append(np.array(run))
    return paths


def collect(name, w, g, space, args):
    batches, counts = [], []
    for i in range(2):
        floor, stats = floors(w, g, space, args.step, args.offset+i*args.step/2, args.cap, 810+i)
        counts.append(stats)
        for height in (24, 56):
            batches.append((i, height, -1, floor+[0,0,height]))
        if not i:
            for kind, pts in enumerate(edges(g, space, floor, args.edges), 2):
                batches.append((kind, 32, -1, pts))
    seed = anchors(w, space)
    if not len(seed):
        seed = batches[0][-1]
    if not len(seed):
        seed = next(b[-1] for b in batches if len(b[-1]))
    centers = np.vstack([np.array(ag.PILOTS.get(name, [])).reshape(-1,3), limit(seed, args.routes, 863)])
    for j, path in enumerate(routes(g, space, centers)):
        batches.append((5, 0, j, path))
    p = np.concatenate([b[-1] for b in batches]).round(4)
    labels = np.concatenate([np.tile([k,h,j], (len(q),1)) for k,h,j,q in batches])
    # Training anchors depend only on BSP entities and prior 08A targets.
    targets = np.vstack([np.array(ag.PILOTS.get(name, [])).reshape(-1,3), limit(seed, args.anchors, 919)])
    return p, labels, np.unique(targets.round().astype(int), axis=0), counts


def prepare(payload):
    name, args, manifest = payload
    start = time.perf_counter()
    dest = args.output/name
    dest.mkdir(exist_ok=True)
    receipt, sample = dest/"points.json", dest/"points.npz"
    scene = (args.root/"maps"/(name+".lightscene.json")).read_bytes()
    identity = dict(scene=manifest[name]["sha256"], bsp=json.loads(scene)["bspSha256"],
                    code=digest(Path(__file__)), bake=digest(Path(bg.__file__)),
                    settings={k:vars(args)[k] for k in ("step","offset","cap","edges","routes","anchors")})
    if receipt.exists():
        meta = json.loads(receipt.read_bytes())
        if meta["identity"] != identity:
            raise ValueError("different sampling settings, use another output")
        if sample.exists() and digest(sample) == meta["points"]:
            return name, "resume", meta["rows"]
    files = bg.bsp.archive_view()
    w = bg.bsp.Bsp(name, files)
    raw = bg.bsp.read_member(files, "maps/"+name+".bsp")
    space = ag.Space(bg.bsp.bsp_lumps(raw), w.shader_cflags)
    g = bg.Geometry(w, np.ones((32, 3)))
    p, labels, targets, counts = collect(name, w, g, space, args)
    save(sample, points=p, labels=labels, targets=targets)
    write(receipt, cpu.encode(dict(identity=identity, points=digest(sample), counts=counts, rows=len(p),
                                   seconds=time.perf_counter()-start)))
    return name, len(p), [v["clear"] for v in counts], round(time.perf_counter()-start, 2)


def options():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("build/relighting/rooms4"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--maps", nargs="+")
    return parser


def dispatch(worker, args):
    args.output.mkdir(parents=True, exist_ok=True)
    manifest = ag.verify(args.root, bg.bsp.archive_view())
    if len(manifest) != 34 or not set(args.maps or []).issubset(manifest):
        raise ValueError("expected rooms4")
    names = args.maps or sorted(manifest, key=lambda m: -manifest[m]["sources"])
    with concurrent.futures.ProcessPoolExecutor(args.workers) as pool:
        futures = [pool.submit(worker, (name, args, manifest)) for name in names]
        for future in concurrent.futures.as_completed(futures):
            print(*future.result(), flush=True)


if __name__ == "__main__":
    parser = options()
    parser.add_argument("--step", type=int, default=128)
    parser.add_argument("--offset", type=float, default=31.5)
    parser.add_argument("--cap", type=int, default=2048)
    parser.add_argument("--edges", type=int, default=96)
    parser.add_argument("--routes", type=int, default=6)
    parser.add_argument("--anchors", type=int, default=4)
    args = parser.parse_args()
    if min(args.step, args.routes, args.anchors) <= 0 or min(args.cap, args.edges) < 0:
        parser.error("invalid sampling budget")
    dispatch(prepare, args)
