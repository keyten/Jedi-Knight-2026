"""Analytical checks for the offline halo and motion experiments."""
import unittest

import numpy as np

from .field_motion import halo, parts, training
from .field_motion_cache import probes, routes


class MotionTests(unittest.TestCase):
    def test_support_and_plateau(self):
        for width in (8,16,22):
            for shape in ("linear","smooth","rounded","quintic"):
                d = np.linspace(0,32,1025)
                a = halo(d,width,shape)
                self.assertTrue((np.diff(a)<=1e-12).all())
                self.assertTrue((a[d<=min(8,24-width)]==1).all())
                self.assertTrue((a[d>=min(8+width,24)]==0).all())
                x = np.linspace(0,width,51)+min(8,24-width)
                w = halo(x,width,shape)
                np.testing.assert_allclose(w+w[::-1],1.,atol=1e-12)
        with self.assertRaises(ValueError):
            halo(1.,25)

    def test_rounded_joins(self):
        for d in (8,10,22,24):
            v = halo(d+np.array([-1e-5,0.,1e-5]),16,"rounded")
            self.assertLess(abs(np.diff(v,2)[0])/1e-5,1e-5)

    def test_signed_decomposition(self):
        b,f,g,r = np.random.default_rng(15).random((4,7,11))
        expected = np.diff(b+r*g*(f-b))
        np.testing.assert_allclose(parts(b,f,g,r).sum(0),expected,atol=1e-14)
        # A constant bias across two otherwise perfect gradients leaves only
        # the geometry term when traversing a boundary at full support.
        terms = parts(np.ones_like(b), np.zeros_like(b), g, np.ones_like(b))
        np.testing.assert_allclose(terms[2],-np.diff(g))
        self.assertFalse(terms[[0,1,3]].any())

    def test_priority_penalizes_worse_steps(self):
        base = np.ones(36)
        fine = np.zeros_like(base)
        fine[12:24:2] = .3
        base[24:] = np.nan
        scores, gain, risk, count = training(base,fine,np.ones(36),np.zeros(36),np.ones(3))
        self.assertGreater(gain[1],0)
        self.assertGreater(risk[1],risk[0])
        self.assertGreater(scores[0],scores[1])
        self.assertEqual(count[2],0)
        self.assertFalse(np.isfinite(scores[2]))

    def test_holdout(self):
        cells = np.arange(144)[:,None]*np.array([64,0,0])
        train = probes(cells).reshape(-1,3)
        for count in (33,96):
            p, ids = routes(cells,count)
            self.assertEqual(len(set(ids)),24)
            self.assertFalse(set(map(tuple,train)).intersection(map(tuple,p.reshape(-1,3))))
            np.testing.assert_allclose(np.linalg.norm(np.diff(p,axis=1),axis=-1),.5)


if __name__ == "__main__":
    unittest.main()
