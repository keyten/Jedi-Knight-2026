import unittest
import numpy as np

from . import rect_integral as ri, sh17
from . import test_alpha_visibility


class StripTests(unittest.TestCase):
    def test_partial_mask_and_edges(self):
        fixture = test_alpha_visibility.AlphaTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        g = fixture.world()
        e = dict(kind="rect", center=[.8,.3,.65], right=[1,0,0], direction=[0,0,-1],
                 size=[2.4,.019], luminanceNits=3500.)
        s = dict(emitter=e,rangeWorld=20.,colorY1=[1,1,1])
        for mode in ("point","bilinear"):
            g.masks = sh17.alpha_visibility.Masks(g,fixture.files,mode)
            errors = []
            for x in (.05,.32,.71,1.42):
                q = np.array([[x,.31,-.7]])
                values = {}
                for n in (2,64,128,256):
                    stats = {}
                    values[n] = ri.integrate(g,s,q,n,stats=stats)[0,0,0]*.2820947918e-4
                corrected = values[2]+ri.correction(g,s,q)[0,0,0]*.2820947918e-4
                visible = values[256]/(stats["open"][0]*.2820947918**2*1e-4)
                errors.append([abs(values[2]-values[256]),abs(corrected-values[256])])
                print(mode,x,"fraction",visible,"DC",*values.values(),corrected)
                self.assertTrue(0 < visible < 1)
                self.assertLess(abs(values[256]-values[128]),2e-5)
            stock, strips = np.mean(errors,axis=0)
            self.assertLess(strips,stock)
            self.assertGreater(g.masks.stats["skipped"],0)


    def test_od02_tracks_current_sources(self):
        from copy import deepcopy
        def light(key,kind,power):
            emitter = dict(kind=kind,peakCandela=power,cosOuter=.5,size=[4,8],luminanceNits=power)
            return dict(id=key,emitter=emitter,channels=dict(objects=True,direct=True,shadows=True))
        doc = dict(environment=dict(directional=None,dome=None),
                   sources=[light("a","rect",100),light("b","rect",20)])
        self.assertEqual(next(sh17.od.candidates("example",doc))[:2],(0,"a"))
        new = deepcopy(doc)
        new["sources"] = [light("p","point",1000),light("b","spot",20),light("a","rect",100)]
        self.assertEqual(next(sh17.od.candidates("example",new))[:2],(1,"b"))
        new["sources"][1]["channels"]["shadows"] = False
        self.assertEqual(next(sh17.od.candidates("example",new))[:2],(2,"a"))

    def test_profile_and_rule_mismatch(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"manifest.json").write_bytes(b"{}")
            for profile in sh17.PROFILES:
                with self.assertRaises(ValueError):
                    sh17.prepare(root,root/"out",{},profile)
            self.assertFalse((root/"out").exists())
        policy = sh17.strip_policy
        self.assertIsNone(policy.signature(dict(generator="rbsp-fibonacci32-area4-disk4-dome32bounce16-lambert1")))
        self.assertEqual(policy.signature(dict(generator=policy.PREFIX+policy.SIGNATURE)),policy.SIGNATURE)
        for generator in (policy.PREFIX+"0"*64,"offline-rect-strip-v2-"+policy.SIGNATURE):
            with self.assertRaises(ValueError):
                policy.signature(dict(generator=generator))

    def test_direct_once_and_identical_bounce(self):
        from types import SimpleNamespace
        e = dict(kind="rect",center=[0,0,0],right=[1,0,0],direction=[0,0,1],
                 size=[600,2],luminanceNits=3000)
        s = dict(id="strip",emitter=e,rangeWorld=1000,colorY1=[1,1,1],
                 channels=dict(objects=True,direct=True,indirect=True))
        scene = dict(sources=[s],environment=dict(directional=None,dome=None))
        g = SimpleNamespace(trace=lambda p,d:(np.full(len(p),-1),np.full(len(p),np.inf)))
        q = np.array([[146.,1.,16.]])
        normals = np.array([[0.,0.,-1.]])
        stock = sh17.bg.illuminate(g,scene,{},q)
        bounce = sh17.bg.illuminate(g,scene,{},q,normals)
        g.rect_correction = sh17.strip_policy.correction
        delta = ri.correction(g,s,q)
        self.assertGreater(abs(delta).max(),1)
        np.testing.assert_allclose(sh17.bg.illuminate(g,scene,{},q),stock+delta)
        self.assertEqual(bounce.tobytes(),sh17.bg.illuminate(g,scene,{},q,normals).tobytes())
