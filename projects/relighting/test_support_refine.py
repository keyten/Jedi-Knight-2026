"""Regressions for support-only placement and stencil budgeting."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from . import support_refine as support


class SupportRefineTest(unittest.TestCase):
    def test_candidate_requires_support_failure_and_visible_weight(self):
        layout = (np.zeros(3, int), np.full(3, 128), np.full(3, 3))
        scene = SimpleNamespace(layout=layout, visible=lambda p, q: p[0] == 32)
        point = (32, 32, 32)
        nodes = {tuple(q): (q, None) for q in 64 * support.cpu.CORNERS}
        def sample(p, details):
            details["result"] = {32: "support", 33: "support", 34: "style", 35: "outside"}[p[0]]
        reader = SimpleNamespace(nodes=nodes, sample=sample)
        with patch.object(support.ag, "place", side_effect=lambda s, g, q:
                          (np.zeros(len(q), bool), np.zeros(len(q), np.dtype([("delta","f4",3)])))):
            scene.space = scene.g = None
            votes, classes = support.candidate_votes(
                scene, reader, np.array([point, [33,32,32], [34,32,32], [35,32,32]]), 64)
        self.assertEqual(votes, {(64, (0, 0, 0)): [(0, 1.0)]})
        self.assertEqual(dict(classes), {"support":2, "style":1, "outside":1})

    def test_budget_charges_guard_before_baking(self):
        scene = SimpleNamespace(layout=(np.zeros(3, int), np.full(3,128), np.full(3,3)))
        data = dict(settings={"memory":1<<20, "nodes":1000}, levels=[[h, []] for h in support.STEPS], nodes=[])
        votes = {(64, (64,64,64)): [(0,1.0)]}
        with patch.object(support, "bake_vertices") as bake:
            denied = support.add_support(scene,data,votes,{},2048,1000)
            bake.assert_not_called()
            accepted = support.add_support(scene,data,votes,{},65536,1000)
            bake.assert_called_once_with(scene,data,[(64,64,64)],64)
        self.assertFalse(denied["cores"])
        self.assertEqual(accepted["cores"], [[64,(64,64,64)]])
        self.assertEqual(accepted["charge"], 2048+1024*(64-8))


if __name__ == "__main__":
    unittest.main()
