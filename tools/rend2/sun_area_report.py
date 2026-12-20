"""Paired 4-ray and continuous disk measurements on identical SP paths."""
import argparse
import json
from pathlib import Path
import re

import numpy as np

from projects.relighting.campaign_points import cpu, digest, write
from .grid_runtime_check import check, profile, read
from .sun_report import crossing, motion, quant


def fractions(text):
    blocks = text.split("CROSS_BEGIN")[1].split("CROSS_END")[0].split("GridStart ")[1:]
    result = []
    for block in blocks:
        frame, _, model, x, _, _ = block.splitlines()[0].split()
        if model == "0" and x == "512":
            match = re.search(r"SunArea (\S+)", block)
            check(match and 0 <= float(match[1]) <= 1, "missing disk area at frame "+frame)
            result.append(float(match[1]))
    return np.array(result)


def summarize(root, rooms, campaign):
    result = motion(root, rooms, campaign)
    log = read(root/"crossing", "cross-area")
    player = crossing(log)
    area = fractions(log)
    rows = np.genfromtxt(root/"motion.csv", delimiter=",", names=True)
    np.testing.assert_array_equal(player[:,:5], np.column_stack([rows[k] for k in rows.dtype.names[:5]]))
    ev = abs(np.diff(np.log2(player[:,6])))
    error = abs(player[:,5]-rows["dc256"])
    result["area"] = dict(jumpEV=quant(ev), jumpDC=quant(abs(np.diff(player[:,5]))),
                          maxFrame=int(player[ev.argmax()+1,0]), denseErrorDC=quant(error),
                          visibilityJump=quant(abs(np.diff(area))),
                          visibilityError=quant(abs(area-rows["disk256"])),
                          direction=[quant(v) for v in np.split(ev,[np.argmax(player[:,2])])])
    np.savetxt(root/"area.csv", np.column_stack([*[rows[k] for k in rows.dtype.names],
               player[:,5:], area]), delimiter=",", comments="", fmt="%.9g",
               header=",".join(rows.dtype.names)+",dcArea,hdrArea,visibility")
    print(json.dumps(result["area"], indent=2), flush=True)
    check(ev.max() < .1 and error.max() < .015, "motion regression")
    runs = []
    for i in range(1,4):
        group = {}
        folder = root/f"run{i}"
        for case in ("fine","edge","area"):
            record = profile(folder, case)
            text = read(folder, case)
            check(record["active"] and record["frames"] == 240, "incomplete measurement")
            status = re.search(r"GridRefine ready nodes=(\d+) bytes=(\d+) area=(\d)", text)
            check(status and int(status[3]) == int(case=="area"), "incorrect mode")
            record["bytes"] = int(status[2])
            record["log"] = digest(folder/case/"home/base/qconsole.log")
            group[case] = record
        runs.append(group)
    for k in ("frameUs","gpuMs","refinedUs"):
        values = np.array([[r[c][k] for c in ("fine","edge","area")] for r in runs])
        print(k, np.median(values,axis=0), "paired area-edge", np.median(values[:,2]-values[:,1], axis=0))
    write(root/"results.json",cpu.encode(dict(motion=result, runs=runs)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root","rooms","campaign"):
        parser.add_argument(key,type=Path)
    summarize(**vars(parser.parse_args()))
