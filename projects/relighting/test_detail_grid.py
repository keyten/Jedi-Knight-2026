"""Geometry and hierarchy regressions without any campaign positions."""
from pathlib import Path
import tempfile
import unittest

import numpy as np

from . import adaptive_reader as cpu
from .detail_grid import children, energy, extend
from unittest.mock import patch
from .test_adaptive import fixture, pack


class DetailTests(unittest.TestCase):
    def test_one_sided(self):
        layout = np.zeros(3,int),np.full(3,64),np.full(3,2)
        coarse = {tuple(p):(p,np.ones(27)) for p in cpu.CORNERS*64}
        # A bright face at x=8. Occlusion hides the opposite face.
        nodes = {tuple(p):(p,np.full(31,4.)) for p in 8+cpu.CORNERS*8}
        levels = [(h,{}) for h in (64,32,16)]+[(8,{(8,8,8):[np.full(3,8)]})]
        def sample(x,detail=True,base=True,blocked=True):
            reader = cpu.Reader(layout,coarse,np.full(8,int(base)),lambda p:True,
                                lambda p,q:not blocked or q[0]!=16,
                                (levels+([(4,{})] if detail else []),nodes,[0]*8))
            return reader.sample([x,12,12])[0]
        self.assertAlmostEqual(sample(12,False),4.)
        self.assertAlmostEqual(sample(12),1.)
        self.assertAlmostEqual(sample(11),2.5)
        self.assertAlmostEqual(sample(10),4.)
        self.assertAlmostEqual(sample(12,base=False),4.)
        self.assertAlmostEqual(sample(12,blocked=False),4.)
        # Parent and child each have half of their normal support.
        small = np.zeros(3,int),np.full(3,24),np.full(3,2)
        parent = {tuple(p):(p,np.ones(27)) for p in cpu.CORNERS*24}
        reader = cpu.Reader(small,parent,np.ones(8),lambda p:True,lambda p,q:q[0] not in (24,16),
                            (levels+[(4,{})],nodes,[0]*8))
        self.assertAlmostEqual(reader.sample([12,12,12])[0],4.)

    @patch("projects.relighting.detail_grid.bake_vertices")
    def test_extend_preserves_octets(self, bake):
        data = dict(settings=dict(detailCells=[8,8,8],memory=64<<20,detailThreshold=.025),
                    levels=[[h,[]] for h in (64,32,16,8,4,2,1)],nodes=[[4,0,0]+[0]*3+[40000]*3+[0]*28])
        data["levels"][4][1] = [[0,0,0],[4,0,0]]
        data["levels"][5][1] = (cpu.CORNERS*2).tolist()
        extend(None,data,90000)
        self.assertEqual(len(data["levels"][5][1]),16)
        self.assertEqual(bake.call_args_list[0].args[2],sorted(map(tuple,cpu.CORNERS*2+[4,0,0])))

    def test_hierarchy(self):
        with tempfile.TemporaryDirectory(dir="build") as tmp:
            path,identity,layout,coarse,data = fixture(Path(tmp))
            cfg = data["settings"] = dict(data["settings"],detail=1,depth=7)
            data["levels"].extend([h,[[64]*3]] for h in (32,16,8,4,2,1))
            data["nodes"].append([65]*3+[0]*34)
            def read():
                path.write_bytes(pack(data))
                return cpu.load(path,identity,layout,coarse,cpu.sha(cpu.encode(cfg)))
            self.assertIsNotNone(read())
            del cfg["detail"]
            self.assertIsNone(read())
            cfg["detail"] = 1
            data["levels"][3][1].clear()
            self.assertIsNone(read())

    def test_octets(self):
        cells = [(8,0,0),(0,0,0)]
        field = {p:1. for p in cells}
        self.assertEqual(children(cells,8,field,7,.025),[])
        self.assertEqual(children(cells,8,field,8,.025),sorted(map(tuple,cpu.CORNERS*4)))
        self.assertEqual(len(children(cells,2,{},16,-1)),16)

    def test_disk_removed(self):
        v = np.zeros((2,37))
        v[1,6:9] = 10000
        v[1,33] = 1
        np.testing.assert_allclose(energy(v,np.array([.2820947918,0,0,0])),0.,atol=1e-7)
