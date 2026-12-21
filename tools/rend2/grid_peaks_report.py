"""Pair SP probes by map and original sample index, preserving route breaks."""
import argparse
import csv
import json
from pathlib import Path
import re

import numpy as np

from projects.relighting.motion_repair import peaks
from .grid_runtime_check import read


def extract(text, name, probes, ids):
    block = text.split("BEGIN_"+name+"\n", 1)[1].split("END_"+name+"\n", 1)[0]
    if ("GridRefine ready" not in block or "reason=experimental" not in block or
            "map="+name+" status=ready" not in block):
        raise ValueError("failed load "+name)
    body = block.split("START_PROBES", 1)[1].split("STOP_PROBES", 1)[0]
    rows = body.split("GridStart ")[1:]
    if len(rows) != len(ids):
        raise ValueError((name, len(rows), len(ids)))
    dc = np.full(len(ids), np.nan)
    levels = np.full(len(ids), -1.)
    expected = probes['p'][ids]
    for j, row in enumerate(rows):
        xyz = np.array(row.splitlines()[0].split()[-3:], float)
        # GridStart prints %g with six significant digits.
        np.testing.assert_allclose(xyz, expected[j], rtol=6e-6, atol=.0005)
        level = re.search(r"RefineSelected (-?\d+(?:\.\d+)?)", row)
        value = re.search(r"GridSum (\S+) (\S+)", row)
        if value and "GridSH 0 " in row:
            dc[j] = float(value[2])
            levels[j] = float(level[1]) if level else 0
    return dc, levels


def collect(root, prefix):
    blocks = {}
    for folder in sorted(root.glob(prefix+"*")):
        if not folder.is_dir():
            continue
        text = read(root, folder.name)
        for name in re.findall(r" BEGIN_(\w+)\n", text):
            if name in blocks:
                raise ValueError("duplicate "+name)
            blocks[name] = text
    return blocks


def compare(name, probes, dense, logs):
    ids, ref = dense["ids"], dense["dc"]
    labels = probes["labels"][ids]
    np.testing.assert_array_equal(ids, np.flatnonzero(probes["hit"] | (probes["labels"][:, 0] == 5)))
    result = dict(map=name, probes=len(ids), moving=int((labels[:, 0] == 5).sum()))
    errors = []
    for tag, log in logs.items():
        dc, steps = extract(log, name, probes, ids)
        e = dc-ref
        errors.append(e)
        result[tag+"Missing"] = int(np.isnan(dc).sum())
        result[tag+"Fine"] = int((steps == 8).sum())
        result[tag+"Spikes"] = int(peaks(labels, e).sum())
        result[tag+"At65"] = int((peaks(labels, e) & probes["peak"][ids]).sum())
        result[tag+"MAE"] = float(np.nanmean(abs(e)))
    if len(errors) == 2:
        a, b = errors
        paired = np.isfinite(a) & np.isfinite(b)
        delta = abs(b)-abs(a)
        result.update(paired=int(paired.sum()), lost=int((np.isfinite(a) & ~paired).sum()),
                      gained=int((np.isfinite(b) & ~paired).sum()),
                      better=int((delta < -1e-6).sum()), worse=int((delta > 1e-6).sum()),
                      worse025=int((delta > .025).sum()))
    return result, np.array(errors).T


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("probes", "dense", "sp", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--recheck", help="Prefix of newer SP rechecks for a subset of final layers")
    parser.add_argument("--cases", nargs="+", default=["old", "new"])
    args = parser.parse_args()
    logs = {tag: collect(args.sp, tag) for tag in args.cases}
    if "final" in logs:
        # Unchanged layers can reuse a previous run only with byte-identical data.
        changed = logs["final"]
        recheck = collect(args.sp, args.recheck) if args.recheck else {}
        prior = collect(args.sp, "new")
        from projects.relighting.campaign_points import digest
        for name in prior:
            case = "final" if name in changed else "new"
            if name in recheck:
                case = args.recheck
            paths = list(args.sp.glob(case+"*/home/base/maps/"+name+"/lighting/grid.sh1"))
            if len(paths) != 1 or digest(paths[0]) != digest(args.probes/"maps"/name/"lighting/grid.sh1"):
                raise ValueError("mismatched layer "+name)
        logs["final"] = {**prior, **changed, **recheck}
    results, samples = [], []
    for name in sorted(next(iter(logs.values()))):
        row, errors = compare(name, np.load(args.probes/name/"probes.npz"), np.load(args.dense/(name+".npz")),
                              {tag: blocks[name] for tag, blocks in logs.items()})
        results.append(row)
        samples.append(errors)
    if len(results) != 34:
        raise ValueError("incomplete campaign")
    with args.output.open("w", newline="") as f:
        writer = csv.DictWriter(f, results[0].keys())
        writer.writeheader()
        writer.writerows(results)
    print({k: sum(row[k] for row in results) for k in results[0] if k != "map" and not k.endswith("MAE")})
    e = np.vstack(samples)
    paired = abs(e[np.isfinite(e).all(axis=1)])
    print("paired mean", paired.mean(axis=0), "p50/95/max", np.percentile(paired, [50, 95, 100], axis=0))
