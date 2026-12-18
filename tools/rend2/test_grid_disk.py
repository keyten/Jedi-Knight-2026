import unittest

import numpy as np

from grid_disk import DISK, LOCAL, axes, dc, replace


class ComponentTests(unittest.TestCase):
    def test_split_same_step(self):
        values = np.arange(216., dtype=float).reshape(2, 108)
        np.testing.assert_array_equal(replace(values, values[:, :27], [DISK]), values)
        np.testing.assert_allclose(dc(values).sum(1), dc(replace(values, values, range(4))).sum(1))

    def test_disk_only(self):
        values = np.ones((2, 108))
        disk = np.zeros((2, 27))
        disk[1] = np.nan
        out = replace(values, disk, [DISK])
        np.testing.assert_array_equal(out[:, 27:], values[:, 27:])
        np.testing.assert_array_equal(out[1], values[1])
        np.testing.assert_array_equal(axes(out)[0, 2:], np.full(27, 3.))
        np.testing.assert_array_equal(values, np.ones_like(values))

    def test_local_keeps_coarse_refusal(self):
        values = np.ones((2, 108))
        values[1] = np.nan
        out = replace(values, np.zeros_like(values), [LOCAL])
        self.assertTrue(np.isnan(out[1]).all())
        np.testing.assert_array_equal(out[0].reshape(4, 27)[:, 0], [1., 1., 0., 1.])


if __name__ == "__main__":
    unittest.main()
