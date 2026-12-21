"""Add independent, accepted-query SH1 cores to an immutable rooms8 layer."""
import argparse
import json
from pathlib import Path
import shutil
import time
from types import SimpleNamespace
from zipfile import ZipFile

import numpy as np

from . import campaign_points as cp, object_campaign, rect_grid
from .campaign_points import ag, bg, cpu, digest, write
from .motion_repair import bake_vertices

ROOT = Path("build/cell15")
BASE = ROOT/"base"
MAPS = ("t1_surprise", "academy1", "t2_dpred", "t2_wedge", "t3_rift")
SHA = "117dfa00647ffac476bbb59a817739e5a12ad9c13b22ff28fc17671918aa63b4"
TIERS = (24, 96)
H = 16


def prepare(archive, names):
    import hashlib
    with archive.open("rb") as f:
        cpu.require(hashlib.file_digest(f, "sha256").hexdigest() ==
                    archive.with_suffix(".sha256").read_text().split()[0] == SHA)
    with ZipFile(archive) as z:
        for n in names:
            for key in z.namelist():
                if key.startswith((f"maps/{n}/", f"receipts/{n}/")) or key == f"maps/{n}.lightscene.json":
                    z.extract(key, BASE)


def open_scene(n):
    files = bg.bsp.archive_view()
    manifest = {n: dict(sha256=digest(BASE/"maps"/(n+".lightscene.json")))}
    scene = ag.Scene(n, BASE, BASE/"maps", files, None, manifest)
    folder = BASE/"maps"/n/"lighting"
    receipt = json.loads((BASE/"receipts"/n/"full.json").read_bytes())
    path = folder/"grid.sh1"
    cpu.require(digest(path) == receipt["layer"])
    data = json.loads(path.read_bytes())
    cpu.require("rectIntegral" not in data["settings"] and "tubeTransport" not in data["settings"]
                and "area4" in json.loads((folder/"grid.json").read_bytes())["generator"])
    layer = cpu.load(path, scene.identity, scene.layout, scene.coarse, receipt["settings"])
    cpu.require(layer is not None)
    return scene, scene.reader(layer), data, bg.bsp.Bsp(n, files), manifest


def groups(scene, world, floor):
    body = floor+[0, 0, 24]
    clear = np.ones(len(body), bool)
    for d in bg.AXES[[0, 1, 3, 4]]:
        for z in (0, 24):
            p = body+[0, 0, z]
            clear &= scene.g.trace(p, np.broadcast_to(d, p.shape))[1] > 14
            clear &= cp.available(scene.space, p+14*d)
    anchors = cp.anchors(world, scene.space)
    near = np.zeros(len(body), bool)
    if len(anchors):
        _, ids = bg.cKDTree(anchors).query(body, k=min(8, len(anchors)))
        for col in ids.reshape(len(body), -1).T:
            v = anchors[col]-body
            dist = np.linalg.norm(v, axis=1)
            ok = np.flatnonzero(clear & ~near & (dist <= 384) & (abs(v[:, 2]) <= 128))
            if len(ok):
                near[ok] = scene.g.trace(body[ok], bg.unit(v[ok]))[1] >= dist[ok]
    return np.where(near, "near", np.where(clear, "remote", "tight"))


def residual(a, sun):
    values = a.copy()
    if sun is not None:
        values[..., :27] -= values[..., 27:] @ sun.sh
    return ag.metrics(values)[..., :10]


def score(values):
    return np.maximum.reduce([values[..., 0], .5*values[..., 1:4].max(-1),
                              .25*values[..., 4:10].max(-1)])


def select(scene, reader, world, cap):
    # Keep every existing interpolation domain, including the outer ring.
    origin, step, dims = scene.layout
    cpu.require(not np.any(step % H))
    end = origin+step*(dims-1)
    floor, _ = cp.floors(world, scene.g, scene.space, 64, 11.5, cap, 151)
    kind = groups(scene, world, floor)
    pool = floor[kind != "tight"]
    samples = pool+[0, 0, 36]
    # Reject any overlap with an old cell (lookup already includes its halo).
    # The new smooth transition occupies 1.5 steps from the core centre.
    centers = [np.array(c)+h*.5 for h, cells in reader.levels for c in cells]
    radii = np.array([h*.5 for h, cells in reader.levels for _ in cells])
    max_radius = radii.max()
    tree = bg.cKDTree(centers)
    probes, coarse, stats = [], [], []
    for p in samples:
        q = origin+(p-origin)//H*H
        if np.any(q < origin) or np.any(q+H > end):
            continue
        mid = q+H*.5
        ids = tree.query_ball_point(mid, 1.5*H+max_radius, p=np.inf)
        if len(ids) and np.any(np.max(abs(tree.data[ids]-mid), axis=1) < radii[ids]+1.5*H):
            continue
        info = {}
        a = reader.sample(p, details=info)
        if a is None:
            continue
        corners = np.array([reader.nodes[tuple(c["xyz"])][1] for c in info["levels"][0]["corners"]
                            if c["state"] == "visible"])
        span = score(np.ptp(residual(corners, reader.sun), axis=0))
        mask = int(np.any(np.ptp(corners[:, 27:], axis=0)))
        probes.append(p)
        coarse.append(a)
        stats.append((tuple(q.astype(int).tolist()), float(span), mask))
    if not probes:
        return [], []
    truth = np.vstack([scene.trace(np.array(probes[i:i+1024])) for i in range(0, len(probes), 1024)])
    error = score(abs(residual(truth, reader.sun)-residual(np.array(coarse), reader.sun)))
    rows = [dict(cell=q, span=s, mask=m, interior=float(e)) for (q, s, m), e in zip(stats, error)]
    ranking = sorted(rows, key=lambda r: (-r["interior"], r["cell"]))
    return list(dict.fromkeys(r["cell"] for r in ranking if r["interior"] > .0125)), rows


def budget(data, limit, base):
    cfg = data["settings"]
    count = len(data["nodes"])
    cells = sum(len(c) for h, c in data["levels"])
    free = min(cfg["nodes"]-count, (object_campaign.CAMPAIGN_LIMIT-1024)//216-base-count)
    return max(0, min(limit, free//64, (cfg["memory"]-count*160-cells*2048)//(64*160+2048)))


def bake(n, scene, data, manifest, cells, tier, *, output=ROOT):
    dest = output/str(tier)
    folder = dest/"maps"/n/"lighting"
    source = BASE/"maps"/n/"lighting"
    folder.mkdir(parents=True)
    for ext in ("bin", "rho", "pos", "json", "oc1"):
        shutil.copyfile(source/("grid."+ext), folder/("grid."+ext))
    shutil.copyfile(BASE/"maps"/(n+".lightscene.json"), dest/"maps"/(n+".lightscene.json"))
    h, old = data["levels"][2]
    cpu.require(h == H)
    added = cells[:budget(data, tier, len(scene.coarse))]
    payload = dict(data, nodes=data["nodes"].copy(), levels=data["levels"].copy(),
                   settings=dict(data["settings"], fieldCells=len(added)))
    del payload["sha256"]
    payload["levels"][2] = [H, sorted(set(map(tuple, old)).union(added))]
    start = time.perf_counter()
    bake_vertices(scene, payload, added, H)
    blob = ag.pack(payload)
    cpu.require(len(blob) <= payload["settings"]["memory"])
    write(folder/"grid.sh1", blob)
    receipt = dict(map=n, parent=digest(source/"grid.sh1"), layer=cpu.sha(blob),
                   settings=cpu.sha(cpu.encode(payload["settings"])), nodes=len(payload["nodes"]),
                   levels=[len(c) for _, c in payload["levels"]], added=added)
    (dest/n).mkdir(exist_ok=True)
    write(dest/n/"full.json", cpu.encode(receipt))
    traced = time.perf_counter()-start
    split = dest/"split"
    split.mkdir(exist_ok=True)
    object_campaign.build((n, SimpleNamespace(source=dest, output=split), manifest))
    od = json.loads((split/n/"od.json").read_bytes())
    cpu.require(od["sha256"] == digest(split/n/"grid.od2") and od["layer"] == receipt["layer"]
                and od["key"] ==
                json.loads((BASE/"receipts"/n/"od.json").read_bytes())["key"])
    shutil.copyfile(split/n/"grid.od2", folder/"grid.od2")
    if (source/"grid.rx1").exists():
        rect_grid.write_layer(scene, n, dest, dest/"rect")
        shutil.copyfile(dest/"rect"/n/"grid.rx1", folder/"grid.rx1")
    sizes = {f.suffix: f.stat().st_size-(source/f.name).stat().st_size for f in folder.glob("grid.*")}
    return dict(tier=tier, cells=len(added), nodes=receipt["nodes"]-len(data["nodes"]),
                bytes=sizes, shSeconds=traced, totalSeconds=time.perf_counter()-start)


def run(n):
    scene, reader, data, world, manifest = open_scene(n)
    start = time.perf_counter()
    cells, rows = select(scene, reader, world, 3072)
    cost = dict(probes=len(rows), selection=time.perf_counter()-start, tiers=[])
    write(ROOT/(n+".scores"), cpu.encode(rows))
    print(n, len(rows), len(cells), flush=True)
    for tier in TIERS:
        cost["tiers"].append(bake(n, scene, data, manifest, cells, tier))
        print(n, cost, flush=True)
        write(ROOT/(n+".cost"), cpu.encode(cost))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--maps", nargs="+", choices=MAPS, default=MAPS)
    args = parser.parse_args()
    if args.archive:
        prepare(args.archive, args.maps)
    for name in args.maps:
        run(name)
