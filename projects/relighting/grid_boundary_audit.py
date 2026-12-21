"""Audit closed grid bounds against the SH8 field and captured SP receivers."""
import argparse
import csv
import hashlib
import json
from functools import lru_cache
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import numpy as np


FACES = ("xmin", "ymin", "zmin", "xmax", "ymax", "zmax")
START = re.compile(r"\bGridStart (\d+) ([0-9a-fA-F]+) (\d+) ([^ ]+) ([^ ]+) ([^ ]+)$")
END = re.compile(r"\bGridEnd (\d+) .* ([01])$")


def bounds(grid):
    lower = np.asarray(grid["origin"])
    upper = lower + np.asarray(grid["step"]) * (np.asarray(grid["dimensions"]) - 1)
    return lower, upper


def outside(points, grid):
    lower, upper = bounds(grid)
    return np.column_stack((points < lower, points > upper))


def field_rows(root, release):
    field = root / "field"
    for member in sorted(release.namelist()):
        match = re.fullmatch(r"maps/([^/]+)/lighting/grid.json", member)
        if not match:
            continue
        name = match[1]
        source = field / (name + ".npz")
        with np.load(source) as samples, np.load(field / "near" / source.name) as neighborhood:
            receipt = json.loads(source.with_suffix(".json").read_bytes())
            if str(neighborhood["data"]) != receipt["data"] or (
                hashlib.sha256(source.read_bytes()).hexdigest() != receipt["data"]
            ):
                raise ValueError(f"{name}: field digest mismatch")
            layer = f"maps/{name}/lighting/grid.sh1"
            if hashlib.sha256(release.read(layer)).hexdigest() != receipt["layer"]:
                raise ValueError(f"{name}: field was sampled against another SH1")
            points, near = samples["p"], neighborhood["near"]
            faces = outside(points, json.loads(release.read(member)))
            rejected = samples["status"] == "outside"
            if not np.array_equal(faces.any(axis=1), rejected):
                raise ValueError(f"{name}: field status disagrees with closed bounds")
            mask = faces[near]
            yield [name, len(points), int(rejected.sum()), int(near.sum()),
                   int(mask.any(axis=1).sum()), *map(int, mask.sum(axis=0)),
                   int((mask.sum(axis=1) > 1).sum())]


def receiver_rows(log):
    """Associate each real GridStart with its result, excluding console probes."""
    name = phase = None
    receiver = None
    for raw in log:
        line = raw.rstrip()
        if found := re.search(r"\bMAP_(t1_inter|hoth3)$", line):
            name, phase = found[1], "intro"
        elif line.endswith("CUT_END"):
            phase = "walk"
        elif line.endswith("HOTH_PLACEMENT"):
            phase = "placement"
        elif line.endswith("WALK_END"):
            phase = "probes"
        elif found := re.search(r"\b(ACTORS|PROBES)_([01])$", line):
            phase = found[1].lower() + "_" + found[2]
        elif found := START.search(line):
            frame, address, model = found.groups()[:3]
            receiver = (name, phase, int(frame), address, int(model),
                        *map(float, found.groups()[3:])) if int(address, 16) else None
        elif receiver and (found := END.search(line)):
            if int(found[1]) != receiver[2]:
                raise ValueError("GridStart and GridEnd frame mismatch")
            yield (*receiver, int(found[2]))
            receiver = None


def solid_test(base, name, grid):
    from tools.rend2.relight_probe import bspdata
    from .grid_positions import Space

    bspdata.BASE = base
    raw = bspdata.read_member(bspdata.archive_view(), f"maps/{name}.bsp")
    if hashlib.sha256(raw).hexdigest() != grid["bspSha256"]:
        raise ValueError(f"{name}: stock BSP hash mismatch")
    lumps = bspdata.bsp_lumps(raw)
    flags = np.frombuffer(lumps[1], dtype="<i4").reshape(-1, 18)[:, -1]
    space = Space(lumps, flags)

    @lru_cache(maxsize=4096)
    def classify(xyz):
        p = np.asarray(xyz)
        if any(dist.max() <= 0 for _, dist in space.nearby(p, 1)):
            return "solid"
        return "open" if min(space.leaf(p)[:2]) >= 0 else "void"

    return classify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sh8", type=Path)
    parser.add_argument("--receivers", type=Path)
    parser.add_argument("--stock-base", type=Path, help="classify receiver starts against stock BSP brushes")
    args = parser.parse_args()
    output = csv.writer(sys.stdout, lineterminator="\n")
    with ZipFile(args.sh8 / "rooms8-tube11-interiors.zip") as release:
        if args.receivers:
            @lru_cache()
            def layout(name):
                grid = json.loads(release.read(f"maps/{name}/lighting/grid.json"))
                classify = solid_test(args.stock_base, name, grid) if args.stock_base else None
                return grid, classify

            output.writerow(("map", "phase", "frame", "handle", "model", "x", "y", "z", "accepted", "faces", "bsp_start"))
            with args.receivers.open(encoding="utf8", errors="replace") as log:
                for row in receiver_rows(log):
                    grid, classify = layout(row[0])
                    xyz = row[5:8]
                    mask = outside(np.asarray([xyz]), grid)[0]
                    output.writerow((*row, " ".join(face for face, hit in zip(FACES, mask) if hit),
                                     classify(xyz) if classify else ""))
        else:
            output.writerow(("map", "field", "outside", "near", "near_outside", *FACES, "corners"))
            output.writerows(field_rows(args.sh8, release))


if __name__ == "__main__":
    main()
