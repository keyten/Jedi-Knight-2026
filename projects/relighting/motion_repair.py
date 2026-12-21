"""Offline SH1 repair from verified motion captures. No per-query overrides."""
import argparse
import json
from pathlib import Path
import shutil
import time

import numpy as np
from scipy.sparse import csr_matrix, eye
from scipy.sparse.linalg import splu

from . import adaptive_sun, full_cones, full_grid, full_motion as motion
from .campaign_points import ag, bg, cpu, digest, write


def peaks(labels, dc):
    result = np.zeros(len(dc), bool)
    moving = labels[:, 0] == 5
    for route in np.unique(labels[moving, 2]):
        ids = np.flatnonzero(moving & (labels[:, 2] == route))
        delta = np.diff(dc[ids])
        signs = (delta > .025).astype(int) - (delta < -.025).astype(int)
        result[ids[1:-1]] = signs[1:] * signs[:-1] == -1
    return result


def sample(scene, data, path, points, base, *, weights=False):
    write(path, ag.pack(data))
    layer = cpu.load(path, scene.identity, scene.layout, scene.coarse, cpu.sha(cpu.encode(data["settings"])))
    cpu.require(layer is not None)
    reader = scene.reader(layer)
    hit = motion.active(scene.layout, layer, points)
    values = base.copy()
    records = {}
    for i in np.flatnonzero(hit):
        info = {} if weights else None
        value = reader.sample(points[i], details=info)
        values[i] = np.nan if value is None else ag.metrics(value)
        if weights and value is not None:
            records[i] = (value, [(tuple(c["xyz"]), step["finalWeight"] * c["normalized"])
                                  for step in info["levels"] if step["finalWeight"] > 0
                                  for c in step["corners"] if c["normalized"] > 0])
    return reader, values, records


def bake_vertices(scene, data, keys, step_size):
    origin, step, dims = scene.layout
    end = origin+step*(dims-1)
    extra = {tuple(q) for c in keys for q in c+step_size*ag.STENCIL
             if np.all(q >= origin) and np.all(q <= end) and np.any((q-origin) % step)}
    extra.difference_update(tuple(row[:3]) for row in data["nodes"])
    if extra:
        xyz = np.array(sorted(extra))
        keep, records = ag.place(scene.space, scene.g, xyz)
        xyz, delta = xyz[keep], records["delta"][keep]
        if len(xyz):
            for q, a, v in zip(xyz, delta, scene.trace(xyz+delta).astype("f")):
                data["nodes"].append(q.tolist()+a.tolist()+v.tolist())


def expand(scene, data, points):
    origin, step, dims = scene.layout
    end = origin + step*(dims-1)
    keys = set(map(tuple, data["levels"][-1][1]))
    if not len(points):
        return
    cells = np.minimum((points-origin)//8, (end-origin)//8-1)
    keys.update(map(tuple, (origin+cells*8).astype(int).tolist()))
    keys = sorted(keys)
    if scene.scene["environment"]["directional"]:
        rejected, _ = full_cones.oversized(scene, keys)
        keys = sorted(set(keys)-set(rejected))
    data["levels"][-1][1] = keys
    bake_vertices(scene, data, keys, 8)
    edge = adaptive_sun.edge_data(scene, keys)
    if edge:
        data["edge"] = edge
    elif keys and scene.scene["environment"]["directional"]:
        raise ValueError("incomplete sun cones")


def project(data, reader, records, reference, selected):
    # Minimum-norm projection onto visible SH1 vertices. Keep BSP samples fixed.
    # Solve all 27 coefficients together, never bake a solar mask error into them.
    index = {tuple(v[:3]): i for i, v in enumerate(data["nodes"])}
    rows, columns, weights, errors = [], [], [], []
    for i in np.flatnonzero(selected):
        if i not in records:
            continue
        value, corners = records[i]
        diff = reference[i, :27]-value[:27]
        if reader.sun is not None:
            diff -= (reference[i, 27:]-value[27:]) @ reader.sun.sh
        for key, amount in corners:
            if key in index:
                rows.append(len(errors))
                columns.append(index[key])
                weights.append(amount)
        errors.append(diff)
    if not weights:
        return 0
    matrix = csr_matrix((weights, (rows, columns)), shape=(len(errors), len(index)))
    gram = matrix @ matrix.T + eye(len(errors))*.0001
    delta = matrix.T @ splu(gram.tocsc()).solve(np.array(errors))
    changed = np.flatnonzero(np.any(delta, axis=1))
    for j in changed:
        row = data["nodes"][j]
        # Bound extrapolation on poorly supported or conflicting observations.
        diffuse = np.array(row[6:33])
        if reader.sun is not None:
            diffuse -= np.array(row[33:]) @ reader.sun.sh
        limit = .75*max(1., np.linalg.norm(diffuse))
        factor = min(1., limit / np.linalg.norm(delta[j]))
        for channel in range(3):
            if delta[j, channel] < 0:
                factor = min(factor, max(0., -diffuse[channel]/delta[j, channel]))
        row[6:33] = (np.array(row[6:33])+factor*delta[j]).astype("f").tolist()
    return len(changed)

def observations(name, args, manifest, scene, data, path):
    archive = args.changed if (args.changed/name/"audit.json").exists() else args.original
    motion.cb.checked(archive/name, manifest)
    rows = motion.sh_review.load_rows(archive/name)
    p, labels = rows["points"], rows["labels"]
    base = ag.metrics(rows["grid"][:, 0])
    changed = motion.changed_corners(scene, p, archive/"maps"/name/"lighting", path.parent)
    reader, before, _ = sample(scene, data, path, p, base)
    for i in np.flatnonzero(changed):
        value = reader.sample(p[i], depth=0)
        base[i] = np.nan if value is None else ag.metrics(value)
        value = reader.sample(p[i])
        before[i] = np.nan if value is None else ag.metrics(value)
    return p, labels, base, before, rows["ref"], digest(archive/name/"audit.json")


def holdout(scene, reader, source, settings, p, training, dest):
    hold = np.unique(p[training], axis=0) + [2.125, -1.625, 1.375]
    hold = np.array([q for q in hold if scene.valid(q) and not np.any(np.all(p == q, axis=1))])
    errors = []
    if len(hold):
        actual = ag.metrics(scene.trace(hold))
        original = scene.reader(cpu.load(source, scene.identity, scene.layout, scene.coarse, settings))
        for q, ref in zip(hold, actual):
            a, b = original.sample(q), reader.sample(q)
            if a is not None and b is not None:
                errors.append([abs(ag.metrics(v)[:10]-ref[:10]) for v in (a, b)])
    np.savez(dest/"hold.npz", errors=np.array(errors).reshape(-1, 2, 10))
    return len(errors)


def verify_pass(scene, data, path, dest, probes, args, record, candidate, start, **counts):
    name = record["map"]
    folder = path.parent
    p, labels, truth, base = [probes[k] for k in ("p", "labels", "truth", "base")]
    limit = abs(base[:, 0]-truth[:, 0])
    reader, final, _ = sample(scene, data, path, p, base)
    np.savez(dest/"result.npz", final=final, candidate=candidate)
    error = final[:, 0]-truth[:, 0]
    diff = abs(error)-limit
    record["motion"].update(peaks=int(peaks(labels, error).sum()), worse=int((diff > 1e-6).sum()),
                            better=int((diff < -1e-6).sum()), maxWorse=float(np.nanmax(diff)),
                            remaining=int(((diff > 1e-6) & probes["worse"]).sum()), **counts)
    record["native"] = full_grid.replay(scene, folder, reader, dest, args.fixture)
    # Reuse exactly the same independent positions on every pass.
    spike, worse = probes["peak"], probes["worse"]
    affected = np.isin(labels[:, 2], labels[spike, 2])
    crossing = (labels[:, 0] == 5) & (abs(probes["new"][:, 0]-truth[:, 0]) > .009) & (affected | (spike.sum() >= 3))
    prior = args.original_grid/"maps"/name/"lighting/grid.sh1"
    cpu.require(digest(prior) == record["previous"])
    cfg = json.loads(prior.read_bytes())["settings"]
    tested = holdout(scene, reader, prior, cpu.sha(cpu.encode(cfg)), p, spike | worse | crossing, dest)
    record.update(holdout=tested, layer=digest(path), settings=cpu.sha(cpu.encode(data["settings"])),
                  seconds=record["seconds"]+time.perf_counter()-start)
    record["stats"][-1].update(nodes=len(data["nodes"]), bytes=path.stat().st_size,
                               sunCells=len(data.get("edge", {}).get("cells", [])))
    write(dest/"full.json", cpu.encode(record))


def build(payload):
    name, args, manifest = payload
    start = time.perf_counter()
    src = args.source
    dest = args.output/name
    folder = args.output/"maps"/name/"lighting"
    dest.mkdir(parents=True, exist_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    old = json.loads((src/name/"full.json").read_bytes())
    base_info = json.loads((src/name/"full-base.json").read_bytes())
    cpu.require(old["map"] == name and old["scope"] == "full-adaptive"
                and old["source"] == digest(src/name/"full-base.json"))
    for ext, sha in base_info["files"].items():
        cpu.require(ext in ("pos", "json", "rho", "bin", "alpha.json"))
        path = folder/("grid."+ext)
        shutil.copyfile(src/"maps"/name/"lighting"/path.name, path)
        cpu.require(digest(path) == sha)
    shutil.copyfile(src/name/"full-base.json", dest/"full-base.json")
    scene_path = name+".lightscene.json"
    shutil.copyfile(src/"maps"/scene_path, args.output/"maps"/scene_path)
    files = bg.bsp.archive_view()
    scene = ag.Scene(name, args.root, args.output/"maps", files, None, manifest)
    path = folder/"grid.sh1"
    source = src/"maps"/name/"lighting/grid.sh1"
    cpu.require(digest(source) == old["layer"])
    data = json.loads(source.read_bytes())
    cfg = data["settings"]
    cpu.require(cfg.get("alphaVisibility") == scene.alpha_hash)
    data.pop("sha256")
    p, labels, base, before, reference, audit = observations(name, args, manifest, scene, data, path)
    truth = ag.metrics(reference)
    baseline = abs(base[:, 0]-truth[:, 0])
    dc = before[:, 0]-truth[:, 0]
    spike = peaks(labels, dc)
    worse = abs(dc) > baseline+1e-6
    route = labels[:, 0] == 5
    affected = np.isin(labels[:, 2], labels[spike, 2])
    # Dense crossings on adjacent tracks share stencils, including the fading ring.
    crossing = route & (abs(dc) > .009) & (affected | (spike.sum() >= 3))
    training = spike | worse | crossing
    np.savez(dest/"probes.npz", p=p, labels=labels, base=base, new=before, truth=truth,
             peak=spike, worse=worse, hit=motion.active(scene.layout,
             cpu.load(path, scene.identity, scene.layout, scene.coarse, old["settings"]), p))
    expand(scene, data, p[training])
    cfg["motion"] = dict(version=1, audit=audit, previous=old["layer"])
    reader, candidate, records = sample(scene, data, path, p, base, weights=True)
    error = candidate[:, 0]-truth[:, 0]
    target = (abs(error) > baseline+1e-6) | peaks(labels, error)
    # Retain the fit at adjacent points already close to their reference.
    focus = {q for i in np.flatnonzero(target) for q, _ in records.get(i, (None, []))[1]}
    for i, (_, weights) in records.items():
        if abs(error[i]) < .025 and any(q in focus for q, _ in weights):
            target[i] = True
    fitted = project(data, reader, records, reference, target)
    del reader, records
    reader, final, _ = sample(scene, data, path, p, base)
    error = final[:, 0]-truth[:, 0]
    diff = abs(error)-baseline
    summary = dict(n=len(p), oldPeaks=int(spike.sum()), oldWorse=int(worse.sum()),
                   peaks=int(peaks(labels, error).sum()), worse=int((diff > 1e-6).sum()),
                   better=int((diff < -1e-6).sum()), maxWorse=float(np.nanmax(diff)),
                   remaining=int(((diff > 1e-6) & worse).sum()), fitted=fitted)
    print(name, summary, flush=True)
    np.savez(dest/"result.npz", final=final, candidate=candidate)
    native = full_grid.replay(scene, folder, reader, dest, args.fixture)
    tested = holdout(scene, reader, source, old["settings"], p, training, dest)
    stats = dict(nodes=len(data["nodes"]), bytes=path.stat().st_size,
                 sunCells=len(data.get("edge", {}).get("cells", [])))
    record = dict(scope="full-motion", map=name, source=old["source"], previous=old["layer"],
                  audit=audit, layer=digest(path), settings=cpu.sha(cpu.encode(cfg)), stats=[stats],
                  motion=summary, native=native, holdout=tested, seconds=time.perf_counter()-start)
    write(dest/"full.json", cpu.encode(record))
    return name, "verified", native


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "source", "output", "original", "changed", "fixture"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--maps", nargs="+", required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    args.output = args.output.resolve()
    if (Path("build").resolve() not in args.output.parents or len(set(args.maps)) != len(args.maps)
            or any((args.output/name).exists() for name in args.maps)
            or any(args.output.is_relative_to(v.resolve()) for v in
                   (args.source, args.root, args.original, args.changed))):
        parser.error("use a new output in build and unique maps")
    full_grid.cp.dispatch(build, args)
