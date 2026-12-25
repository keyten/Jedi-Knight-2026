"""Summarize matching-camera 27K13 CPU/GPU timing windows and active fixture IDs."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re
from statistics import median

from summarize_fog27a import percentile, read_log


PASSES = ("Froxel fog inject", "Froxel fog integrate", "Froxel fog composite")
OPTIONAL = ("Froxel fog light lists", "Froxel fog media", "Froxel fog blocks")


def summarize(run, block=None):
    poses = json.loads((run / "manifest.json").read_bytes())["poses"]
    _, timings, *_ = read_log(run, poses)
    metrics = defaultdict(list)
    gpu = {}
    schedules = set()
    for row in timings:
        if not row["camera_ok"] or (block and row["sample"] != block):
            continue
        if row["scope"] == "engine":
            metrics["engine frame"].append(row["total"])
            continue
        if "Forward+ cluster build" in row:
            gpu.clear()
        for key in PASSES + OPTIONAL:
            if key in row:
                gpu[key] = row[key]
        if "Post processing" in row:
            if all(key in gpu for key in PASSES):
                schedules.add(tuple(key for key in PASSES + OPTIONAL if key in gpu))
                metrics["GPU inject"].append(gpu[PASSES[0]])
                metrics["GPU fog total"].append(sum(gpu.values()))
            gpu.clear()

    groups = {}
    active = None
    load = None
    for line in (run / "home/base/qconsole.log").read_text(errors="replace").splitlines():
        if match := re.search(r"loaded \((\d+) eligible\) format=2 bytes=(\d+) loadMs=([0-9.]+)", line):
            load = dict(records=int(match[1]), bytes=int(match[2]), milliseconds=float(match[3]))
        if "K13_TURN" in line or "K13_OFF" in line:
            active = None
        if match := re.search(r"K13_STATUS \w+ (perf-\d+)", line):
            active = groups.setdefault(match[1], set()) if not block or match[1] == block else None
        if active is None:
            continue
        if match := re.search(r"Fixture beam mode=.*uploaded=(\d+).*selectionMs=([0-9.]+)", line):
            metrics["active shapes"].append(int(match[1]))
            metrics["CPU fixture selection and pack"].append(float(match[2]))
        if match := re.search(r"Fixture controls.*listMs=([0-9.]+)", line):
            metrics["CPU fog light list"].append(float(match[1]))
        if match := re.search(r"Fixture beam result (\S+) .*shape=fixture rank=(\d+)", line):
            active.add((int(match[2]), match[1]))
    if not load or not groups or not schedules:
        raise ValueError(f"Incomplete timing or library-load data: {run}")
    return metrics, dict(load=load, passes=sorted(schedules),
                         active={case: sorted(ids) for case, ids in groups.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument("--block", help="Keep one timing block, for example perf-1 after warm-up")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    metadata = {}
    with (args.output / "timings.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("run", "metric", "samples", "p50", "p95"))
        for run in args.runs:
            values, metadata[run.name] = summarize(run, args.block)
            for metric, samples in sorted(values.items()):
                writer.writerow((run.name, metric, len(samples), round(median(samples), 6),
                                 round(percentile(sorted(samples), .95), 6)))
    (args.output / "timing-fixtures.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
