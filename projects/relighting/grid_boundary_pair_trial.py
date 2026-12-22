"""Compare rooms17 hoth3 full SH, OD02 residual and OD03 shares against fresh traces."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import struct

import numpy as np

from . import grid_boundary_trial as trial, sh17
from .grid_boundary_bake import ag, lattice


def evaluate(stage, assets):
    name = "hoth3"
    maps = stage / "campaign" / name / "maps"
    folder = maps / name / "lighting"
    manifest = json.loads((stage / "input/manifest.json").read_bytes())
    receipt = json.loads((maps.parent / "receipt.json").read_bytes())
    for file, expected in receipt["files"].items():
        if ag.bg.sha((folder / file).read_bytes()) != expected:
            raise ValueError(file)
    with ExitStack() as stack:
        files = sh17.Resources(assets, stack)
        scene = ag.Scene(name, stage / "input", maps, files, None, manifest)
        layer = folder / "grid.sh1"
        meta = json.loads(layer.read_bytes())
        data = ag.cpu.load(layer, scene.identity, scene.layout, scene.coarse,
                           ag.cpu.sha(ag.cpu.encode(meta["settings"])))
        deps = [receipt["files"]["grid."+ext] for ext in ("json", "sh1", "oc1", "od2")]
        table = trial.lookup((folder / "grid.lb1").read_bytes(), deps)
        sample = trial.sampler(scene, scene.reader(data), table)
        path = np.array([(9619.25, -620.75, z) for z in np.arange(-160, -123.9, .5)])
        traced = scene.trace(path)[:, :27]
        baked = np.array([sample(p, True)[:27] for p in path])
        np.testing.assert_array_equal(baked, [sample(p, True)[:27] for p in path[::-1]][::-1])
        dc = ag.metrics(baked)[:, 0]
        truth = ag.metrics(traced)[:, 0]
        print("DC start truth/baked", truth[0], dc[0])
        print("DC absolute error median/max", np.percentile(abs(dc-truth), [50, 100]))
        print("DC seam/max step", dc[64]-dc[63], max(abs(np.diff(dc))))

        origin, dims = lattice(scene)
        nodes = list(table[1].values())
        coords = [np.unravel_index(int(n["index"]), tuple(dims[::-1]))[::-1] for n in nodes]
        points = np.array(coords) * 8 + origin
        full = np.array([n["full"] for n in nodes])
        residual = np.array([n["residual"] for n in nodes])
        pair = (folder / "grid.od3").read_bytes()
        spots = [struct.unpack_from("<i", pair, i)[0] for i in (204, 276)]
        split = struct.unpack_from("<i", (folder / "grid.od2").read_bytes(), 196)[0]
        for idx, key, transport in sh17.od.candidates(name, scene.scene):
            if idx not in (split, *spots):
                continue
            direct = ag.bg.illuminate(scene.g, transport, scene.cookies,
                                      np.vstack([points, path]))[:, :9].reshape(-1, 27)
            if idx == split:
                np.testing.assert_allclose(residual+direct[:len(nodes)], full, rtol=2e-5, atol=2e-5)
            if idx in spots:
                np.testing.assert_array_equal(direct, np.zeros_like(direct))
            print("source", idx, key, "peak direct SH", np.max(abs(direct)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("assets", type=Path)
    args = parser.parse_args()
    evaluate(args.stage, args.assets)
