import unittest

import numpy as np

from grid_halo import CASES, TARGETS, bounds, guard, merge, weight


class HaloTests(unittest.TestCase):
    def test_both_targets(self):
        step = np.full(3, 256.)
        for p in TARGETS:
            for key in ("core", "below", "ring64", "ring128", "ring256", "step128"):
                h, extension, width = CASES[key]
                lo, hi = bounds(np.floor(p/step)*step, step, extension)
                self.assertTrue(np.all((hi-lo) % h == 0))
                self.assertAlmostEqual(weight(p, lo, hi, width),
                                       .06561279296875 if key == "core" else 1.)

    def test_six_faces(self):
        for direction in np.vstack((np.eye(3), -np.eye(3))):
            for offset, expected in ((-1, 0), (0, 0), (32, .5), (64, 1)):
                self.assertEqual(weight(direction*(256-offset), -256, 256, 64), expected)

    def test_refusals(self):
        coarse = np.array([[np.nan], [1.], [1.], [1.]])
        fine = np.array([[2.], [np.nan], [2.], [2.]])
        result = merge(coarse, fine, np.array([1., 1., 0., .5]))
        np.testing.assert_allclose(result[:, 0], [np.nan, 1., 1., 1.5])

    def test_guard_history(self):
        np.testing.assert_array_equal(
            guard([1., 1., 1., 1., 1., .0009], [2**1.5, 1., 2**1.5, 4., 2**1.5, .0009]),
            [False, True, True, False, False, False])


if __name__ == "__main__":
    unittest.main()
