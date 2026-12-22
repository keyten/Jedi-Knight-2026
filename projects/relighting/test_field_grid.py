"""No external data required. Run with the relighting Python dependencies."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from . import field_grid as grid


class FieldTest(unittest.TestCase):
    def test_caps(self):
        payload = dict(nodes=[], levels=[[16, []]], settings=dict(memory=67108864, nodes=90_000))
        self.assertEqual(grid.budget(payload, 96, 100), 96)
        payload["settings"]["memory"] = 2*(64*160+2048)-1
        self.assertEqual(grid.budget(payload, 96, 100), 1)
        payload["settings"]["nodes"] = 63
        self.assertEqual(grid.budget(payload, 96, 100), 0)
        payload["settings"]["nodes"] = 90000
        self.assertEqual(grid.budget(payload, 96, 932068), 0)

    def test_sun_only(self):
        a = np.zeros((2,31))
        a[1,27:] = 1
        a[1,:27] = 4
        sun = SimpleNamespace(sh=np.ones((4,27)))
        self.assertTrue((grid.residual(a,sun)==0).all())
        self.assertGreater(grid.residual(a,None)[1,0],0)

    def test_flat_corners_and_rejections(self):
        floor = np.array([[16.,16.,0.], [80.,16.,0.], [160.,16.,0.], [240.,16.,0.]])
        class Reader:
            levels = [(16, {(16,16,32): [np.array([16,16,32])]})]
            sun = None
            nodes = {(0,0,0): (None,np.zeros(31))}

            def sample(self, p, details):
                if p[0] < 64:
                    raise AssertionError("revisited protected halo")
                if p[0] < 128:
                    details["result"] = "support"
                    return None
                details["levels"] = [dict(corners=[dict(state="visible",xyz=[0,0,0])]*8)]
                return np.zeros(31)
        def trace(points):
            self.assertEqual(len(points),2)
            v = np.zeros((len(points),31))
            v[:,0:3] = 10000
            return v
        scene = SimpleNamespace(layout=(np.zeros(3,int),np.full(3,64),np.full(3,6)),
                                g=None,space=None,trace=trace)
        with patch.object(grid.cp,"floors",return_value=(floor,{})), \
                patch.object(grid,"groups",return_value=np.full(4,"near")):
            cells, rows = grid.select(scene,Reader(),None,4)
        self.assertEqual(cells,[(160,16,32),(240,16,32)])
        self.assertTrue(all(r["span"]==0 and r["interior"]>.025 for r in rows))

    def test_halo_continuity(self):
        origin = np.zeros(3,int)
        step = np.full(3,64)
        dims = np.full(3,4)
        center = np.array([80,80,80])
        layer = [(64,{}),(32,{}),(16,{tuple(center+16*d):[center] for d in grid.cpu.RING})]
        nodes = {tuple(64*q):(64*q,np.zeros(31)) for q in np.indices((4,4,4)).reshape(3,-1).T}
        extra = {tuple(q):(q,np.ones(31)) for q in center+16*grid.ag.STENCIL if tuple(q) not in nodes}
        reader = grid.cpu.Reader((origin,step,dims),nodes,np.ones(64),lambda p:True,
                                 lambda p,q:True,(layer,extra,[0]*64))
        value = lambda x: reader.sample([x,88,88])[0]
        self.assertEqual(value(64),0)
        self.assertAlmostEqual(value(72),.5)
        self.assertAlmostEqual(value(80),1)
        for x in (64,80,96,112):
            self.assertLess(abs(value(x-.001)-value(x+.001)),1e-6)


if __name__ == "__main__":
    unittest.main()
