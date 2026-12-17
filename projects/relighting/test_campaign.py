import math
import unittest
import numpy as np
from .campaign_audit import environment, photometry, SCENE_PER_NIT, UNITS_PER_M, Y
from .pipeline import lamp, to_ltc
from .sky_sensitivity import apply_study


class CampaignTests(unittest.TestCase):
    def test_luminance_and_chromaticity(self):
        for g in [dict(type="rect",size=[20,30],center=[0,0,0],right=[1,0,0],direction=[0,0,1]),
                  dict(type="line",start=[0,0,0],end=[0,0,50],radius=2)]:
            l=lamp("test","manual",g,[.4,.1,1],7,dict(range=500))
            v,a=photometry(l)
            self.assertAlmostEqual(a["color"]@Y,1)
            self.assertNotIn("intensity",a)
            np.testing.assert_allclose(a["color"]*a["luminanceNits"]*SCENE_PER_NIT,
                                       np.array(l["color"])*to_ltc(l)["intensity"])
            self.assertAlmostEqual(v["nominalLumens"],math.pi*512*7*(Y@l["color"])/UNITS_PER_M**2/SCENE_PER_NIT)

    def test_spot_keeps_axis(self):
        g=dict(type="spot",center=[0,0,0],direction=[0,0,1],radius=8,coneDegrees=60)
        v,a=photometry(lamp("cone","model",g,[1,1,1],2,dict(range=300)))
        self.assertIsNone(a)
        self.assertAlmostEqual(v["cosOuter"],math.cos(math.pi/6))
        self.assertGreater(v["cosInner"],v["cosOuter"])
        self.assertAlmostEqual(v["peakCandela"],1024/UNITS_PER_M**2/SCENE_PER_NIT)

    def test_horizontal_sky(self):
        sky=dict(state="sunny",dome=[.1]*3,sun=dict(color=[.2]*3,direction=[.8,0,.6],diameter=.53))
        p=dict(beam="moon",period="night",setting="clear",studyDhiLux=.06,studyDniLux=.22)
        s=environment(sky,p)
        self.assertAlmostEqual(s["previewEquivalent"]["globalHorizontalLux"],.22*math.pi/SCENE_PER_NIT)
        study=apply_study(dict(sky=sky),s)
        self.assertAlmostEqual(environment(study["sky"],p)["previewEquivalent"]["globalHorizontalLux"],.192)
        self.assertEqual(sky["sun"]["color"],[.2]*3)

    def test_no_direct_light(self):
        p=dict(beam="none",period="interior",setting="enclosed",studyDhiLux=0,studyDniLux=0)
        sky=dict(state="absent",dome=[0,0,0],sun=None)
        self.assertEqual(environment(sky,p)["previewEquivalent"]["globalHorizontalLux"],0)
        with self.assertRaises(ValueError):
            environment(sky,dict(p,studyDniLux=1))
