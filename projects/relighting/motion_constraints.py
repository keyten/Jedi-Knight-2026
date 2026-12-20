"""Recheck shared vertices and constrain the remaining motion residuals."""
import argparse
from pathlib import Path
import json
import shutil
import time

import numpy as np
from scipy.sparse import csr_matrix

from . import full_grid, full_motion as motion
from .campaign_points import ag, bg, cpu, digest
from .motion_repair import bake_vertices, expand, verify_pass, sample, peaks


def constrain(data, reader, records, reference, labels, base):
    """Project only violated rows, with fixed disk masks and nonnegative residual DC."""
    index = {tuple(v[:3]): i for i, v in enumerate(data["nodes"])}
    ids = sorted(records)
    rows, cols, weights = [], [], []
    for j, i in enumerate(ids):
        for key, w in records[i][1]:
            if key in index:
                rows.append(j)
                cols.append(index[key])
                weights.append(w)
    if not weights:
        return 0
    matrix = csr_matrix((weights, (rows, cols)), shape=(len(ids), len(index)))
    original = np.array([v[6:33] for v in data["nodes"]])
    residual = original.copy()
    value = np.array([records[i][0] for i in ids])
    diff = reference[ids, :27]-value[:, :27]
    if reader.sun is not None:
        residual -= np.array([v[33:] for v in data["nodes"]]) @ reader.sun.sh
        diff -= (reference[ids, 27:]-value[:, 27:]) @ reader.sun.sh
    dc = ag.metrics(value)[:, 0]-ag.metrics(reference[ids])[:, 0]
    limit = abs(base[ids, 0]-ag.metrics(reference[ids])[:, 0])
    delta = np.zeros_like(original)
    # Restore the neighbourhood if a shared vertex changes an adjacent cell.
    for iteration in range(64):
        change = matrix @ delta
        error = dc + ag.metrics(change)[:, 0]
        trace = np.full(len(labels), np.nan)
        trace[ids] = error
        jump = peaks(labels, trace)[ids]
        bad = np.flatnonzero((abs(error) > limit+8e-7) | jump)
        if not len(bad):
            break
        for j in bad:
            a, b = matrix.indptr[j:j+2]
            keys, w = matrix.indices[a:b], matrix.data[a:b]
            if not len(w):
                continue
            gap = diff[j]-w @ delta[keys]
            # Relax instead of inverting nearly dependent or weakly supported rows.
            scale = .85
            if iteration >= 16 and np.isfinite(limit[j]) and not jump[j]:
                # Alternate projections onto the allowed error intervals. Two probes
                # can share their only free vertex and disagree about its optimum.
                current = abs(float(ag.metrics(gap)[0]))
                scale = max(0., 1.-limit[j]/max(current, 1e-12))
            update = delta[keys] + np.outer(w, gap)*(scale/max(.001, w@w))
            ceiling = np.maximum(512., np.linalg.norm(residual[keys], axis=1))
            update /= np.maximum(1., np.linalg.norm(update, axis=1)/ceiling)[:, None]
            update[:, :3] = np.maximum(update[:, :3], -np.maximum(0., residual[keys, :3]))
            delta[keys] = update
    # Re-project with the saturated (black) corners removed from the free
    # set. Scale the entire residual, preserving its angular distribution.
    for _ in range(8):
        error = dc + ag.metrics(matrix @ delta)[:, 0]
        bad = np.flatnonzero(abs(error) > limit+1e-6)
        if not len(bad):
            break
        for j in bad:
            a, b = matrix.indptr[j:j+2]
            keys, w = matrix.indices[a:b], matrix.data[a:b]
            available = residual[keys]+delta[keys]
            light = ag.metrics(available)[:, 0]
            energy = w @ light
            if error[j] > 0 and energy > 0:
                delta[keys] -= min(1., error[j]/energy)*available
    changed = np.flatnonzero(np.any(delta, axis=1))
    for j in changed:
        data["nodes"][j][6:33] = (original[j]+delta[j]).astype("f").tolist()
    return len(changed)


def fill_support(scene, data, points):
    origin, step, dims = scene.layout
    end = origin+step*(dims-1)
    keys = set(map(tuple, data["levels"][2][1]))
    cells = np.minimum((np.array(points)-origin)//16, (end-origin)//16-1)
    added = set(map(tuple, (origin+cells*16).astype(int).tolist()))-keys
    data["levels"][2][1] = sorted(keys | added)
    bake_vertices(scene, data, added, 16)


def finish(payload):
    name, args, manifest = payload
    start = time.perf_counter()
    src = args.source
    record = json.loads((src/name/"full.json").read_bytes())
    dest = args.output/name
    folder = args.output/"maps"/name/"lighting"
    folder.parent.parent.mkdir(parents=True, exist_ok=True)
    cpu.require(record["scope"] == "full-motion" and record["map"] == name)
    scene_path = name+".lightscene.json"
    shutil.copyfile(src/"maps"/scene_path, args.output/"maps"/scene_path)
    shutil.copytree(src/"maps"/name/"lighting", folder)
    path = folder/"grid.sh1"
    cpu.require(digest(path) == record["layer"])
    if not args.disagreement and not record["motion"]["peaks"] and not record["motion"]["worse"]:
        shutil.copytree(src/name, dest)
        return name, "clean"
    dest.mkdir()
    for file in ("probes.npz", "full-base.json"):
        shutil.copyfile(src/name/file, dest/file)
    archive = args.changed if (args.changed/name/"audit.json").exists() else args.original
    cpu.require(digest(archive/name/"audit.json") == record["audit"])
    rows = motion.sh_review.load_rows(archive/name)
    probes = np.load(dest/"probes.npz")
    p, labels, truth, base = [probes[k] for k in ("p", "labels", "truth", "base")]
    np.testing.assert_array_equal(p, rows["points"])
    old = np.load(src/name/"result.npz")
    data = json.loads(path.read_bytes())
    data.pop("sha256")
    data["settings"]["motion"]["constraintPass"] = 2
    scene = ag.Scene(name, args.root, args.output/"maps", bg.bsp.archive_view(), None, manifest)
    limit = abs(base[:, 0]-truth[:, 0])
    error = old["final"][:, 0]-truth[:, 0]
    bad = (abs(error) > limit+1e-6) | peaks(labels, error)
    if args.disagreement:
        from tools.rend2.grid_peaks_fit import observations
        dense = np.load(args.dense/(name+".npz"))
        old_sp, _, old_hash = observations(args.disagreement, "old", name, probes, dense)
        sp, _, current_hash = observations(args.disagreement, "final", name, probes, dense)
        cpu.require(current_hash == record["layer"] and old_hash == record["previous"])
        bad[dense["ids"]] |= abs(sp) > abs(old_sp)+1e-6
        data["settings"]["motion"]["disagreement"] = current_hash
    keys = set(map(tuple, data["levels"][-1][1]))
    added = [q for q in p[bad] if tuple(q//8*8) not in keys]
    if added:
        expand(scene, data, np.array(added))
    reader, candidate, records = sample(scene, data, path, p, base, weights=True)
    # At a blocked cell corner all the weight can disappear even in the core.
    # Try an intermediate support stencil rather than weakening the visibility gate.
    weak = []
    for i in np.flatnonzero(bad):
        log = []
        reader.sample(p[i], log=log)
        if any(level == 4 and support < .25 for level, support, *_ in log):
            weak.append(p[i])
    if weak:
        fill_support(scene, data, weak)
        del reader, records
        reader, candidate, records = sample(scene, data, path, p, base, weights=True)
    count = constrain(data, reader, records, rows["ref"], labels, base)
    del reader, records
    verify_pass(scene, data, path, dest, probes, args, record, candidate, start, constrained=count)
    return name, record["motion"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "source", "output", "original", "changed", "fixture", "original_grid"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--maps", nargs="+", required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--disagreement", type=Path)
    parser.add_argument("--dense", type=Path)
    args = parser.parse_args()
    if args.disagreement and not args.dense:
        parser.error("missing dense reference")
    args.output = args.output.resolve()
    if (Path("build").resolve() not in args.output.parents or len(set(args.maps)) != len(args.maps)
            or any((args.output/name).exists() for name in args.maps)
            or any(args.output.is_relative_to(v.resolve()) for v in
                   (args.source, args.root, args.original, args.changed, args.original_grid))):
        parser.error("use a new output in build and unique maps")
    full_grid.cp.dispatch(finish, args)
