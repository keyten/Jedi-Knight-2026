import unittest
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np

from projects.relighting.detail_grid import interiors,weak_children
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

    @patch("projects.relighting.detail_grid.bake_vertices")
    def test_child_support(self,bake):
        corners = [(x,y,z) for x in (0,4) for y in (0,4) for z in (0,4)]
        nodes = {q:(np.array(q)+.5,None) for q in corners}
        for count,cap,valid,expected in ((4,200,True,8),(5,200,True,0),
                                         (0,124,True,0),(0,200,False,0)):
            ends = [tuple(nodes[k][0]) for k in corners[:count]]
            scene = SimpleNamespace(reader=lambda layer:SimpleNamespace(nodes=nodes),
                                    valid=lambda p:valid,visible=lambda a,b:tuple(b) in ends)
            levels = [[h,[]] for h in (64,32,16,8,4)]
            levels[4][1] = [[0,0,0]]
            data = dict(settings=dict(memory=64<<20,interiors=2),nodes=[],levels=levels)
            weak_children(scene,data,cap,None)
            self.assertEqual(len(levels[5][1]),expected)
            self.assertEqual(data["settings"]["reserveParent"],1)
            self.assertEqual(data["settings"]["depth"],6)
        self.assertEqual(bake.call_count,1)

    @patch("projects.relighting.detail_grid.bake_vertices")
    def test_reclaim_unused_guard(self,bake):
        scene=SimpleNamespace(reader=lambda layer:SimpleNamespace(nodes={}),valid=lambda p:True)
        levels=[[h,[]] for h in (64,32,16,8,4)]
        levels[4][1]=[[4,0,0],[0,0,0]]
        data=dict(settings=dict(memory=64<<20,interiors=2),nodes=[],levels=levels)
        weak_children(scene,data,125,None)
        self.assertEqual(data["settings"]["childBlocks"],2)
        self.assertEqual(len(levels[5][1]),16)
        self.assertEqual(bake.call_count,2)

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
