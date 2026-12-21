"""Validate the two crowd traces and summarize measured frames without trace overhead."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

import numpy as np

from .sun_crowd import POINTS


def check_trace(text, area, step=8):
    expected = {(x, y, z + .12) for x, y, z in POINTS}
    frames = defaultdict(dict)
    coverage = []
    for item in text.split("GridStart ")[1:]:
        head, body = item.split("\n", 1)
        frame, entity, model, *coords = head.split()
        position = tuple(map(float, coords))
        if position not in expected:
            continue
        if (model != "0" or entity in frames[frame] or f"RefineSelected {step}\n" not in body
                or not re.search(rf"RefineStep {step} support=\S+ mix=1 used", body)
                or f"GridEnd {frame} 0 0 0 -1 -1 -1 1" not in body):
            raise ValueError("missing or rejected NPC lighting")
        hits = re.findall(r"SunArea (\S+)", body)
        if len(hits) != int(area) or (area and not 0 < float(hits[0]) < 1):
            raise ValueError("unexpected disk coverage")
        coverage.extend(map(float, hits))
        frames[frame][entity] = position
    if len(frames) != 3 or any(set(row.values()) != expected or len(row) != len(expected)
                               for row in frames.values()):
        raise ValueError("incomplete crowd")
    return coverage


def samples(text, case, step=8):
    if "SH_DONE" not in text or "GridRefine ready" not in text:
        raise ValueError("incomplete SP run")
    before, rest = text.split("PERF_BEGIN")
    perf, after = rest.split("PERF_END")
    coverage = []
    for section in (before, after):
        trace = section.split("TRACE_BEGIN")[1].split("TRACE_END")[0]
        coverage += check_trace(trace, case == "area", step)
    cpu = re.findall(r"GridCpu (\d+) ([\d.]+) (\d+)", perf)
    gpu = [float(v) for v in re.findall(r"Main View \d+: ([\d.]+)ms", perf)]
    frames = defaultdict(list)
    for frame, us, active in cpu:
        frames[int(frame)].append((float(us), int(active)))
    if not 100 <= len(frames) == len(gpu) or len(cpu) >= 8192 or "GridStart" in perf:
        raise ValueError("truncated or contaminated profile")
    totals = []
    full = []
    queries = []
    for row in frames.values():
        totals.append(sum(us for us, _ in row))
        active = [us for us, refined in row if refined]
        if len(active) == len(POINTS):
            full.append(sum(active))
            queries.extend(active)
    if len(full) < len(frames) * .9:
        raise ValueError("too few complete frames")
    return dict(allGridUs=totals, crowdUs=full, npcUs=queries, mainMs=gpu, coverage=coverage)


def summary(data):
    return {k: [len(v), *np.percentile(v, [50, 95, 99, 100]).round(5).tolist()]
            for k, v in data.items() if v}


def report(roots):
    results = {}
    for case in ("fine", "edge", "area"):
        runs = []
        for root in roots:
            folder = root / case / "home/base"
            log = (folder / "qconsole.log").read_text(errors="replace")
            size = 430236 if case == "fine" else 460023
            if f"GridRefine ready nodes=2667 bytes={size} area={int(case == 'area')}" not in log:
                raise ValueError("unexpected fixture or mode")
            runs.append(samples(log, case))
        combined = {key: [v for r in runs for v in r[key]] for key in runs[0]}
        results[case] = dict(total=summary(combined), runs=list(map(summary, runs)))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", type=Path, nargs="+")
    print(json.dumps(report(parser.parse_args().roots), indent=2))
