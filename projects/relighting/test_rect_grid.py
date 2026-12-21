import unittest

import numpy as np

from .rect_grid import ROW, choose, decode, distance, encode, triangles


class RectGrid(unittest.TestCase):
    def test_selection(self):
        e = dict(kind="rect",direction=[0,0,1],right=[1,0,0],size=[8,4],
                 center=[0,0,0],luminanceNits=20)
        a = dict(id="z",channels=dict(objects=True,direct=True),emitter=e)
        b = dict(a,id="a")
        hidden = dict(a,channels=dict(objects=False,direct=True),emitter=dict(e,luminanceNits=200))
        p = np.array([[4,2,-3],[7,2,4]])
        np.testing.assert_allclose(distance(e,p),[3,5])
        self.assertEqual(choose([hidden,a,b],p),2)
        self.assertEqual(choose([b,a,hidden],p),0)
        with self.assertRaises(ValueError):
            choose([a],p+100)
        tri = np.array([[[-30,0,0],[30,0,0],[0,30,0]],[[20,0,0],[21,1,1],[22,1,2]]])
        np.testing.assert_equal(triangles(tri,e),tri[:1])

    def test_payload(self):
        meta = dict(inputs={},layer="sha",count=3,rows=2,triangles=1)
        rows = np.zeros(2,ROW)
        rows["index"] = [0,2]
        tri = np.arange(9).reshape(1,3,3)
        raw = encode(meta,tri,rows)
        m,t,r = decode(raw,{},"sha",3)
        self.assertEqual(m,meta)
        np.testing.assert_equal(t,tri)
        np.testing.assert_equal(r,rows)
        with self.assertRaises(ValueError):
            decode(raw,{},"other",3)
        for ids in ([0,0],[1,0],[0,3]):
            rows["index"] = ids
            with self.assertRaises(ValueError):
                decode(encode(meta,tri,rows),{},"sha",3)
        rows["index"] = [0,1]
        rows["sh"][0,0] = np.nan
        for bad in (raw[:-1],raw[:-1]+b"x",encode(meta,tri,rows)):
            with self.assertRaises(ValueError):
                decode(bad,{},"sha",3)
