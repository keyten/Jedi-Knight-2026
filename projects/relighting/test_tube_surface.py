"""Synthetic receivers independent of campaign assets."""
import unittest
from types import SimpleNamespace

import numpy as np

from . import bake_grid as bg, tube_surface as ts
from .tube_reference import area


def prism(radius=1, center=0):
    a = np.arange(16)*np.pi/8
    bottom = np.column_stack((center+radius*np.cos(a), radius*np.sin(a), np.full(16, -5)))
    top = bottom+[0, 0, 10]
    return np.array([[bottom[i-1], bottom[i], top[i]] for i in range(16)] +
                    [[top[i], top[i-1], bottom[i-1]] for i in range(16)])


def screen(x, z=20):
    a, b, c, d = [[x, y, h] for y in (-20, 20) for h in (-20, z)]
    return np.array([[a, b, c], [b, d, c]])


def fixture(block=None, wall=None, tilt=0., translucent=False):
    c, s = np.cos(tilt), np.sin(tilt)
    rot = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    meshes = [prism() if wall is None else wall]
    if block is not None:
        meshes.append(block)
    world = SimpleNamespace(world_first=0, world_surface_count=len(meshes),
                            surfs=[dict(shader=i, type=2) for i in range(len(meshes))],
                            shader_names=["lamp", "shield"], shader_sflags=[0, 0],
                            shader_cflags=[0, bg.bsp.CONTENTS_TRANSLUCENT if translucent else 0],
                            surface_triangles=lambda i: None, patch_triangles=lambda i: meshes[i]@rot)
    g = bg.Geometry(world, np.full((32, 3), .25))
    source = dict(id="source", channels=dict(objects=True, direct=True, indirect=True),
                  rangeWorld=1e6, colorY1=[1, .5, .2], origin=dict(surface=0, shader="lamp"),
                  emitter=dict(kind="tube", start=-4*rot[2], end=4*rot[2], radius=.84, luminanceNits=1))
    return g, source, rot


class Tubes(unittest.TestCase):
    def test_bad_binding(self):
        for wall in [prism()[1:], prism()[:-2], np.vstack([prism(), screen(2)])]:
            g, s, _ = fixture(wall=wall)
            self.assertIsNone(ts.bind(g, s))
        g, s, _ = fixture()
        s["emitter"]["end"] = [1, 0, 4]
        self.assertIsNone(ts.bind(g, s))
        with self.assertRaises(ValueError):
            ts.configure(g, dict(sources=[s]), dict(ts.settings(["source"]), code="old"))

    def test_screens(self):
        for block in [screen(1.001), screen(4.999), prism(1.1), prism(1.2, 2.5),
                      screen(6)[:, :, [2, 1, 0]]]:
            g, s, _ = fixture(block)
            p = [[5, 0, 0]] if block[0, 0, 2] != 6 else [[1.01, 0, 8]]
            value = ts.integrate(g, ts.bind(g, s), s, np.array(p), None)
            self.assertFalse(value.any())

    def test_transmission(self):
        g, s, _ = fixture(screen(2), translucent=True)
        scene = dict(sources=[s], environment=dict(directional=None, dome=None))
        p = np.array([[5., 0, 0]])
        ts.configure(g, scene, ts.settings(["source"]))
        self.assertFalse(bg.illuminate(g, scene, {}, p).any())
        ts.configure(g, scene, ts.settings(["source"], dict(shader="shield", transmission=.8)))
        transmitted = bg.illuminate(g, scene, {}, p)
        g.filter = None
        np.testing.assert_allclose(transmitted, .8*bg.illuminate(g, scene, {}, p), atol=1e-15)
        self.assertGreater(transmitted[0, 0, 0], 0)

    def test_near_and_tilt(self):
        for angle in (0., .64):
            g, s, rot = fixture(tilt=angle)
            wall = ts.bind(g, s)
            p = np.array([[2, .3, 0], [4, 3, 6], [1.05, .04, 0], [0, 0, 8]])@rot
            result = ts.integrate(g, wall, s, p, None)
            reference = area(g, wall, s, p, None, nx=32, nz=128)
            np.testing.assert_allclose(result[:, 0], reference[:, 0], rtol=.012)
            self.assertFalse(result[-1].any())
            self.assertLess(abs(result-reference).max(), .04)
            n = np.tile(-rot[0], (len(p), 1))
            np.testing.assert_allclose(ts.integrate(g, wall, s, p, n),
                                       area(g, wall, s, p, n, nx=32, nz=128), atol=.01)

    def test_far_field(self):
        g, s, _ = fixture()
        a = np.arange(128)*np.pi/64
        p = np.column_stack((np.cos(a), np.sin(a), np.zeros_like(a)))*1000
        result = ts.integrate(g, ts.bind(g, s), s, p, None)
        expected = 2*.84*8/1e6*.2820947918
        self.assertAlmostEqual(result[:, 0, 0].mean()/expected, 1, delta=.005)

    def test_edge_and_range(self):
        g, s, _ = fixture(screen(2, 0))
        p = np.column_stack((np.full(201, 4), np.zeros(201), np.linspace(-10, 10, 201)))
        wall = ts.bind(g, s)
        v = ts.integrate(g, wall, s, p, None)[:, 0, 0]
        self.assertEqual(v[0], 0)
        self.assertGreater(v[-1], 0)
        self.assertLess(abs(np.diff(v)).max(), .08*v.max())
        s["rangeWorld"] = 4
        self.assertFalse(ts.integrate(g, wall, s, p, None).any())


if __name__ == "__main__":
    unittest.main()
