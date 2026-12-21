"""Surface crossings, missing support and collision-only route selection."""
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import numpy as np

from projects.relighting.detail_grid import coverage, interiors
from .coverage_routes import choose, candidates
from .occlusion_campaign import points


class CoverageTest(unittest.TestCase):
    @patch("projects.relighting.detail_grid.bake_vertices")
    def test_whole_blocks(self,bake):
        class Reader:
            nodes = {}
            def sample(self,p,log):
                if p[0]>24:
                    return None  # style rejection before reaching this tier
                log.append((4,))
                return 1 if p[0]>16 else None

        scene = SimpleNamespace(reader=lambda layer:Reader(),valid=lambda p:p[0]>=8)
        data = dict(settings=dict(memory=64<<20),nodes=[],
                    levels=[[8,[[i,0,0] for i in range(0,32,8)]]])
        coverage(scene,data,90000,None)
        self.assertEqual([len(c) for h,c in data["levels"]],[4,8,64,512])
        self.assertEqual([v.args[3] for v in bake.call_args_list],[4,2,1])
        for h,cells in data["levels"][1:]:
            self.assertEqual(cells,sorted(set(cells)))
            self.assertTrue(all(8<=x<16 and 0<=y<8 and 0<=z<8 for x,y,z in cells))

    @patch("projects.relighting.detail_grid.bake_vertices")
    def test_center_visibility(self,bake):
        from itertools import product
        # Four corners across a partition, others shifted to the visible side.
        nodes = {q: (np.array(q)+1,) for q in product((0,8),repeat=3)}
        scene = SimpleNamespace(reader=lambda layer:SimpleNamespace(nodes=nodes),
                                valid=lambda p:p[0]<16,visible=lambda p,q:q[0]==1)
        for minimum,count in ((2,8),(5,16)):
            data = dict(settings=dict(memory=64<<20),nodes=[],
                        levels=[[64,[]],[32,[]],[16,[]],[8,[[0,0,0],[8,0,0],[16,0,0]]]])
            # Only the shared face and no other nodes exist in the second cell.
            interiors(scene,data,90000,None,minimum)
            self.assertEqual(len(data["levels"][4][1]),count)
            self.assertEqual(data["settings"]["depth"],5)

    def test_order(self):
        layer = {"levels":[[1,[[x,0,0] for x in range(96)]]]}
        original = points(layer)
        a,b,c = np.split(candidates(layer,original),3)
        for expected,block in zip(np.split(original,3),(a,b,c)):
            np.testing.assert_array_equal(expected,block[:24])
        self.assertEqual(len(a),len(set(map(tuple,a))))
        np.testing.assert_array_equal(a,c)

    def test_collision_only(self):
        blocked = "GridRay 0 1 2 3 .5 0 1 0 1022 0\n"
        unsupported = "GridRay 0 1 2 3 .5 0 0 0 1022 0\nGridSum 0 0\n"
        lit = "GridRay 0 1 2 3 .5 1 0 0 1023 1\nGridSH 0 1 1 1\n"
        rows = [lit,unsupported,blocked,lit,unsupported,lit]*3
        rows[6] = blocked
        p = np.tile(np.array([[i,0,0] for i in (0,1,2,5,3,8)]),(3,1))
        # Keep an unsupported non-solid original, even pick an unsupported
        # spare if closest. Never pick on DC or widen the visible side.
        self.assertEqual(choose(p,rows,3),[4,1,3])
        with self.assertRaises(ValueError):
            choose(p,[blocked]*18,3)
