import unittest

import numpy as np

from .grid_boundary_audit import outside, receiver_rows
from .grid_boundary_bake import CORNERS, RECORD, encode, indices, lattice
from .grid_boundary_trial import lookup, sampler


class Scene:
    layout = (np.array([0, 0, 128]), np.array([64, 64, 128]), np.array([2, 2, 2]))

    def visible(self, p, q):
        # Solid divider between a neighbouring lower floor and the test room.
        return p[2] >= 108 and q[2] >= 108 and not ((p[0] > 4) != (q[0] > 4))


class Reader:
    def sample(self, p):
        return np.full(27, 2.) if p[2] >= 128 else None


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.scene = Scene()
        _, dims = lattice(self.scene)
        cells = np.array([[0, 0, 6], [0, 0, 7]])
        keys = np.unique((cells[:, None] + CORNERS).reshape(-1, 3), axis=0)
        self.nodes = np.zeros(len(keys), RECORD)
        self.nodes["index"] = np.sort(indices(keys, dims))
        self.nodes["full"] = 1
        self.nodes["residual"] = .75
        self.cell_ids = indices(cells, dims-1)
        self.dependencies = ("0"*64, "1"*64, "2"*64, "3"*64)
        self.reader = Reader()

    def sampler(self):
        raw = encode(self.dependencies, self.cell_ids, self.nodes)
        return sampler(self.scene, self.reader, lookup(raw, self.dependencies))

    def test_bounds(self):
        meta = dict(origin=[0, 0, 128], step=[64, 64, 128], dimensions=[2, 2, 2])
        result = outside(np.array([[0, 0, 128], [64, 64, 256], [-1, 0, 127.5]]), meta)
        self.assertEqual(result.tolist(), [[False]*6, [False]*6, [True, False, True, False, False, False]])

    def test_seam_and_reverse(self):
        sample = self.sampler()
        path = [np.array([2., 2., z]) for z in np.arange(112, 132.01, .5)]
        forward = np.array([sample(p, True) for p in path])
        backwards = np.array([sample(p, True) for p in path[::-1]])
        np.testing.assert_array_equal(forward, backwards[::-1])
        self.assertLess(forward[32, 0] - forward[31, 0], .012)
        self.assertEqual(forward[0, 0], 1)
        self.assertEqual(forward[-1, 0], 2)

    def test_geometry_and_missing_cells(self):
        sample = self.sampler()
        for p in [(-.5, 0, 125), (0, -.5, 125), (64, 64, 127.5),
                  (2, 2, 107), (2, 2, 63.5), (12, 1, 121)]:
            self.assertIsNone(sample(np.asarray(p), True))
        self.assertIsNone(sampler(self.scene, self.reader, (set(), {}))(np.array([2, 2, 127.5]), True))

    def test_closed_support_threshold(self):
        raw = encode(self.dependencies, self.cell_ids, self.nodes)
        cells, nodes = lookup(raw, self.dependencies)
        _, dims = lattice(self.scene)
        key = indices(np.array([[0, 0, 6]]), dims)[0]
        sample = sampler(self.scene, self.reader, (cells, {key: nodes[key]}))
        self.assertIsNotNone(sample(np.array([4., 4., 112.]), True))
        self.assertIsNone(sample(np.array([4., 4., 112.5]), True))

    def test_digest_and_stride(self):
        raw = encode(self.dependencies, self.cell_ids, self.nodes)
        for broken in (raw[:-1], b"LB00" + raw[4:], raw[:4] + b"f"+raw[5:]):
            with self.assertRaises(ValueError):
                lookup(broken, self.dependencies)

    def test_console_probes_excluded(self):
        rows = list(receiver_rows(["MAP_t1_inter\n", "GridStart 12 00000000 0 1 2 3\n",
                                   "GridStart 12 00300400 0 1 2 3\n", "GridEnd 12 0 0 0 -1 -1 -1 0\n"]))
        self.assertEqual(rows, [("t1_inter", "intro", 12, "00300400", 0, 1., 2., 3., 0)])


if __name__ == "__main__":
    unittest.main()
