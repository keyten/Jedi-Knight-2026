import unittest
from types import SimpleNamespace

import numpy as np

from .sun_report import crossing, dense_disk


class SunReportTests(unittest.TestCase):
    def test_player_only(self):
        log = """CROSS_BEGIN
GridStart 7 ABC 0 512 448 1816
RefineSelected 8
GridSum 0.8 0.012
GridStart 7 DEF 280 700 500 1816
RefineSelected -1
SceneMeter 7 81 0.004
CROSS_END"""
        np.testing.assert_allclose(crossing(log), [[7,512,448,1816,8,.012,.004]])
        with self.assertRaises(RuntimeError):
            crossing(log.replace("CROSS_END", "SceneMeter 8 81 0.004\nCROSS_END"))

    def test_disk_coverage(self):
        sun = dict(toEmitter=[0,0,1], diameterDegrees=.53)

        def trace(p, d):
            np.testing.assert_allclose(np.linalg.norm(d, axis=1), 1.)
            return (p[:,0] > 0).astype(int), None

        s = SimpleNamespace(scene=dict(environment=dict(directional=sun)),
                            g=SimpleNamespace(trace=trace, sky=np.array([False, True])))
        mask, weighted = dense_disk(s, np.array([[-1,0,0],[1,0,0]]))
        np.testing.assert_array_equal(mask, [0.,1.])
        self.assertEqual(weighted[0], 0.)
        self.assertTrue(1 < weighted[1] < 1.00002)


if __name__ == "__main__":
    unittest.main()
