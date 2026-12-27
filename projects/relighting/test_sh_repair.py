import unittest

import numpy as np

from .sh_repair import DC, Y, complete, cover, interpolate


class TestDiffuseCompletion(unittest.TestCase):
    def test_only_missing_dc(self):
        full = np.ones((4, 27), dtype='<f4')
        full[:, :3] = np.array([0, .0001, .02, 10])[:, None]/DC
        old = full.copy()
        rgb = np.array([[0, 0, 0], [255, 20, 1], [255]*3, [0]*3])
        delta, stats = complete(full, rgb)
        self.assertEqual(stats['changed'], 2)
        self.assertEqual(stats['bright'], 1)
        self.assertTrue(np.array_equal(full[2:], old[2:]))
        self.assertTrue(np.array_equal(full[:, 3:], old[:, 3:]))
        self.assertAlmostEqual(float(full[0, :3] @ Y)*DC, .002)
        self.assertGreater(delta[1, 0], delta[1, 1])
        self.assertLessEqual(float(full[1, :3] @ Y)*DC, .016)
        again, _ = complete(full, rgb)
        np.testing.assert_allclose(again*DC, 0, atol=1e-8)

    def test_interpolation(self):
        rgb = np.arange(24).reshape(-1, 3)
        sampled = interpolate(rgb, np.array([2, 2, 2]), np.array(
            [[0, 0, -1], [1, 1, 1], [.5, .5, .5], [1, 0, 0]]))
        np.testing.assert_allclose(sampled, [rgb[0], rgb[7], rgb.mean(0), rgb[1]])

    def test_reject_corruption(self):
        for bad in [np.nan, np.inf, -100]:
            with self.assertRaises(ValueError):
                complete(np.full((1, 27), bad), np.ones((1, 3)))

    def test_sorted_remap(self):
        meta = dict(origin=[-4096, 0, 0], step=[128, 128, 384], dimensions=[40, 45, 9])
        old = [[-3040, 4000, 1200], [-1024, 4128, 1200]]
        layer = dict(nodes=list(old), levels=[[s, []] for s in [64, 32, 16, 8]],
                     settings=dict(nodes=50000))
        ids = cover('t3_rift', layer, meta)
        rows = sorted(layer['nodes'])
        self.assertGreater(len(rows), 2)
        self.assertEqual([rows[i] for i in ids], old)
        self.assertEqual(len(rows), len(set(tuple(r[:3]) for r in rows)))


if __name__ == '__main__':
    unittest.main()
