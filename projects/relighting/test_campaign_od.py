"""Campaign-specific calibration and direct split invariants."""
import unittest

import numpy as np

from .grid_calibration import solve
from .object_campaign import candidates
from .test_object_direct import scene
from tools.rend2.campaign_profile_report import times


class Campaign(unittest.TestCase):
    def test_conflicting_shared_corner(self):
        rows = [({0:.5,1:.5},.003,.0001), ({0:.5,2:.5},0.,.00001)]
        gain = solve(rows,np.array([.02,.02,.02]),True)
        for w, error, bound in rows:
            self.assertLessEqual(abs(error+sum(gain.get(i,0)*.02*a for i,a in w.items())),bound+1e-8)

    def test_zero_energy_and_empty_stencil(self):
        self.assertEqual(solve([],np.ones(3)),{})
        self.assertEqual(solve([({1:1.},.01,0.)],np.zeros(3))[1],0.)

    def test_directional_priority(self):
        s = scene()
        for kind in ("sun","moon"):
            s["environment"]["directional"]["kind"] = kind
            index,key,direct = next(candidates("test",s))
            self.assertEqual((index,key),(-1,kind))
            self.assertEqual(direct["sources"],[])
            self.assertIsNone(direct["environment"]["dome"])

    def test_rect_and_disabled_channels(self):
        s = scene()
        s["environment"]["directional"] = None
        s["sources"][0]["emitter"] = dict(kind="rect",size=[4,5],luminanceNits=10)
        s["sources"][0]["channels"] = dict(s["sources"][0]["channels"],shadows=False)
        self.assertEqual(next(candidates("test",s))[1],"other")
        s["sources"][1]["channels"] = dict(s["sources"][1]["channels"],objects=False)
        self.assertEqual(next(candidates("test",s))[1],"key")
        s["sources"][0]["channels"]["direct"] = False
        self.assertFalse(list(candidates("test",s)))

    def test_profile_aggregation(self):
        log = "GridStart PERF_BEGIN GridCpu 1 1.00 0 GridCpu 1 5.25 1 Main View 1: 3.1ms PERF_END"
        self.assertEqual(times(log),([6.25],[3.1],2,1))
        with self.assertRaises(ValueError):
            times(log.replace("GridCpu","GridStart"))
