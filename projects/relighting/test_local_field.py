"""Regression tests for shared SH support and the full-map stress fixture."""
import unittest

import numpy as np

from .grid_calibration import solve
from .grid_field_report import paired
from tools.rend2.campaign_crowd import validate_receivers


class FieldTests(unittest.TestCase):
    def test_prefer_local_vertex_over_bright_shared_one(self):
        # Both vertices can correct the anchor. The bright one would also
        # perturb the second receiver, even though its tolerance permits it.
        rows = [({0: .5, 1: .5}, .002, 0.), ({0: 1.}, 0., .01)]
        gain = solve(rows, np.array([1., .02]), True)
        self.assertAlmostEqual(gain[0], 0.)
        self.assertAlmostEqual(gain[1], -.2)

    def test_cancel_at_neighbour_with_distinct_visible_corners(self):
        rows = [({0: .8}, .004, 0.), ({0: .6, 1: .4}, 0., 0.),
                ({1: .5, 2: .5}, 0., .02)]
        energy = np.array([.03, .03, .03])
        gain = solve(rows, energy, True)
        self.assertAlmostEqual(gain[0]*energy[0], -.005)
        self.assertAlmostEqual(gain[1]*energy[1], .0075)
        for w, err, bound in rows:
            self.assertLessEqual(abs(err+sum(a*gain.get(i,0)*energy[i] for i,a in w.items())), bound+1e-8)

    def test_local_quadrature_penalizes_harmful_spill(self):
        # A smaller gain at the first vertex satisfies the anchor more
        # cheaply. It would worsen the shadow side of the discontinuity.
        rows = [({0:.75, 1:.25}, .003, 0.)]
        energy = np.array([.05, .05])
        guards = [({0:1.}, -.003, .003)]
        plain = solve(rows, energy, True)
        local = solve(rows, energy, True, guards)
        self.assertLess(plain[0], 0.)
        self.assertAlmostEqual(local[0], 0.)
        self.assertAlmostEqual(local[1], -.24)

    def test_missing_pairs_cannot_hide_a_regression(self):
        with self.assertRaises(ValueError):
            paired(np.zeros((2, 10)), np.full((2, 10),np.nan))

    def test_direct_receiver_must_match_frame_and_source(self):
        log = ("TRACE_BEGIN GridStart 8 npc 0 -688 2832 1560.12\nSunArea 0.203\n"
               "ObjectDirect receiver 8 source -1 slot -1 sun 1 0 0\nTRACE_END")
        validate_receivers(log, True)
        with self.assertRaises(ValueError):
            validate_receivers(log, False)
        for change in ("9 source -1", "8 source 1"):
            with self.assertRaises(ValueError):
                validate_receivers(log.replace("8 source -1", change), True)
