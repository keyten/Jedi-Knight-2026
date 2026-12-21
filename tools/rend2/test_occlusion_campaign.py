import unittest
from unittest.mock import patch

import numpy as np

from . import occlusion_campaign as campaign
from .occlusion_report import check


class CampaignTest(unittest.TestCase):
    def test_replay_fractional(self):
        layer = {"levels":[[2,[[0,0,0]]],[.25,[[1,2,3],[4,5,6]]],[.125,[]]]}
        a,b,c = np.split(campaign.points(layer),3)
        np.testing.assert_array_equal(a,c)
        np.testing.assert_allclose(b-a,[[.0075,0,0]]*2,atol=1e-6)
        self.assertTrue(((a>layer["levels"][1][1]) & (a<np.array(layer["levels"][1][1])+.25)).all())

    def test_partial_support(self):
        blocked = "GridRay 0 1 2 3 .5 0 1 0 1022 0\nGridSum 0 0\n"
        lit = "GridSum 1 1\nGridSH 0 1 2 3\nGridResidualSH 0 1 2 3\n"
        self.assertEqual(check([blocked,lit,blocked]),(2,2))
        self.assertEqual(check([lit,blocked,lit]),(1,1))
        with self.assertRaises(ValueError):
            check([lit,blocked,lit.replace("0 1 2 3","0 1 2 4")])

    def test_missing_load(self):
        with self.assertRaises(ValueError):
            campaign.summarize("GridOcclusion fallback: missing","map",[],dict(triangles=1))

    @patch.object(campaign,"extract")
    def test_replay_consistency(self,extract):
        text = "GridOcclusion ready triangles=3 boxes=1\nObjectDirect split loaded\nBEGIN_test\n"
        def summary(dc,levels):
            extract.return_value = np.array(dc),np.array(levels)
            return campaign.summarize(text,"test",np.zeros((3,3)),dict(triangles=3))
        self.assertEqual(summary([1,2,1],[1,1,1])["refined"],3)
        with self.assertRaises(AssertionError):
            summary([1,2,3],[1,1,1])
        with self.assertRaises(AssertionError):
            summary([1,2,1],[1,1,2])
        with self.assertRaises(ValueError):
            summary([1,2,1],[1,0,1])
