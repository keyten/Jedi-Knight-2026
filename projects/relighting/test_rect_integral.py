"""Geometry, visibility and partition invariants for the offline area experiment."""
import unittest

import numpy as np

from . import adaptive_reader as cpu, bake_grid as bg, rect_integral as ri


class World:
    edge = False

    def trace(self,p,d):
        # Opaque half-plane at z=1, between a unit light and receivers at z=2.
        t = (1-p[:,2])/d[:,2]
        visible = (p[:,0]+t*d[:,0] >= 0) | (not self.edge)
        return np.zeros(len(p),int),np.where(visible,np.inf,t)


class Rectangle(unittest.TestCase):
    def setUp(self):
        self.g = World()
        self.s = dict(emitter=dict(kind="rect",direction=[0,0,1],right=[1,0,0],
                                  size=[2,2],center=[0,0,0],luminanceNits=1),
                      rangeWorld=100,colorY1=[1,1,1],channels=dict(direct=True,indirect=True,objects=True))
        self.doc = dict(environment=dict(dome=None,directional=None),sources=[self.s])

    def test_mismatched_settings_do_not_enable_correction(self):
        signature = cpu.sha(cpu.encode(ri.SETTINGS))
        meta = dict(generator="offline-rect-"+signature)
        with self.assertRaises(ValueError):
            ri.configure(self.g,meta,dict(settings={}))
        self.assertFalse(hasattr(self.g,"rect_correction"))
        ri.configure(self.g,meta,dict(settings=dict(rectIntegral=signature)))
        self.assertIs(self.g.rect_correction,ri.correction)

    def test_exact_open_and_backface(self):
        p = np.array([[0,0,1.],[0,0,-1],[0,0,0]])
        self.assertAlmostEqual(ri.omega(0,0,1,1,1),2*np.pi/3)
        result = ri.integrate(self.g,self.s,p)
        self.assertAlmostEqual(result[0,0,0],.2820947918*(2*np.pi/3)*(1-1e-8)**2)
        self.assertFalse(result[1:].any())

    def test_shadow_both_sides_and_reverse(self):
        self.g.edge = True
        p = np.column_stack((np.linspace(-1.2,1.2,49),np.zeros(49),np.full(49,2.)))
        a = ri.integrate(self.g,self.s,p)
        b = ri.integrate(self.g,self.s,p[::-1])
        np.testing.assert_allclose(a,b[::-1])
        self.assertFalse(a[0].any())
        self.assertGreater(a[-1,0,0],0)
        self.g.edge = False
        self.assertAlmostEqual(a[24,0,0]*2,ri.integrate(self.g,self.s,p[24:25])[0,0,0])

    def test_legacy_far_bounce_and_single_direct(self):
        p = np.array([[0.,0.,1],[0.,0.,6]])
        n = np.array([[0,0,-1.]]*2)
        old = bg.illuminate(self.g,self.doc,{},p)
        bounce = bg.illuminate(self.g,self.doc,{},p,n)
        np.testing.assert_allclose(old,ri.integrate(self.g,self.s,p,2))
        self.g.rect_correction = ri.correction
        updated = bg.illuminate(self.g,self.doc,{},p)
        np.testing.assert_array_equal(old[1],updated[1])
        np.testing.assert_allclose(updated[:1],ri.integrate(self.g,self.s,p[:1]),atol=1e-12)
        np.testing.assert_array_equal(bounce,bg.illuminate(self.g,self.doc,{},p,n))
