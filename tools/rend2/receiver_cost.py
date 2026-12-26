"""Audit receiver timings and exact lighting parity across matched SP campaigns."""
import argparse
import csv
import gzip
import re
from pathlib import Path

import numpy as np


def traces(folder):
    result = {}
    for path in folder.glob("*.log.gz"):
        with gzip.open(path, "rt", encoding="utf8") as stream:
            for name, body in re.findall(r"BEGIN_(\w+)\n(.*?)PERF_END", stream.read(), re.S):
                probes, motion = body.split("STOP_PROBES", 1)
                bands = re.findall(r"Grid(?:Residual)?SH \d+ .*", probes)
                views = re.findall(r"maps/\w+.bsp \((.*?)\) : (.*)", motion)
                if name in result or not bands or len(views) != 16:
                    raise ValueError(f"Incomplete or duplicate recording for {name} in {folder}")
                result[name] = (bands, views)
    return result


def audit(original, transport, control, optimized):
    folders = (original, transport, control, optimized)
    left, right = traces(control), traces(optimized)
    if left.keys() != right.keys() or not left:
        raise ValueError("Mismatched map lists")
    runs = ("original", "transport", "control", "optimized")
    samples = {key: [] for key in runs}
    rows = []
    for name in sorted(left):
        row = dict(map=name)
        for key, folder in zip(runs, folders):
            with np.load(folder / (name + ".sp.npz")) as data:
                # GridCpu logs microseconds with three decimal places. Avoid
                # moving ties across the old median when summing per actor.
                t = np.round(data["receiverUs"], 3)
                samples[key].append(t)
                row[key + "Frames"] = len(t)
                row[key + "Us50"], row[key + "Us95"] = np.percentile(t, [50, 95])
                row[key + "LampPairs"] = data["active"].sum()
                if key == "control":
                    reference = {k: data[k] for k in ("level", "active", "before", "after")}
                if key == "optimized":
                    for k, v in reference.items():
                        np.testing.assert_array_equal(data[k], v, err_msg=f"{name} {k}")
        if left[name][0] != right[name][0]:
            raise ValueError("SH mismatch on " + name)
        if row["controlFrames"] != row["optimizedFrames"]:
            raise ValueError("Frame count mismatch on " + name)
        row["shRows"] = len(left[name][0])
        row["matchedViews"] = sum(a == b for a, b in zip(left[name][1], right[name][1]))
        row["matchedJpeg"] = sum((control / f).read_bytes() == (optimized / f).read_bytes()
                                 for f in (f"{name}_{i:02}.jpg" for i in range(16)))
        rows.append(row)
    threshold = np.median(np.concatenate(samples["original"]))
    for i, row in enumerate(rows):
        row["lostBelowOldMedian"] = (np.count_nonzero(samples["original"][i] <= threshold)
                                     - np.count_nonzero(samples["transport"][i] <= threshold))
    for key, series in samples.items():
        t = np.concatenate(series)
        print(key, len(t), "p50/p95 us", np.percentile(t, [50, 95]))
    for key in ("shRows", "matchedViews", "matchedJpeg", "lostBelowOldMedian"):
        print(key, sum(row[key] for row in rows))
    with (optimized / "cost.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("original", "transport", "control", "optimized"):
        parser.add_argument(arg, type=Path)
    audit(**vars(parser.parse_args()))
