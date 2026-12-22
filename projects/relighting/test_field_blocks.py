"""Checks for the connected core search and its independent replay."""
import unittest

import numpy as np

from .field_blocks import Block, GRID, proposals, choose, rectangles
from .field_blocks_cache import MOVES
from .field_blocks_routes import routes
from .field_blocks_report import compare
from .field_motion import halo


class ConnectedTest(unittest.TestCase):
    def test_envelope(self):
        boxes = list(rectangles())
        self.assertEqual(len(boxes),80)
        # Compare the rectangular shortcut against the native union of
        # individual smoothed Chebyshev margins, including corners and Z.
        points = np.random.default_rng(234).uniform(-55,55,(500,3))
        for lo,hi in boxes:
            inside = GRID[((GRID>=lo)&(GRID<=hi)).all(1)]
            self.assertGreaterEqual(len(inside),2)
            self.assertIn((0,0,0),set(map(tuple,inside)))
            d = np.maximum(16*lo-points,points-16*hi).max(1)
            nearest = abs(points[:,None]-16*inside).max(2).min(1)
            np.testing.assert_allclose(halo(d),halo(nearest))

    def test_edge_shift(self):
        points = GRID[:,None]*16+[8,8,8.875]+MOVES
        b = np.full((49,4,2),.05)
        b[np.max(abs(GRID),axis=1)<=1] = .5
        v = b.reshape(-1,2)
        d = dict(b=v,t=np.zeros_like(v),f=np.zeros_like(v),p=points.reshape(-1,3),
                 ids=[0],cells=np.zeros((1,3),int),keys=GRID*16,r=np.ones(len(v)))
        blocks = list(proposals(d))
        selected = max(blocks,key=lambda item:item.merit("bridge"))
        self.assertLess(selected.edge,selected.center)
        self.assertTrue(all(q in selected.cells for q in ((16,0,0),(-16,0,0),(0,16,0),(0,-16,0))))
        d["keys"] = np.array([q for q in GRID*16 if tuple(q)!=(16,0,0)])
        self.assertTrue(all((16,0,0) not in a.cells for a in proposals(d)))
        d["b"][96:100] = np.nan
        self.assertEqual(list(proposals(d)),[])

    def test_overlap_and_caps(self):
        def pair(x):
            return Block(x,((x,0,0),(x+16,0,0)),1.,.01,.05,-.01,-.01,6,False)
        blocks = [pair(x) for x in (0,32,128,256)]
        cap = dict(cells=5,bytes={"all":1024})
        selected = choose(blocks,"bridge",cap,{})
        self.assertEqual([b.seed for b in selected],[0,128])
        self.assertEqual(choose(blocks,"bridge",cap,{(x,0,0):1024 for x in (0,32,128,256)}),[])
        cap["cells"] = 1
        self.assertEqual(choose(blocks,"bridge",cap,{}),[])

    def test_crossings(self):
        cells = np.arange(144)[:,None]*np.array([64,0,0])
        p,ids = routes(cells,np.arange(40))
        self.assertEqual(len(set(ids)),48)
        np.testing.assert_allclose(np.linalg.norm(np.diff(p,axis=1),axis=-1),.5)
        self.assertGreater(abs(p[:,[0,-1]]-cells[ids,None]-8).max(2).min(),23.99)
        self.assertFalse(np.isin(p[:,:,2]%16,[8.875]).any())

    def test_invalid_breaks(self):
        a = np.array([[1.,1.,np.nan,3.,4.]])
        m = compare(a,a,np.zeros_like(a),np.zeros_like(a))
        self.assertEqual(m["stepN"],2)
        self.assertEqual(m["stepMAE"],.5)
        self.assertEqual(m["touched"],0)


if __name__=="__main__":
    unittest.main()
