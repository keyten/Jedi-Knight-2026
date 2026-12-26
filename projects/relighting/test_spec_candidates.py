import math
import unittest
from .spec_candidates import change, lumens, point, UNITS


class Candidates(unittest.TestCase):
    def test_isotropic_equal_flux(self):
        e=dict(kind='tube',radius=13,start=[1,2,3],end=[1,2,13],luminanceNits=12345)
        p=point(e,UNITS)
        self.assertEqual(p['center'],[1,2,8])
        self.assertAlmostEqual(lumens(e,UNITS),lumens(p,UNITS))
        self.assertAlmostEqual(p['peakCandela'],12345*math.pi*13*10/(2*UNITS**2))

    def test_normalization_scope(self):
        s=dict(origin={'shader':'textures/imperial/light_prison'},
               emitter=dict(kind='rect',size=[18,2],luminanceNits=2000000))
        self.assertEqual(change('hoth2',s,UNITS,100),'keep')
        self.assertEqual(change('vjun2',s,UNITS,100),'trim')
        self.assertEqual(s['emitter']['luminanceNits'],100)
        s['emitter']['size']=[18,11]
        self.assertEqual(change('vjun2',s,UNITS,200),'keep')

    def test_no_general_tube_replacement(self):
        s=dict(origin={'effect':'env/small_fire'},emitter={'kind':'tube'})
        self.assertEqual(change('kor2',s,UNITS,None),'keep')
