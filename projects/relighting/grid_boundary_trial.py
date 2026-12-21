"""Compare cached LB01 samples and nearest-face continuation with fresh SH traces."""
import argparse
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import ZipFile

import numpy as np

from .grid_boundary_bake import CORNERS, LAYERS, PILOTS, RECORD, STEP, ag, indices, lattice, layers


def lookup(raw, dependencies):
    header, payload = raw[:324], raw[324:]
    if header != b"LB01" + "".join((*dependencies, ag.bg.sha(payload))).encode("ascii"):
        raise ValueError("LB01 identity mismatch")
    nc, nn = struct.unpack_from("<II", payload)
    if len(payload) != 8 + 4*nc + RECORD.itemsize*nn:
        raise ValueError("LB01 size mismatch")
    cell_ids = set(np.frombuffer(payload, "<u4", nc, 8))
    nodes = np.frombuffer(payload, RECORD, nn, 8 + 4*nc)
    return cell_ids, dict(zip(nodes["index"], nodes))


def sampler(scene, reader, table):
    low, dims = lattice(scene)
    top = scene.layout[0][2]
    cells, nodes = table

    def sample(p, use_baked):
        if p[2] >= top:
            return reader.sample(p)
        face = np.array([*p[:2], top])
        if not scene.visible(p, face):
            return None
        if not use_baked:
            return reader.sample(face)
        unit = (p - low) / STEP
        if not ((unit >= 0).all() and (unit <= dims-1).all()):
            return None
        cell = np.minimum(unit.astype(int), dims-2)
        if indices(cell[None, :], dims-1)[0] not in cells:
            return None
        fraction = unit - cell
        weights = np.prod(np.where(CORNERS, fraction, 1-fraction), axis=1)
        end = low + (cell + CORNERS)*STEP
        keys = indices(cell + CORNERS, dims)
        support = 0.
        coeff = np.zeros(27)
        for key, q, weight in zip(keys, end, weights):
            if weight and key in nodes and scene.visible(p, q):
                coeff += weight*nodes[key]["full"]
                support += weight
        if support < .25:
            return None
        depth = (top - p[2]) / STEP
        if depth < 1:
            coarse = reader.sample(face)
            if coarse is None:
                return None
            alpha = depth*depth*(3-2*depth)
            # The reference reader returns normalized SH. The renderer also
            # blends both support values and traces its face stencil from p.
            return (1-alpha)*coarse[:27]+alpha*coeff/support
        return coeff/support

    return sample


def dc(v):
    return ag.metrics(v)[0] if v is not None else np.nan


def evaluate(name, scene, reader, table):
    origin = scene.layout[0]
    sample = sampler(scene, reader, table)
    top = origin[2]
    for x, y, z in PILOTS[name]:
        path = np.array([(x, y, h) for h in np.arange(np.floor(2*(z-1))/2, top+4.01, .5)])
        valid = np.array([scene.valid(p) for p in path])
        truth = np.full(len(path), np.nan)
        truth[valid] = ag.metrics(scene.trace(path[valid]))[:, 0]
        start = perf_counter()
        baked = np.array([dc(sample(p, True)) for p in path])
        usec = 1e6*(perf_counter()-start)/len(path)
        backward = np.array([dc(sample(p, True)) for p in path[::-1]])[::-1]
        face = np.array([dc(sample(p, False)) for p in path])
        np.testing.assert_array_equal(baked, backward)
        if np.any(np.isfinite(baked[~valid])):
            raise ValueError("accepted a solid receiver")
        seam = np.flatnonzero(path[:, 2] == top)
        def finite_stats(a):
            values = a[np.isfinite(a)]
            return [float(x) for x in np.percentile(values, [50, 95, 100])] if len(values) else []
        yield dict(x=x, y=y, z=z, accepted=int(np.isfinite(baked).sum()), free=int(valid.sum()),
                   old_face_abs=finite_stats(abs(face-truth)), baked_abs=finite_stats(abs(baked-truth)),
                   baked_step=finite_stats(abs(np.diff(baked))), truth_step=finite_stats(abs(np.diff(truth))),
                   seam_step=[float(s) if np.isfinite(s) else None for s in np.diff(baked)[seam-1]],
                   python_us=round(usec, 1))
    low, bounds = lattice(scene)
    corners = np.array([low, low-[.5, 0, 0], low-[0, 0, .5],
                        low+(bounds-[.5, 1, 1])*STEP-[0, 0, 1]])
    for p in corners:
        if sample(p, True) is not None:
            raise ValueError(f"unexpected corner support {p}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sh8", type=Path)
    parser.add_argument("overlay", type=Path)
    parser.add_argument("--field", action="store_true", help="also compare the previously traced near field")
    args = parser.parse_args()
    manifest = json.loads((args.sh8 / "input/manifest.json").read_bytes())
    files = ag.bg.bsp.archive_view()
    with ZipFile(args.sh8 / "rooms8-tube11-interiors.zip") as release, ZipFile(args.overlay) as patch, \
            TemporaryDirectory(dir=args.overlay.resolve().parent) as tmp:
        for name in PILOTS:
            scene, data, _, deps = layers(release, args.sh8, name, manifest, files, Path(tmp))
            raw = patch.read(f"maps/{name}/lighting/grid.lb1")
            table = lookup(raw, deps)
            reader = scene.reader(data)
            result = dict(map=name, bytes=len(raw), cells=len(table[0]), nodes=len(table[1]),
                          routes=list(evaluate(name, scene, reader, table)))
            if args.field:
                source = args.sh8 / "field" / f"{name}.npz"
                with np.load(source) as field, np.load(source.parent / "near" / source.name) as near:
                    mask = (field["status"] == "outside") & near["near"]
                    sample = sampler(scene, reader, table)
                    estimate = np.array([dc(sample(p, True)) for p in field["p"][mask]])
                    valid = np.isfinite(estimate)
                    error = abs(estimate[valid] - field["truth"][mask, 0][valid])
                    result["near"] = dict(total=len(estimate), accepted=int(valid.sum()),
                                          abs_p50_p95_max=np.percentile(error, [50, 95, 100]).tolist())
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
