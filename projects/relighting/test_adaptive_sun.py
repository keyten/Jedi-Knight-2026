"""Shared CPU and native fixture for a subcell shadow boundary."""
from pathlib import Path
import tempfile
import unittest

import numpy as np

from . import adaptive_reader as cpu
from .adaptive_grid import pack
from .test_adaptive import fixture


def shadow_fixture(folder):
    path, identity, layout, coarse, data = fixture(folder)
    data["settings"] = dict(data["settings"], depth=4)
    data["levels"] = [[64, []], [32, []], [16, []], [8, [[96]*3]]]
    data["nodes"] = []
    for i, j, k in np.ndindex(4, 4, 4):
        lit = int(i >= 2)
        data["nodes"].append([88+8*i, 88+8*j, 88+8*k, 0, 0, 0, 3+2*lit]+[0]*26+[lit]*4)
    # Sky behind blocker, with a third triangle behind the query origin.
    triangles = [[0, 0, 140, 400, 0, 140, 0, 400, 140, 1],
                 [100, 0, 125, 100, 400, 125, -300, 0, 125, 0],
                 [0, 0, 50, 400, 0, 50, 0, 400, 50, 0]]
    data["edge"] = dict(version=1, rays=[[0, 0, 1, .5]+[0]*26]*4, triangles=triangles,
                        cells=[(96+q*8).tolist()+[0, 1, 2] for q in cpu.RING])
    path.write_bytes(pack(data))
    return path, identity, layout, coarse, data


class TestSun(unittest.TestCase):
    def setUp(self):
        Path("build").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir="build")
        self.addCleanup(tmp.cleanup)
        self.path, self.identity, self.layout, self.coarse, self.data = shadow_fixture(Path(tmp.name))

    def load(self):
        return cpu.load(self.path, self.identity, self.layout, self.coarse,
                        cpu.sha(cpu.encode(self.data["settings"])))

    def test_edge_and_fade(self):
        layer = self.load()
        reader = cpu.Reader(self.layout, self.coarse, np.ones(8), lambda p: True,
                            lambda p, q: True, layer)
        for x, expected in [(88, 1), (92, 2), (99, 3), (101, 5), (108, 3), (112, 1)]:
            self.assertAlmostEqual(reader.sample([x, 96, 96])[0], expected)
        reader.visible = lambda p, q: False
        self.assertIsNone(reader.sample([99, 96, 96]))

    def test_corrupt(self):
        edge = self.data["edge"]
        for key, value in (("version", 2), ("cells", edge["cells"][:-1]), ("triangles", []),
                           ("rays", [[0]*30]*4)):
            self.path.write_bytes(pack(dict(self.data, edge=dict(edge, **{key:value}))))
            self.assertIsNone(self.load())


if __name__ == "__main__":
    folder = Path("build/sun-fixture")
    folder.mkdir(parents=True, exist_ok=True)
    shadow_fixture(folder)
