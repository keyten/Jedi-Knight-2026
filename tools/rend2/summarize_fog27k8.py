"""Extract 27K8 coverage and timing from hidden SP logs."""
import argparse
import csv
import json
from math import ceil
from pathlib import Path
import re
from statistics import median

from summarize_fog27t import summarize_timing

MARK = re.compile(r"(?:FOG27_SHOT (\w+) ([\w-]+)|27K8_PERF ([01]-\d+))")
GROUP = re.compile(r"Fog BSP shafts: group=(\S+) material=(\S+) hulls=(\d+) faces=(\d+) "
                   r"drawIdentities=(\d+) replace=(\d+) admitted=(\d+) visible=(\d+) "
                   r"vectors=(\d+) reason=(.*)")
COST = re.compile(r"Fog atmosphere cost: add=(\d+) grade=(\d+) zoneClusterRefs=(\d+) "
                  r"maskBytes=(\d+) localBuildMs=([\d.]+)")


def write_rows(path, columns, rows):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(columns.split())
        writer.writerows(rows)


def summarize(run):
    manifest = json.loads((run / "manifest.json").read_bytes())
    log = (run / "home/base/qconsole.log").read_text(errors="replace")
    level = next(iter(manifest["poses"]))
    coverage, costs = [], []
    label = None
    groups = vectors = 0
    for line in log.splitlines():
        marker = MARK.search(line)
        if marker:
            level = marker[1] or level
            label = marker[2] or marker[3]
            groups = vectors = 0
        if label is None:
            continue
        match = GROUP.search(line)
        if match:
            coverage.append((level, label, *match.groups()))
            if match[7] == "1":
                groups += 1
                vectors += int(match[9])
        cost = COST.search(line)
        if cost:
            costs.append((level, label, groups, vectors, *cost.groups()))
            label = None
    write_rows(run / "shaft-admission.csv",
               "map view group material hulls faces drawIdentities replace admitted visible vectors reason",
               coverage)
    write_rows(run / "shaft-cost.csv", "map view groups vectors add grade cellRefs maskBytes cpuMs", costs)
    if manifest["mode"] == "perf" and "FOG27_COMPLETE" in log:
        summarize_timing(run, run, manifest["poses"])
        cpu = []
        for enabled in ("0", "1"):
            times = sorted(float(row[-1]) for row in costs if row[1].startswith(enabled + "-"))
            if times:
                cpu.append((enabled, len(times), median(times), times[ceil(.95 * len(times)) - 1]))
        write_rows(run / "shaft-cpu-pooled.csv", "replace samples p50Ms p95Ms", cpu)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    for path in parser.parse_args().runs:
        summarize(path)


if __name__ == "__main__":
    main()
