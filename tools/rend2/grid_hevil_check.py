"""07C regression using archived SP rays and a fresh rooms4 reference. No game launch."""
import argparse
import json
from pathlib import Path
import re

import numpy as np

from projects.relighting import adaptive_grid as ag, campaign_bake as cb
from projects.relighting.adaptive_audit import disk64
from .grid_runtime_check import check, read, traced_sample


NAME = "t3_hevil"
TARGETS = [[512, -704, -758], [512, 448, 1802]]


def controls(replay):
    oracle = json.loads((replay/"oracle.json").read_bytes())[NAME]
    text = read(replay, "routes").split("BEGIN_"+NAME)[1].split("END_"+NAME)[0]
    blocks = text.split("GridStart ")[1:]
    check(len(blocks) == 2*len(oracle), "incomplete SP replay")
    for i, (kind, xyz, _) in enumerate(oracle):
        if kind == "control":
            yield xyz, (blocks[i], blocks[-1-i])


def engine(reader, xyz, pair):
    values = []
    for block in pair:
        logged = np.array(block.splitlines()[0].split()[-3:], float)
        np.testing.assert_allclose(logged, xyz, atol=.006, rtol=0)
        rows = re.findall(r"GridSH \d (.*)", block)
        check(len(rows) == 9 and "status=accepted" in block, "missing SH")
        actual = np.fromstring(" ".join(rows), sep=" ")
        traced = traced_sample(reader, block, xyz)
        np.testing.assert_allclose(actual*1e-4, traced*1e-4, atol=1e-5, rtol=0)
        if xyz in TARGETS:
            check("RefineSelected 8" in block, "lost finest level")
            base = reader.sample(xyz, 0)
            np.testing.assert_allclose(ag.metrics(base)[0], [.72116551, .41728][TARGETS.index(xyz)],
                                       atol=1e-5, rtol=0)
        values.append(actual)
    np.testing.assert_array_equal(*values)
    return ag.metrics(values[0])


def run(root, pilot, replay, campaign):
    files = ag.bg.bsp.archive_view()
    manifest = ag.verify(root, files)
    cases = list(controls(replay))
    points = np.array([p for p, _ in cases])
    centers = np.array([next(i for i, (p, _) in enumerate(cases) if p == t) for t in TARGETS])
    zones = np.linalg.norm(points[:, None]-TARGETS, axis=2).argmin(axis=1)
    np.testing.assert_array_equal(np.bincount(zones), [56, 56])
    report = {}
    for tag, folder in (("08A", pilot), ("08C", campaign/"maps")):
        lighting = folder/NAME/"lighting"
        if tag == "08A":
            meta = json.loads((lighting/"build.json").read_bytes())
            check(ag.bg.sha((lighting/"grid.sh1").read_bytes()) == meta["sidecar"], "pilot SHA")
        else:
            meta = cb.checked(campaign/NAME, manifest)
        scene = ag.Scene(NAME, root, folder, files, None, manifest)
        layer = ag.cpu.load(lighting/"grid.sh1", scene.identity, scene.layout, scene.coarse, meta["settings"])
        check(layer is not None, "invalid SH1")
        reader = scene.reader(layer)
        truth = ag.metrics(scene.trace(points))
        base, fine = [ag.metrics(np.stack([reader.sample(p, d) for p in points])) for d in (0, 4)]
        if tag == "08A":
            sp = np.stack([engine(reader, p, pair) for p, pair in cases])
            np.testing.assert_allclose(sp, fine[:, :10], atol=1e-5, rtol=0)
            report["08B_DC"] = sp[centers, 0].tolist()
        np.testing.assert_allclose(base[centers, 0], [.72116551, .41728], atol=1e-5, rtol=0)
        np.testing.assert_allclose(truth[centers, 0], [.19273, .08664], atol=1e-5, rtol=0)
        np.testing.assert_allclose(fine[centers, 0], truth[centers, 0], atol=.002, rtol=0)
        np.testing.assert_array_equal(truth[centers[1], 10:], 0)
        np.testing.assert_array_equal(fine[centers[1], 10:], 0)
        visibility = disk64(scene, points[centers])
        np.testing.assert_array_equal(visibility[1], 0)
        report[tag] = []
        for j, i in enumerate(centers):
            mask = zones == j
            errors = abs(fine[mask]-truth[mask])
            dc95 = np.percentile(errors[:, 0], 95)
            check(dc95 < np.percentile(abs(base[mask, 0]-truth[mask, 0]), 95), "DC regression")
            report[tag].append(dict(xyz=TARGETS[j], base=base[i, 0], fine=fine[i, 0], ref=truth[i, 0],
                                    disk64=visibility[j],
                                    dc95=dc95,
                                    axis95=np.percentile(errors[:, 4:10].max(1), 95),
                                    disk95=np.percentile(errors[:, 10:].mean(1), 95)))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "pilot", "replay", "campaign"):
        parser.add_argument(key, type=Path)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2))
