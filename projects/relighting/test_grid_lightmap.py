import unittest
from types import SimpleNamespace

import numpy as np

from .grid_lightmap import bilinear, linear_page, transfer


class LightmapTests(unittest.TestCase):
    def test_filter(self):
        image = np.arange(12).reshape(2, 2, 3)
        uv = np.array([[.25, .25], [.5, .5], [1.25, .75]])
        result = bilinear(image, uv, True)
        np.testing.assert_allclose(result, [image[0, 0], image.mean((0, 1)), image[1, 0]])
        np.testing.assert_allclose(bilinear(image, uv, False)[2], image[1, 1])

    def test_decode(self):
        x = linear_page(np.array([[255, 128, 0], [1, 5, 0]]))
        self.assertAlmostEqual(x[0, 1], .21586, places=5)
        self.assertGreater(x[0, 2], 0)
        self.assertEqual(x[1, 0], x[1, 1])

    def test_energy_and_exclusions(self):
        # Synthetic constant radiance over the entire sphere.
        verts = np.zeros(3, dtype=[("xyz", "f", 3), ("st", "f", 2), ("lm", "f", (4, 2))])
        verts["xyz"] = np.eye(3)
        surf = np.zeros(1, dtype=[("shader", "i"), ("lmstyles", "B", 4), ("lmnum", "i", 4)])
        surf["lmstyles"] = [0, 255, 255, 255]
        world = SimpleNamespace(world_first=0, world_surface_count=1, surfs=surf,
                                shader_sflags=[0], shader_cflags=[0], shader_names=["test"],
                                shader_defs=[[]], _files={}, verts=verts,
                                surface_triangles=lambda i: np.array([[0, 1, 2]]),
                                pages=np.full((1, 2, 2, 3), 255))
        g = SimpleNamespace(tri=verts["xyz"][None], sky=np.array([False]),
                            trace=lambda p, d: (np.zeros(len(p), int), np.ones(len(p))))
        def sample():
            return transfer(world, g, np.zeros((1, 3)), 512)[0][0]
        self.assertAlmostEqual(sample()[0, 0]*.282094792, .25, places=6)
        g.sky[0] = True
        self.assertFalse(sample().any())
        g.sky[0] = False
        surf["lmstyles"][0, 1] = 1
        self.assertFalse(sample().any())
