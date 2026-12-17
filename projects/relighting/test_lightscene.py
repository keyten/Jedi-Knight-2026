"""Contract and migration tests, without launching the game."""
import unittest
import numpy as np
from .export_lightscene import compile_scene, check, HERE
from .campaign_audit import SCENE_PER_NIT, revised
from .pipeline import load, to_ltc
from .review import pack_lights


class SceneTests(unittest.TestCase):
    def scene(self,m):
        return compile_scene(load(HERE/"maps"/(m+".lighting.json")),load(HERE/"sky_review.json")[m])

    def test_campaign(self):
        from collections import Counter
        totals=Counter()
        for m in load(HERE/"sky_review.json"):
            scene=self.scene(m)
            doc,_=revised(load(HERE/"maps"/(m+".lighting.json")))
            lights=sorted(doc["lights"],key=lambda x:x["id"])
            rows=scene["sources"]
            self.assertEqual([l["id"] for l in lights],[s["id"] for s in rows])
            packed=pack_lights(dict(lights=lights),"direct")
            # Emitter in lighting.h starts with five vec3s, then the range.
            np.testing.assert_allclose(packed[:,15],[s["rangeWorld"] for s in rows],rtol=1e-6)
            totals.update(s["emitter"]["kind"] for s in rows)
            for s,l in zip(rows,lights):
                e=s["emitter"]
                x=to_ltc(l)
                self.assertEqual(s["channels"],{k:v for k,v in l["channels"].items() if k!="liveDiffuse"})
                if x:
                    self.assertTrue(np.allclose(e["luminanceNits"]*s["colorY1"]*SCENE_PER_NIT,
                                                x["intensity"]*np.array(x["color"])))
                else:
                    self.assertEqual(e["kind"],"spot")
                    self.assertEqual(e["falloff"],"linearCosine")
        self.assertEqual(totals,dict(rect=9110,tube=769,spot=41))

    def test_sky(self):
        sky=self.scene("t3_bounty")["environment"]
        self.assertEqual(sky["period"],"night")
        self.assertEqual(sky["directional"]["kind"],"moon")
        self.assertGreater(sky["dome"]["diffuseHorizontalLux"],1000)
        self.assertIsNone(self.scene("t3_byss")["environment"]["directional"])
        self.assertIsNone(self.scene("t3_stamp")["environment"]["dome"])

    def test_reject_duplicates_and_invalid_geometry(self):
        a=self.scene("academy1")
        a["sources"].append(a["sources"][0])
        with self.assertRaises(ValueError):check(a)
        b=self.scene("hoth3")
        g=next(s["emitter"] for s in b["sources"] if s["emitter"]["kind"]=="spot")
        g["cookie"]=dict(path="textures/demo/mask.tga",up=g["direction"],mode="mask")
        with self.assertRaises(ValueError):check(b)
        del g["cookie"]
        g["cosInner"]=g["cosOuter"]
        with self.assertRaises(ValueError):check(b)
