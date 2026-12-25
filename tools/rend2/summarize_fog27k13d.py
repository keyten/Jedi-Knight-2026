"""Summarize the alternating compact-bulb performance replay."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re
from statistics import median

from summarize_fog27a import percentile, read_log

REQUIRED_PASSES = ("Froxel fog inject", "Froxel fog integrate", "Froxel fog composite")
OTHER_PASSES = ("Froxel fog light lists", "Froxel fog media", "Froxel fog blocks")


def summarize(run):
    poses = json.loads((run / "manifest.json").read_bytes())["poses"]
    _, timings, *_ = read_log(run, poses)
    metrics = defaultdict(list)
    schedules = defaultdict(set)
    gpu = {}
    for row in timings:
        if not row["camera_ok"]:
            continue
        sample = row["sample"]
        if row["scope"] == "engine":
            metrics[sample, "engine frame"].append(row["total"])
            continue
        if "Forward+ cluster build" in row:
            gpu.clear()
        for key in REQUIRED_PASSES + OTHER_PASSES:
            if key in row:
                gpu[key] = row[key]
        if "Post processing" in row:
            if all(key in gpu for key in REQUIRED_PASSES):
                metrics[sample, "GPU inject"].append(gpu[REQUIRED_PASSES[0]])
                metrics[sample, "GPU fog total"].append(sum(gpu.values()))
                schedules[sample].add(tuple(key for key in REQUIRED_PASSES + OTHER_PASSES if key in gpu))
            gpu.clear()

    log = (run / "home/base/qconsole.log").read_text(errors="replace")
    if "FOG27_COMPLETE" not in log:
        raise ValueError(f"Incomplete replay: {run}")
    sample = None
    for line in log.splitlines():
        if match := re.search(r"K13D_PERF \w+ (\S+)", line):
            sample = match[1]
        if match := re.search(r"Fixture beams lighting/.+ loaded \((\d+) eligible\) format=2 bytes=\d+ loadMs=([0-9.]+)", line):
            metrics[f"{match[1]} records", "library load"].append(float(match[2]))
        if not sample:
            continue
        if match := re.search(r"Fixture beam mode=.*uploaded=(\d+).*selectionMs=([0-9.]+)", line):
            metrics[sample, "active shapes"].append(int(match[1]))
            metrics[sample, "CPU fixture selection and pack"].append(float(match[2]))
        if match := re.search(r"Fixture controls.*listMs=([0-9.]+)", line):
            metrics[sample, "CPU fog light list"].append(float(match[1]))
    if set(schedules) != {"bulbs0-0", "bulbs1-1", "bulbs1-2", "bulbs0-3"}:
        raise ValueError(f"Incomplete GPU timings: {run}")

    combined = defaultdict(list)
    for (sample, metric), values in metrics.items():
        combined[sample.split("-", 1)[0], metric].extend(values)
    for name, groups in (("timing-blocks.csv", metrics), ("timings.csv", combined)):
        with (run / name).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(("state", "metric", "samples", "p50", "p95"))
            for (sample, metric), values in sorted(groups.items()):
                writer.writerow((sample, metric, len(values), round(median(values), 6),
                                 round(percentile(sorted(values), .95), 6)))
    (run / "gpu-passes.json").write_text(json.dumps(
        {sample: sorted(passes) for sample, passes in schedules.items()}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    summarize(parser.parse_args().run)
