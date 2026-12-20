"""Paired SunEdge validation. Reads archived 08C, writes only a separate output."""
import argparse
import csv
import json
from pathlib import Path
import time

import numpy as np

from projects.relighting import campaign_bake as cb, campaign_points as cp
from projects.relighting.adaptive_audit import disk64
from projects.relighting.adaptive_sun import edge_data
from projects.relighting.campaign_points import ag, cpu, digest, write


def paths(scene, cores):
    # Rank by reference visibility alone. Keep one straight crossing per core.
    offsets = np.arange(1, 64, 2)/8
    unit = np.eye(3)
    routes = []
    for q in cores:
        lines = q+np.full((3, len(offsets), 3), 4.)+unit[:, None]*(offsets[:, None]-4)
        mask = scene.disk(lines.reshape(-1, 3)).reshape(3, len(offsets), 4)
        contrast = np.ptp(mask.mean(2), axis=1)
        for k in np.argsort(-contrast):
            a,b = lines[k, [0, -1]]
            if contrast[k] and scene.valid(a) and scene.valid(b) and scene.visible(a, b):
                routes.append(lines[k])
                break
    return routes


def stats(on, ref):
    err = abs(on-ref)
    return [round(float(x), 7) for x in (np.percentile(err[:, 0], 95), err[:, 0].max(),
            np.percentile(err[:, 1:4].max(1), 95), np.percentile(err[:, 4:10].max(1), 95),
            np.percentile(err[:, 10:].mean(1), 95))]


def inspect(scene, layer, cores, dest, row):
    sun = layer[3]
    keys = sorted(sun.cells)
    rng = np.random.default_rng(731)
    # Check candidate culling against the complete Embree scene, including ring.
    probes = np.repeat(keys, 8, axis=0)
    xyz = (probes+rng.uniform(.01, 7.99, probes.shape)).astype("f").astype(float)
    exact = scene.disk(xyz)
    local = np.array([sun.mask(tuple(q), p) for q,p in zip(probes,xyz)])
    row.update(cells=len(keys), rays=exact.size, lit=int(exact.sum()),
               mismatch=int((local != exact).sum()), maxTris=max(map(len, sun.cells.values())))
    # Uniform interior samples independent of edge selection, then separate transects.
    points = np.repeat(cores, 12, axis=0)+rng.uniform(.01, 7.99, (12*len(cores), 3))
    points = points[cp.available(scene.space, points)]
    lines = paths(scene, cores)
    row.update(routes=len(lines), free=len(points))
    p = np.vstack([points]+lines).astype("f").astype(float)
    if not len(p):
        return
    ref = ag.metrics(scene.trace(p))
    dense = disk64(scene, p)
    variants = {}
    for label, src in (("off", layer[:3]), ("on", layer)):
        reader = scene.reader(src)
        values = [reader.sample(q) for q in p]
        variants[label] = ag.metrics(np.stack([v if v is not None else np.full(31, np.nan) for v in values]))
    valid = np.isfinite(variants["on"][:, 0])
    np.testing.assert_array_equal(valid, np.isfinite(variants["off"][:, 0]))
    row["supported"] = int(valid[:len(points)].sum())
    for label, values in variants.items():
        mask = valid & (np.arange(len(p)) < len(points))
        if mask.any():
            row[label+"DC95"] = stats(values[mask], ref[mask])[0]
    np.savez_compressed(dest/"samples.npz", p=p, ref=ref, dense=dense, valid=valid, **variants)


def audit(payload):
    name, args, manifests, version = payload
    start = time.perf_counter()
    root = args.rooms5 if version == 5 else args.rooms4
    manifest = manifests[version]
    old = cb.checked(args.archive/name, manifests[4])
    scene_json = json.loads((root/"maps"/(name+".lightscene.json")).read_bytes())
    dest = args.output/str(version)/name
    dest.mkdir(parents=True, exist_ok=True)
    receipt = dest/"result.json"
    row = dict(map=name, rooms=version, scene=manifest[name]["sha256"], bsp=scene_json["bspSha256"])
    if receipt.exists():
        cached = json.loads(receipt.read_bytes())
        if cached["scene"] != row["scene"] or cached["code"] != digest(Path(__file__)):
            raise ValueError("stale output")
        return cached
    row["code"] = digest(Path(__file__))
    if not old["settings"]:
        row["state"] = "grid axes"
    elif not scene_json["environment"]["directional"]:
        row["state"] = "no disk"
    else:
        data = json.loads((args.archive/"maps"/name/"lighting/grid.sh1").read_bytes())
        if not data["levels"][-1][1] and not ag.PILOTS.get(name) and version == 4:
            row["state"] = "no 8 core"
        else:
            cfg = dict(data["settings"], neighborhoods=ag.PILOTS.get(name, []), sunEdges=True)
            # Reuse exact baked nodes only where scene and refinement stencil are unchanged.
            files = ag.bg.bsp.archive_view()
            maps = args.archive/"maps" if version == 4 else dest/"maps"
            targets = None if version == 4 else cfg["targets"]
            scene = ag.Scene(name, root, maps, files, targets, manifest)
            path = dest/"grid.sh1"
            if targets is not None or cfg["neighborhoods"]:
                ag.build(scene, path, cfg)
                data = json.loads(path.read_bytes())
            else:
                del data["sha256"]
                data["settings"] = cfg
                edge = edge_data(scene, data["levels"][-1][1])
                if edge and len(ag.pack(dict(data, edge=edge))) <= cfg["memory"]:
                    data["edge"] = edge
                write(path, ag.pack(data))
            row.update(layer=digest(path), base=scene.identity["base"], size=path.stat().st_size)
            layer = cpu.load(path, scene.identity, scene.layout, scene.coarse, cpu.sha(cpu.encode(cfg)))
            if layer is None:
                raise ValueError("invalid layer "+name)
            cores = data["levels"][-1][1]
            row["state"] = "active" if len(layer)==4 else ("budget" if cores else "no 8 core")
            if len(layer)==4:
                inspect(scene, layer, cores, dest, row)
    row["seconds"] = round(time.perf_counter()-start, 2)
    write(receipt, cpu.encode(row))
    return row


def run(args):
    files = ag.bg.bsp.archive_view()
    manifests = {k:ag.verify(folder, files) for k,folder in [(4,args.rooms4),(5,args.rooms5)]}
    if len(manifests[4]) != 34 or manifests[4].keys() != manifests[5].keys():
        raise ValueError("expected campaign manifests")
    jobs = [(name,args,manifests,k) for k in (4,5) for name in sorted(manifests[k])
            if k==4 or manifests[4][name]["sha256"] != manifests[5][name]["sha256"]]
    with cp.concurrent.futures.ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(audit, jobs))
    with (args.output/"maps.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, sorted(set().union(*(r.keys() for r in rows))))
        writer.writeheader()
        writer.writerows(rows)
    print("checked", len(rows), "mismatches", sum(r.get("mismatch", 0) for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("rooms4","rooms5","archive","output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--workers", type=int, default=2)
    run(parser.parse_args())
