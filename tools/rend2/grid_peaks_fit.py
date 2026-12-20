"""Constrain visible SH1 residual energy using paired SP calibration rays."""
import argparse
import json
from pathlib import Path
import re
import shutil
import time

import numpy as np
from scipy.optimize import linprog

from projects.relighting import full_grid
from projects.relighting.campaign_points import ag, bg, cpu, digest
from projects.relighting.motion_repair import sample, verify_pass
from .grid_peaks_report import extract
from .grid_runtime_check import read


def weights(row):
    out = {}
    rays = []
    for line in row.splitlines():
        if "RefineRay " in line:
            _, ref, _, _, _, w, blocked = line.split("RefineRay ")[1].split()
            if int(ref) > 0 and blocked == "blocked=0":
                rays.append((int(ref)-1, float(w)))
        if "RefineStep " in line:
            _, support, mix, _ = line.split("RefineStep ")[1].split()
            alpha = float(mix.split("=")[1])
            if alpha:
                out = {i: w*(1-alpha) for i, w in out.items() if alpha < 1}
                for i, w in rays:
                    out[i] = out.get(i, 0.) + w*alpha/float(support.split("=")[1])
            rays = []
    return out


def observations(root, case, name, probes, dense):
    paths = list(root.glob(case+"*/home/base/maps/"+name+"/lighting/grid.sh1"))
    cpu.require(len(paths) == 1)
    text = read(root, paths[0].parents[5].name)
    dc, _ = extract(text, name, probes, dense["ids"])
    body = text.split("BEGIN_"+name+"\n", 1)[1].split("START_PROBES", 1)[1].split("STOP_PROBES", 1)[0]
    return dc-dense["dc"], body.split("GridStart ")[1:], digest(paths[0])


def fit(data, error, previous, blocks, cpu_error, limits, records, sun):
    # Only change extra nodes that contributed to a measured regression.
    nodes = sorted(data["nodes"], key=lambda row: row[:3])
    rays = [weights(row) for row in blocks]
    bad = abs(error) > abs(previous)+1e-6
    keys = sorted(set().union(*(rays[i] for i in np.flatnonzero(bad))))
    if not keys:
        return 0
    lookup = {tuple(nodes[j][:3]): j for j in keys}
    diffuse = np.array([nodes[i][6:33] for i in keys])
    if sun is not None:
        diffuse -= np.array([nodes[i][33:] for i in keys]) @ sun.sh
    energy = ag.metrics(diffuse)[:, 0]
    constraints, upper = [], []

    def add(w, err, bound):
        if not np.isfinite(err+bound):
            return
        row = energy*np.array([w.get(k, 0.) for k in keys])
        if row.any():
            constraints.extend((row, -row))
            upper.extend((max(0., bound)-err, max(0., bound)+err))

    for j, w in enumerate(rays):
        # Allow only limited drift in neighbouring samples.
        bound = min(abs(previous[j])+3e-7, abs(error[j])+.001)
        add(w, error[j], bound)
    for i, (_, corners) in records.items():
        w = {}
        for q, amount in corners:
            if q in lookup:
                k = lookup[q]
                w[k] = w.get(k, 0.)+amount
        if w:
            add(w, cpu_error[i], min(limits[i]+8e-7, abs(cpu_error[i])+.001))
    if not constraints:
        return 0
    # L1 cost in relative gain with slack for incompatible visibility.
    matrix = np.array(constraints)
    m, n = matrix.shape
    A = np.hstack((matrix, -matrix, -np.eye(m)))
    fit = linprog(np.r_[np.ones(2*n), np.full(m, 1e7)], A_ub=A, b_ub=upper, bounds=(0., .3))
    cpu.require(fit.success)
    gain = fit.x[:n]-fit.x[n:2*n]
    for j, k in enumerate(keys):
        nodes[k][6:33] = (nodes[k][6:33]+gain[j]*diffuse[j]).astype("f").tolist()
    return int(np.count_nonzero(gain))


def build(payload):
    name, args, manifest = payload
    start = time.perf_counter()
    src = args.source
    dest = args.output/name
    folder = args.output/"maps"/name/"lighting"
    folder.parent.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src/name, dest)
    shutil.copytree(src/"maps"/name/"lighting", folder)
    scene_path = name+".lightscene.json"
    shutil.copyfile(src/"maps"/scene_path, args.output/"maps"/scene_path)
    record = json.loads((dest/"full.json").read_bytes())
    path = folder/"grid.sh1"
    probes = np.load(dest/"probes.npz")
    dense = np.load(args.dense/(name+".npz"))
    previous, _, before = observations(args.sp, "old", name, probes, dense)
    error, blocks, after = observations(args.sp, "new", name, probes, dense)
    cpu.require(before == record["previous"] and after == record["layer"] == digest(path))
    if not (abs(error) > abs(previous)+1e-6).any():
        return name, "clean"
    scene = ag.Scene(name, args.root, args.output/"maps", bg.bsp.archive_view(), None, manifest)
    data = json.loads(path.read_bytes())
    data.pop("sha256")
    p, base, truth = [probes[k] for k in ("p", "base", "truth")]
    reader, candidate, records = sample(scene, data, path, p, base, weights=True)
    limit = abs(base[:, 0]-truth[:, 0])
    count = fit(data, error, previous, blocks, candidate[:, 0]-truth[:, 0], limit, records, reader.sun)
    if not count:
        return name, "no extra support"
    data["settings"]["motion"]["sp"] = dict(source=after, version=1)
    del reader, records
    verify_pass(scene, data, path, dest, probes, args, record, candidate, start, gains=count)
    return name, record["motion"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "source", "output", "dense", "sp", "fixture", "original_grid"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--maps", nargs="+", required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    args.output = args.output.resolve()
    if (Path("build").resolve() not in args.output.parents or len(set(args.maps)) != len(args.maps)
            or any((args.output/name).exists() for name in args.maps)
            or any(args.output.is_relative_to(v.resolve()) for v in
                   (args.source, args.root, args.sp, args.dense, args.original_grid))):
        parser.error("use a new output in build and unique maps")
    full_grid.cp.dispatch(build, args)
