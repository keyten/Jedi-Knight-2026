import unittest

import numpy as np

from projects.relighting.adaptive_sun import candidates, cone, rays
from .sun_area_report import fractions


class TestSunArea(unittest.TestCase):
    def test_full_cone_candidates(self):
        # This sliver is at the disk rim, beyond the four quadrature rays.
        centers = np.array([[0., 0., 0.], [0., 0., 980.]])
        tri = np.array([[[99.,0.,1000.],[99.,1.,1000.],[100.,1.,1000.]],
                        [[0.,0.,-10.],[1.,0.,-10.],[0.,1.,-10.]]])
        axis = np.array([0.,0.,1.])
        self.assertEqual(list(candidates(tri, centers, axis, .10)), [(0,0)])
        self.assertFalse(list(candidates(tri, centers, axis)))

    def test_disk_frame(self):
        for axis in ([1,0,0], [0,1,0], [0,0,1], [.3,-.55,.76]):
            sun = dict(toEmitter=axis, diameterDegrees=.53)
            frame = cone(sun)
            r = np.tan(np.radians(.53/2))
            np.testing.assert_allclose(frame@frame.T, np.diag([1., r*r, r*r]), atol=1e-12)
            np.testing.assert_allclose(rays(sun)@frame[0], 1/np.sqrt(1+r*r/2))

    def test_no_silent_fallback(self):
        log = "CROSS_BEGIN\nGridStart 2 ABC 0 512 447 1816\nSunArea 0.55\nCROSS_END"
        self.assertEqual(fractions(log).tolist(), [.55])
        with self.assertRaises(RuntimeError):
            fractions(log.replace("0.55", "-1"))


if __name__ == "__main__":
    unittest.main()
