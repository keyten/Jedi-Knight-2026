"""Bake an LB01 lower-grid overlay from one coherent rooms8 release."""
import argparse
from itertools import product
import json
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np

from . import adaptive_grid as ag, object_campaign
from .grid_boundary_audit import receiver_rows


STEP, LAYERS = 8, 8
CORNERS = np.array(list(product((0, 1), repeat=3)))
RECORD = np.dtype([("index", "<u4"), ("full", "<f4", 27), ("residual", "<f4", 27)])
PILOTS = {
    "t1_inter": [(-192, -696, 120), (-64, -96, 120), (-164, -376, 108),
                 (-192, -696, 92.92), (108, -476, 88), (128, -444, 88),
                 (-408, -660, 104), (-64, -144, 88.125), (-64, -272, 88.125),
                 (-296, -392, 88.125), (-156, -400, 88)],
    "hoth3": [(9619.25, -620.75, -160)],
}


def encode(dependencies, cell_ids, nodes):
    payload = struct.pack("<II", len(cell_ids), len(nodes)) + cell_ids.tobytes() + nodes.tobytes()
    if len(payload) + 324 > 32 << 20:
        raise ValueError("LB01 exceeds renderer budget")
    return b"LB01" + "".join((*dependencies, ag.bg.sha(payload))).encode("ascii") + payload


def lattice(scene):
    origin, step, dims = scene.layout
    if (step % STEP).any():
        raise ValueError("stock spacing incompatible with LB01")
    dimensions = np.r_[(dims[:2] - 1) * step[:2] // STEP + 1, LAYERS + 1]
    return origin - [0, 0, STEP * LAYERS], dimensions


def indices(coords, dims):
    return np.ravel_multi_index(coords.T[::-1], tuple(dims[::-1])).astype("<u4")


def reachable_cells(scene, targets):
    origin, dims = lattice(scene)
    top = scene.layout[0][2]
    cells = set()
    for point in np.asarray(targets, float):
        x = (point - origin) / STEP
        if not ((x >= 0).all() and (x <= dims - 1).all() and point[2] < top):
            continue
        face = point.copy()
        face[2] = top
        if not scene.visible(point, face):
            continue
        i, j, k = np.minimum(x.astype(int), dims - 2)
        cells.update((i, j, h) for h in range(k, LAYERS))
    return np.array(sorted(cells), dtype=int).reshape(-1, 3)


def bake(scene, targets, split, dependencies):
    low, dims = lattice(scene)
    cells = reachable_cells(scene, targets)
    if not len(cells):
        raise ValueError("no reachable lower cells")
    keys = np.unique((cells[:, None] + CORNERS).reshape(-1, 3), axis=0)
    points = low + keys * STEP
    keep = [scene.valid(p) for p in points]
    keys, points = keys[keep], points[keep]
    if not len(points):
        raise ValueError("no lower probes in free space")
    cell_ids = np.sort(indices(cells, dims - 1))
    order = np.argsort(indices(keys, dims))
    points = points[order]
    nodes = np.empty(len(points), RECORD)
    nodes["index"] = indices(keys[order], dims)
    _, _, transport = next(
        item for item in object_campaign.candidates(scene.scene["map"], scene.scene)
        if item[:2] == (split["index"], split["key"])
    )
    for j in range(0, len(points), 2048):
        batch = slice(j, j + 2048)
        sample = points[batch]
        nodes["full"][batch] = scene.trace(sample)[:, :27]
        direct = ag.bg.illuminate(scene.g, transport, scene.cookies, sample)[:, :9]
        nodes["residual"][batch] = nodes["full"][batch] - direct.reshape(-1, 27)
    if not all(np.isfinite(nodes[k]).all() for k in ("full", "residual")):
        raise ValueError("nonfinite LB01 coefficients")
    return encode(dependencies, cell_ids, nodes), cells, dict(zip(map(tuple, points), nodes))


def layers(release, root, name, manifest, files, temporary):
    folder = f"maps/{name}/lighting"
    for member in (f"maps/{name}.lightscene.json",
                   *(f"{folder}/grid.{ext}" for ext in ("json", "bin", "rho", "pos", "sh1"))):
        release.extract(member, temporary)
    scene = ag.Scene(name, root / "input", temporary / "maps", files, None, manifest)
    split = json.loads(release.read(f"receipts/{name}/od.json"))
    layer = temporary / folder / "grid.sh1"
    metadata = json.loads(layer.read_bytes())
    data = ag.cpu.load(layer, scene.identity, scene.layout, scene.coarse, ag.cpu.sha(ag.cpu.encode(metadata["settings"])))
    dependencies = tuple(ag.bg.sha(release.read(f"{folder}/grid.{k}"))
                         for k in ("json", "sh1", "oc1", "od2"))
    if data is None or (split["layer"], split["sha256"]) != (dependencies[1], dependencies[3]):
        raise ValueError(f"{name}: incompatible SH1/OD02")
    return scene, data, split, dependencies


def field_targets(root, name, layer_hash):
    path = root / "field" / f"{name}.npz"
    receipt = json.loads(path.with_suffix(".json").read_bytes())
    with np.load(path) as samples, np.load(path.parent / "near" / path.name) as neighborhood:
        if (receipt["layer"] != layer_hash or receipt["data"] != str(neighborhood["data"])
                or receipt["data"] != ag.bg.sha(path.read_bytes())):
            raise ValueError(f"{name}: mismatched field receipts")
        return samples["p"][(samples["status"] == "outside") & neighborhood["near"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sh8", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--maps", nargs="+", choices=tuple(PILOTS), default=list(PILOTS))
    parser.add_argument("--field", action="store_true", help="include the near field as well as pilot routes")
    parser.add_argument("--receivers", type=Path, help="seed from Ghoul2 GridStart/GridEnd pairs in a replay log")
    args = parser.parse_args()
    captures = {name: set() for name in args.maps}
    if args.receivers:
        with args.receivers.open(encoding="utf8", errors="replace") as log:
            for row in receiver_rows(log):
                if row[0] in captures:
                    captures[row[0]].add(row[5:8])
    manifest = json.loads((args.sh8 / "input/manifest.json").read_bytes())
    files = ag.bg.bsp.archive_view()
    with TemporaryDirectory(dir=args.output.resolve().parent) as temp:
        staged = Path(temp) / "overlay.pk3"
        with ZipFile(args.sh8 / "rooms8-tube11-interiors.zip") as release, \
                ZipFile(staged, "x", ZIP_DEFLATED) as overlay:
            for name in args.maps:
                scene, _, split, deps = layers(release, args.sh8, name, manifest, files, Path(temp))
                points = np.asarray((*PILOTS[name], *sorted(captures[name])))
                if args.field:
                    points = np.vstack((points, field_targets(args.sh8, name, deps[1])))
                raw, cells, nodes = bake(scene, points, split, deps)
                overlay.writestr(f"maps/{name}/lighting/grid.lb1", raw)
                print(name, "cells", len(cells), "nodes", len(nodes), "bytes", len(raw), flush=True)
        os.link(staged, args.output)


if __name__ == "__main__":
    main()
