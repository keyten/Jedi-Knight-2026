import unittest

import numpy as np

from .pick import hits, ray


class PickTests(unittest.TestCase):
    def test_camera_axes(self):
        np.testing.assert_allclose(ray((3, 3), (1, 1), 90, 0, 80), [0, 1, 0], atol=1e-12)
        np.testing.assert_allclose(ray((3, 3), (1, 1), 0, 90, 80), [0, 0, -1], atol=1e-12)
        d = ray((4, 2), (3, 0), 0, 0, 90)
        np.testing.assert_allclose(d / d[0], [1, -.75, .25])

    def test_invalid_pixel(self):
        with self.assertRaises(ValueError):
            ray((640, 360), (640, 0), 0, 0, 80)

    def test_layers(self):
        tri = np.array([[0., -1, -1], [0, 1, -1], [0, 0, 1]])
        mesh = np.stack([tri + [x, 0, 0] for x in [5, 2, 2, -1]]), np.array([8, 4, 4, 3])
        origin = np.zeros(3)
        layers = list(hits(mesh, origin, np.array([1., 0, 0]), 3))
        self.assertEqual([h["surface"] for h in layers], [4, 8])
        self.assertEqual(layers[0]["normal_to_camera"], [-1, 0, 0])
        self.assertEqual(layers[1]["xyz"], [5, 0, 0])
        self.assertEqual(list(hits(mesh, origin, np.array([0., 1, 0]), 1)), [])
