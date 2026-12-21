import unittest
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np

from projects.relighting.detail_grid import interiors
from .interior_profile import paired
from .interior_replay import query


class InteriorTests(unittest.TestCase):
    @patch("projects.relighting.detail_grid.bake_vertices")
    def test_quarter_parent_and_full_budget(self,bake):
        scene=SimpleNamespace(reader=lambda layer:SimpleNamespace(nodes={}),valid=lambda p:True)
        for cap,expected in ((1,1),(200,8)):
            levels=[[h,[]] for h in (64,32,16,8,4,2,1,.5,.25)]
            levels[3][1]=[(0,0,0)]
            levels[4][1]=[(0,0,0)]
            levels[-1][1]=[(.25,.25,.25)]
            data=dict(settings=dict(memory=64<<20),nodes=[],levels=levels)
            interiors(scene,data,cap,None,5)
            self.assertEqual(len(levels[4][1]),expected)
            self.assertEqual(levels[-1][1],[(.25,.25,.25)])
            self.assertEqual(data["settings"]["interiorCandidates"],1)
        self.assertEqual(bake.call_count,1)

    def test_no_holes(self):
        scene=SimpleNamespace(reader=lambda layer:SimpleNamespace(nodes={}),valid=lambda p:False)
        data=dict(settings=dict(memory=64<<20),nodes=[],levels=[[64,[]],[32,[]],[16,[]],[8,[(0,0,0)]]])
        interiors(scene,data,10,None,5)
        self.assertEqual(data["settings"]["interiorBlocks"],0)
        self.assertEqual(data["levels"][-1],[4,[]])

    def test_keep_controls(self):
        ref=dict(levels=[[64,[]],[32,[]],[16,[]],[8,[[i*8,0,0] for i in range(36)]]])
        new=dict(levels=ref["levels"]+[[4,[[0,0,0],[4,0,0]]]])
        a,b,c=np.split(query(new,ref,8),3)
        self.assertTrue(np.array_equal(a,c))
        np.testing.assert_array_equal(a[-2:],[[2,2,2],[6,2,2]])
        np.testing.assert_array_equal(b[-2:,0],[2.125,6.125])

    def test_interleaved_profile(self):
        group={str(i) for i in range(24)}
        rows=[]
        for frame in range(128):
            on=int(frame%4 in (1,2))
            for actor in group:
                rows.extend([f"GridSearch {frame} {actor} {on} {on} {on}",
                             f"GridActor {frame} {1+on} {on} {actor}"])
        a,b,d=paired("\n".join(rows),group,True)
        self.assertTrue(np.all(a==24) and np.all(b==48) and np.all(d==24))
        with self.assertRaises(ValueError):
            paired("\n".join(rows[:-2]),group,True)
        rows[48]=rows[48].replace(" 1 1 1"," 1 0 1")
        with self.assertRaises(ValueError):
            paired("\n".join(rows),group,True)
