"""Synthetic 08B fixture and acceptance tests. No game data needed."""
from pathlib import Path
import tempfile
import unittest

import numpy as np

from . import adaptive_reader as cpu
from .adaptive_grid import build, pack, select, Scene
from .grid_positions import open_segment

CFG = dict(depth=1, nodes=64, memory=65536, error=.025, disk=.25)
HASH = cpu.sha(cpu.encode(CFG))


def fixture(folder):
    values = np.zeros(8, [("id", "<u4"), ("sh", "<f4", 27)])
    values["id"] = np.arange(8)
    values["sh"][:, 0] = 1
    meta = dict(version=2, origin=[0]*3, step=[256]*3, dimensions=[2]*3,
                bspSha256=cpu.sha(b"bsp"), sceneSha256=cpu.sha(b"scene"))
    for ext, key, blob in (("bin", "array", values.tobytes()), ("pos", "placement", bytes(128)),
                           ("rho", "material", bytes(384))):
        (folder/("grid."+ext)).write_bytes(blob)
        meta[key+"Sha256"] = cpu.sha(blob)
    (folder/"grid.json").write_bytes(cpu.encode(meta))
    layout, coarse, identity = cpu.base(folder, meta["bspSha256"], meta["sceneSha256"])
    nodes = []
    for q in np.ndindex(4, 4, 4):
        if any(q):
            nodes.append([x*64 for x in q]+[.5, 0, 0, 3]+[0]*26+[1]*4)
    data = dict(version=1, settings=CFG, inputs=identity, disk=[0]*8,
                levels=[[64, [[64, 64, 64]]]], nodes=nodes)
    path = folder/"grid.sh1"
    path.write_bytes(pack(data))
    return path, identity, layout, coarse, data


class TestAdaptive(unittest.TestCase):
    def setUp(self):
        Path("build").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir="build")
        self.addCleanup(tmp.cleanup)
        self.path, self.identity, self.layout, self.coarse, self.data = fixture(Path(tmp.name))
        self.styles = np.ones(8)
        self.reader = cpu.Reader(self.layout, self.coarse, self.styles, lambda p: True,
                                 lambda p, q: True, self.load())

    def load(self):
        return cpu.load(self.path, self.identity, self.layout, self.coarse, HASH)

    def test_transition(self):
        for x, expected in [(0, 1), (32, 2), (64, 3), (128, 3), (160, 2), (192, 1)]:
            self.assertAlmostEqual(self.reader.sample([x, 96, 96])[0], expected)
        self.assertEqual(self.reader.sample([256]*3)[0], 1)
        self.assertIsNone(self.reader.sample([-1]*3))

    def test_reject(self):
        for key, value in (("version", 2), ("levels", [[64, [[1]*3]]]),
                           ("nodes", self.data["nodes"]*2), ("disk", [16]*8),
                           ("inputs", dict(self.identity, base="stale"))):
            self.path.write_bytes(pack(dict(self.data, **{key: value})))
            self.assertIsNone(self.load())
        self.path.write_bytes(b"{}")
        self.assertIsNone(self.load())
        self.path.unlink()
        self.assertIsNone(self.load())
        self.assertEqual(self.reader.sample([96]*3, 0)[0], 1)

    def test_wall(self):
        # 0.01-unit slab. Both endpoints are free, including moved fine nodes.
        def clear(p, q):
            return open_segment([(np.array([[1., 0, 0], [-1., 0, 0]]),
                                  np.array([p[0]-96.01, 96-p[0]]))], q-p)
        self.reader.visible = clear
        for q, (p, a) in self.reader.nodes.items():
            a[0] = 20 if p[0] > 96 else 2
        for x, expected in [(95., 2), (97., 20)]:
            self.assertAlmostEqual(self.reader.sample([x, 90, 90])[0], expected)
        self.reader.valid = lambda p: False
        self.assertIsNone(self.reader.sample([95, 90, 90]))

    def test_styles_and_support(self):
        self.styles[0] = -1
        self.assertIsNone(self.reader.sample([96]*3))
        self.styles[0] = 1
        self.reader.visible = lambda p, q: q[0] in (0, 256)
        self.assertEqual(self.reader.sample([96]*3)[0], 1)
        self.reader.visible = lambda p, q: q[0] == 64.5
        self.assertEqual(self.reader.sample([96]*3)[0], 3)
        self.assertIsNone(self.reader.sample([120, 96, 96]))

    def test_budget(self):
        scene = Scene.__new__(Scene)
        scene.identity, scene.layout, scene.coarse = self.identity, self.layout, self.coarse
        scene.masks, scene.styles = [0]*8, self.styles
        scene.valid, scene.visible = self.reader.valid, self.reader.visible
        scene.trace = lambda points: np.full((len(points), 31), 10000.)
        for budget in (dict(nodes=0), dict(memory=8192)):
            cfg = dict(CFG, targets=[[96]*3], radius=12, **budget)
            reader, stats = build(scene, self.path, cfg)
            self.assertEqual(stats[0]["selected"], 1)
            self.assertEqual(stats[0]["accepted"], 0)
            self.assertEqual(reader.sample([96]*3)[0], 1)

    def test_shared_face(self):
        self.data["levels"][0][1].append([128, 64, 64])
        self.path.write_bytes(pack(self.data))
        r = cpu.Reader(self.layout, self.coarse, self.styles, self.reader.valid,
                       self.reader.visible, self.load())
        self.assertAlmostEqual(r.sample([128-1e-6, 96, 96])[0], 3.)
        self.assertAlmostEqual(r.sample([128+1e-6, 96, 96])[0], 3.)

    def test_homogeneous(self):
        scene = Scene.__new__(Scene)
        scene.valid, scene.visible = self.reader.valid, self.reader.visible
        scene.trace = lambda points: np.tile(np.r_[1., np.zeros(30)], (len(points), 1))
        self.reader.levels = []
        selected, reasons = select(scene, self.reader, [(64, 64, 64)], 64, CFG)
        self.assertEqual(selected, [])
        self.assertFalse(any(reasons.values()))


if __name__ == "__main__":
    unittest.main()
