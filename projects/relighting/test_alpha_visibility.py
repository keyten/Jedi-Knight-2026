import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import numpy as np
from PIL import Image

from . import bake_grid as bg
from .alpha_visibility import Masks, parse, restore, sample


SHADER = "grate { q3map_alphashadow cull twosided { map grate alphaFunc GE128 depthWrite } }"


class AlphaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.path = self.folder/"test.pk3"
        self.assets()

    def assets(self, shader=SHADER, alpha=127):
        im = Image.new("RGBA",(2,2))
        im.putdata([(255,0,0,alpha),(0,0,0,128),(0,0,0,255),(255,255,255,0)])
        png = io.BytesIO()
        im.save(png,format="PNG")
        with ZipFile(self.path,"w") as z:
            z.writestr("shaders/test.shader",shader)
            z.writestr("grate.png",png.getvalue())
            self.files = {n:(self.path,n) for n in z.namelist()}

    def world(self, layers=1):
        count = layers+1
        v = np.zeros(3*count,dtype=[("xyz","f",3),("st","f",2)])
        for z in range(count):
            v["xyz"][3*z:3*z+3] = [[0,0,z],[2,0,z],[0,2,z]]
            v["st"][3*z:3*z+3] = [[0,0],[2,0],[0,2]]
        w = SimpleNamespace(verts=v,world_first=0,world_surface_count=count,
            shader_sflags=[0,0],shader_cflags=[0,0],shader_names=["grate","wall"],
            surfs=[dict(shader=int(i==layers),type=1) for i in range(count)],
            surface_triangles=lambda i:np.arange(i*3,i*3+3)[None])
        g = bg.Geometry(w,np.ones((32,3)))
        g.masks = Masks(g,self.files,"point")
        return g

    def test_hit_and_remaining(self):
        g = self.world(3)
        p = np.array([[.25,.25,-1],[.5,.25,-1],[.25,.5,-1],[1.25,.25,-1]])
        d = np.tile([0.,0,1],(len(p),1))
        np.testing.assert_array_equal(g.trace(p,d)[0],[0]*4)
        h,t = bg.visibility(g,p,d)
        np.testing.assert_array_equal(h,[3,0,0,3])
        np.testing.assert_allclose(t,[4,1,1,4])
        h,t = bg.visibility(g,p[:1],d[:1],1.005)
        self.assertEqual(h[0],-1)
        self.assertTrue(np.isinf(t[0]))
        self.assertEqual(g.masks.stats["retraced"],6)
        h,t = bg.visibility(g,p[:1]+[0,0,3.5],-d[:1])
        self.assertEqual(h[0],-1)
        self.assertEqual(g.masks.stats["exhausted"],0)

    def test_limit(self):
        g = self.world(10)
        h,t = bg.visibility(g,np.array([[.25,.25,-1]]),np.array([[0.,0,1]]))
        self.assertEqual((h[0],g.masks.stats["exhausted"]),(8,1))
        self.assertAlmostEqual(t[0],9)

    def test_uv(self):
        a = np.array([[0,128],[127,255]],"u1")
        st = np.array([[-.25,.25],[1.,.25],[.25,-.25],[.5,.25]])
        np.testing.assert_array_equal(sample(a,st,False,"point"),[128,0,127,128])
        np.testing.assert_array_equal(sample(a,st,True,"point"),[0,128,0,128])
        np.testing.assert_array_equal(sample(a,st,False,"bilinear"),[128,64,127,64])
        np.testing.assert_array_equal(sample(a,st,True,"bilinear"),[0,128,0,64])

    def test_fallback(self):
        for shader in (SHADER*2, SHADER.replace("map grate","animMap 2 a b"),
                       SHADER.replace("map grate","map missing"),SHADER.replace("map grate","map grate tcMod scroll 1 0"),
                       SHADER[:-1]+"{ map other } }",SHADER.replace("depthWrite","alphaGen vertex depthWrite")):
            self.assets(shader)
            m = self.world().masks
            self.assertFalse(m.groups)
            self.assertIn("grate",m.inputs["fallback"])
        self.assertEqual(parse(SHADER.replace("map grate","clampMap grate")),("grate",True,"ge128"))

    def test_identity(self):
        g = self.world()
        key = g.masks.signature
        self.assertNotEqual(key,Masks(g,self.files,"bilinear").signature)
        (self.folder/"grid.json").write_bytes(b"{}")
        proof = self.folder/"grid.alpha.json"
        proof.write_text(json.dumps(dict(inputs=g.masks.inputs,signature=key,base=bg.sha(b"{}"))))
        restore(g,self.files,self.folder,key)
        self.assets(alpha=128)
        with self.assertRaises(ValueError):
            restore(g,self.files,self.folder,key)
        self.assets(SHADER.replace("GE128","GT0"))
        with self.assertRaises(ValueError):
            restore(g,self.files,self.folder,key)
        proof.unlink()
        with self.assertRaises(ValueError):
            restore(g,self.files,self.folder,key)

    def test_other_thresholds(self):
        for func,expected in (("GT0",[0,1]),("LT128",[0,1])):
            self.assets(SHADER.replace("GE128",func))
            g = self.world()
            p = np.array([[.25,.25,-1],[.75,.75,-1]])
            if func=="LT128":
                p[1,:2] = [.75,.25]
            h,_ = bg.visibility(g,p,np.tile([0.,0,1],(2,1)))
            np.testing.assert_array_equal(h,expected)

    def test_bad_uv_and_animated_overlay(self):
        g = self.world()
        g.world.verts["st"][0,0] = np.nan
        masks = Masks(g,self.files,"point")
        self.assertFalse(masks.groups)
        self.assertIn("0",masks.inputs["fallback"])
        with self.assertRaises(ValueError):
            parse(SHADER[:-1]+"{ animMap 3 a b depthFunc equal } }")
        with self.assertRaises(ValueError):
            parse(SHADER.replace("cull twosided",""))

    def test_finite_endpoint_and_empty(self):
        g = self.world()
        p = np.array([[.25,.25,-1]]*2)
        d = np.tile([0.,0,1],(2,1))
        end = np.array([.75,2.5])
        _,t = bg.visibility(g,p,d,end)
        np.testing.assert_array_equal(t>=end,[True,False])
        self.assertEqual(g.masks.stats["retraced"],1)
        self.assertEqual(len(bg.visibility(g,p[:0],d[:0])[0]),0)
