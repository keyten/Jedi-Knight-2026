"""Verify point photometry, contract and the authored fixtures."""
import math
import unittest
import numpy as np
from . import export_lightscene as ex
from .pipeline import lamp
from .campaign_audit import photometry, SCENE_PER_NIT, UNITS_PER_M


class PointExport(unittest.TestCase):
    def setUp(self):
        self.light = lamp('test-point','model',dict(type='point',center=[0,2,4],radius=8),
                          [1,1,1],.25,dict(entity=17,model='cave.md3'))
        self.doc = dict(environment=dict(period='interior',dome=None,directional=None),
                        sources=[ex.source(self.light)])

    def test_units(self):
        src = self.doc['sources'][0]
        ex.check(self.doc)
        self.assertEqual(src['emitter']['kind'],'point')
        cd = .25*512/SCENE_PER_NIT/UNITS_PER_M**2
        self.assertAlmostEqual(src['emitter']['peakCandela'],cd)
        self.assertAlmostEqual(photometry(self.light)[0]['nominalLumens'],4*math.pi*cd)
        self.assertEqual(src['rangeWorld'],325)
        self.light['owner']['range']=213
        self.assertEqual(ex.source(self.light)['rangeWorld'],213)

    def test_bad(self):
        e = self.doc['sources'][0]['emitter']
        for key,value in [('radius',0),('peakCandela',-1),('center',[0,0,np.nan]),('direction',[0,0,1])]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                ex.check(dict(self.doc,sources=[dict(self.doc['sources'][0],emitter=dict(e,**{key:value}))]))
