"""Motion regression tests using synthetic support stencils."""
import unittest
from types import SimpleNamespace

import numpy as np

from .motion_constraints import constrain
from .motion_repair import peaks, project
from .adaptive_grid import metrics


class MotionRepair(unittest.TestCase):
    def test_mixed_visible_weights(self):
        from tools.rend2.grid_peaks_fit import weights
        record = """
RefineRay 64 1 0 0 0 0.125 blocked=0
RefineRay 64 -2 0 0 0 0.375 blocked=0
RefineStep 64 support=0.5 mix=1 used
RefineRay 8 1 0 0 0 0.25 blocked=0
RefineRay 8 2 0 0 0 0.5 blocked=1
RefineRay 8 3 0 0 0 0.25 blocked=0
RefineStep 8 support=0.5 mix=0.5 used
"""
        self.assertEqual(weights(record), {0: .375, 2: .25})

    def test_dc_gain_preserves_sun_and_fixed_nodes(self):
        from tools.rend2.grid_peaks_fit import fit
        row = [0.]*6+[1100.]*27+[1., 0., 0., 0.]
        data = {"nodes": [row]}
        sun = SimpleNamespace(sh=np.full((4, 27), 1000.))
        blocks = ["RefineRay 8 1 0 0 0 1 blocked=0\nRefineStep 8 support=1 mix=1 used"]
        n = fit(data, np.array([.01]), np.array([.001]), blocks, [], [], {}, sun)
        self.assertEqual(n, 1)
        np.testing.assert_allclose(row[6:33], [1070.]*27)
        self.assertEqual(row[33:], [1., 0., 0., 0.])

    def test_route_breaks_and_missing(self):
        labels = np.array([[5, 0, 0]]*3 + [[5, 0, 1]]*3 + [[3, 0, 2]]*3)
        a = np.array([0., .026, 0., .06, np.nan, .06, 0., 1., 0.])
        self.assertEqual(np.flatnonzero(peaks(labels, a)).tolist(), [1])
        a[1] = .025
        self.assertFalse(peaks(labels, a).any())

    def test_keep_solar_mask_out_of_fit(self):
        sun = SimpleNamespace(sh=np.ones((4, 27))*5.)
        value = np.zeros(31)
        truth = np.array([[5.]*27+[1., 0., 0., 0.]])
        data = {"nodes": [[0.]*37]}
        changed = project(data, SimpleNamespace(sun=sun), {0: (value, [((0, 0, 0), 1.)])}, truth, [True])
        self.assertEqual(changed, 0)
        self.assertFalse(any(data["nodes"][0]))

    def test_fixed_base_and_unseen_vertex(self):
        data = {"nodes": [[8, 0, 0]+[0.]*34]}
        value = np.zeros(31)
        seen = {0: (value, [((0, 0, 0), 1.)])}
        self.assertEqual(project(data, SimpleNamespace(sun=None), seen, np.ones((1, 31)), [True]), 0)

    def test_shared_corner_intervals(self):
        a = np.zeros(31)
        a[:3] = 1000
        data = {"nodes": [[0]*6+a.tolist()]}
        truth = np.stack([a.copy(), a.copy()])
        truth[0, :3] += 100.
        truth[1, :3] -= 100.
        base = metrics(truth)
        base[:, 0] += np.array([60., 140.])*.2820947918e-4
        records = {i: (a, [((0, 0, 0), 1.)]) for i in range(2)}
        constrain(data, SimpleNamespace(sun=None), records, truth, np.zeros((2, 3)), base)
        np.testing.assert_allclose(data["nodes"][0][6:9], [1040]*3, atol=.04)


if __name__ == "__main__":
    unittest.main()
