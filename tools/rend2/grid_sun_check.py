"""Offline paired check of radius, shadow visibility and independent holdout points."""
import argparse
import json
from pathlib import Path

import numpy as np

from projects.relighting import adaptive_grid as ag, campaign_bake as cb


def compare(root, old, new):
    files = ag.bg.bsp.archive_view()
    manifest = ag.verify(root, files)
    name = "t3_hevil"
    readers = []
    for folder in (old, new):
        meta = cb.checked(folder/name, manifest)
        scene = ag.Scene(name, root, folder/"maps", files, None, manifest)
        path = folder/"maps"/name/"lighting/grid.sh1"
        layer = ag.cpu.load(path, scene.identity, scene.layout, scene.coarse, meta["settings"])
        if layer is None:
            raise ValueError("invalid SH1")
        readers.append(scene.reader(layer))
        if folder == new:
            if len(layer) != 4:
                raise ValueError("missing edge data")
            readers.insert(1, scene.reader(layer[:3]))
            print("edge references per cell", np.percentile([len(c) for c in layer[3].cells.values()],
                                                             [50, 95, 100]))
        else:
            original = scene.identity
            cfg = json.loads(path.read_bytes())["settings"]
    if original != scene.identity:
        raise ValueError("v2 changed")
    updated = json.loads(path.read_bytes())["settings"]
    for key in cfg:
        if updated[key] != cfg[key]:
            raise ValueError("changed control setting "+key)

    for zone, target in enumerate(ag.PILOTS[name]):
        for seed, count in ((807, 64), (27071, 1024)):
            offsets = np.random.default_rng(seed).uniform(-12, 12, (count, 3))
            p = np.vstack([target, target+offsets]).astype("f").astype(float)
            p = np.array([x for x in p if scene.valid(x)])
            truth = ag.metrics(scene.trace(p))
            print("zone", zone, "seed", seed, "n", len(p), "sky rays",
                  np.bincount(truth[:, 10:].sum(1).astype(int), minlength=5))
            summaries = []
            for label, reader in zip(("original", "radius", "edge"), readers):
                samples = ag.metrics(np.stack([reader.sample(x) for x in p]))
                e = abs(samples-truth)
                stats = np.stack([e[:, 0], e[:, 1:4].max(1), e[:, 4:10].max(1), e[:, 10:].mean(1)])
                summaries.append(np.percentile(stats, [50, 95, 100], axis=1).T)
                print(label, "center", round(samples[0, 0], 7), "DC RGB axis disk", summaries[-1].round(6))
                np.testing.assert_allclose(samples[0, 0], truth[0, 0], rtol=0, atol=.002)
            if zone == 1:
                if not (summaries[2][:, 1] < summaries[1][:, 1]).all():
                    raise ValueError("edge correction failed")
                if summaries[2][-1, 1] > .001:
                    raise ValueError("disk p95")


def native_cases(root, new, output):
    files = ag.bg.bsp.archive_view()
    manifest = ag.verify(root, files)
    name = "t3_hevil"
    cb.checked(new/name, manifest)
    scene = ag.Scene(name, root, new/"maps", files, None, manifest)
    layer = json.loads((new/"maps"/name/"lighting/grid.sh1").read_bytes())
    keys = np.repeat([row[:3] for row in layer["edge"]["cells"]], 16, axis=0)
    points = (keys+np.random.default_rng(708).uniform(.01, 7.99, keys.shape)).astype("f")
    masks = scene.disk(points.astype(float)) @ [1, 2, 4, 8]
    with output.open("x", encoding="ascii") as out:
        print(scene.identity["bsp"], scene.identity["scene"], len(scene.coarse), len(keys), file=out)
        for axis in zip(*scene.layout):
            print(*axis, file=out)
        for q, p, mask in zip(keys, points, masks):
            print(*q, *p.tolist(), mask, file=out)
    print("native ray cases", len(points), "lit rays", scene.disk(points.astype(float)).sum())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "old", "new"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--native", type=Path, help="write an independent disk replay for rend2_grid_fixture")
    args = parser.parse_args()
    if args.native:
        native_cases(args.root, args.new, args.native)
    else:
        compare(args.root, args.old, args.new)
