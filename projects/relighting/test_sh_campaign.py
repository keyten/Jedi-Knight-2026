"""08C regression tests on synthetic data, no map or game installation required."""
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest

import numpy as np

from . import campaign_measure as cm, campaign_points as cp, sh_review as sr
from .adaptive_reader import CORNERS, Reader


class Campaign(unittest.TestCase):
    def test_pk3_overrides_archived_effect_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/"catalog.csv").write_text("effect,direct,nested\nnew,FillLight,\nchild,,new\ndust,,\n")
            (root/"instances.csv").write_text(
                "map,entity,effect,origin\nkor1,1,new,0 0 0\nkor1,2,dust,4 0 0\n"
                "kor1,3,child,200 0 0\nkor2,4,new,400 0 0\n")
            fx = sr.fx_list(root, "kor1")
            np.testing.assert_array_equal(sr.nearest_fx(fx, np.array([[0,0,0],[200,0,0],[400,0,0]])), [1,3,-1])

    def test_disabled_effect_is_not_a_static_candidate(self):
        scene = SimpleNamespace(scene={"sources":[{"channels":{"objects":False,"direct":False}}]})
        self.assertEqual(sr.candidates(scene, np.zeros((1,3))), [("", "", 0.)])

    def test_limit_is_stratified(self):
        p = np.arange(1000)
        got = cp.limit(p,10,9)
        np.testing.assert_array_equal(got//100,np.arange(10))
        np.testing.assert_array_equal(got,cp.limit(p,10,9))
        np.testing.assert_array_equal(p,cp.limit(p,0,9))

    def test_distinguish_art_and_interpolation(self):
        # legacy RGB, its weight and style are different columns.
        ref = np.zeros((6,10))
        old = np.tile([.3,.3,.3,0.,1.,0.],(6,1))
        lm = np.tile([.3,.3,.3,0.,8.,10.],(6,1))
        fine = ref.copy()
        fine[0] = np.nan
        fine[1,6] = .2
        lm[2,4] = 0
        old[5,4] = 0
        flags,tags = sr.classify(ref,fine,old,lm,np.array([-1,-1,-1,-1,7,-1]))
        self.assertEqual(flags.tolist(),[1,2,3,4,5,0])
        self.assertFalse(tags[2,1])
        self.assertTrue(tags[0,3])
        old[:,5] = 1
        self.assertFalse(sr.classify(ref,ref,old,lm,np.full(6,-1))[1][:,2:4].any())

    def test_no_legacy_gate_and_level_fallback(self):
        layout = np.zeros(3,int), np.full(3,64), np.full(3,2)
        coarse = {tuple(q):(q,np.ones(31)) for q in CORNERS*64}
        visible = lambda p,q: q[0] == 0
        scene = SimpleNamespace(valid=lambda p:True,visible=visible)
        reader = Reader(layout,coarse,np.ones(8),scene.valid,visible)
        a,weights,level = cm.samples(scene,reader,np.array([[32.,32,32],[63,32,32]]),None)
        np.testing.assert_allclose(a[0],1)
        self.assertTrue(np.isnan(a[1]).all())
        self.assertEqual(level.tolist(),[0,-1])
        self.assertEqual(weights[0,0,0],.5)

    def test_separate_storeys_and_walls(self):
        points = np.array([[0,0,0],[40,0,0],[60,0,0],[60,0,100]],float)
        scene = SimpleNamespace(visible=lambda a,b: (a[0]<50) == (b[0]<50))
        groups = sr.connected(scene,None,points,128)
        self.assertEqual(groups[0],groups[1])
        self.assertNotEqual(groups[1],groups[2])
        self.assertNotEqual(groups[2],groups[3])

    def test_route_spike_and_missing_sample(self):
        v = np.zeros((5,10))
        v[:,0] = [0,.2,0,np.nan,.8]
        rows = sr.jump_summary("sample",np.tile([5,0,0],(5,1)),np.zeros((5,3)),
                               dict(ref=np.zeros_like(v),fine=v))
        self.assertEqual([rows[1][k] for k in ("up","down","spike","switches")],[1,1,1,2])
        self.assertEqual(rows[1]["forwardMax"],rows[1]["reverseMax"])

    def test_reject_modified_chunk(self):
        Path("build").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir="build") as tmp:
            dest = Path(tmp)
            (dest/"chunks").mkdir()
            p = dest/"chunks"/"0.npz"
            cp.save(p,points=np.zeros((1,3)))
            cp.write(dest/"audit.json",cp.cpu.encode(dict(chunks={p.name:cp.digest(p)},rows=1)))
            cp.write(p,b"truncated")
            with self.assertRaisesRegex(ValueError,"chunk hash"):
                sr.load_rows(dest)

    def test_degenerate_and_multiheight_leaf(self):
        space = SimpleNamespace(nodes=np.array([[0,-1,-2]]), planes=np.array([[1.,0,0,0]]),
                                leaves=np.zeros((2,12),int),refs=np.array([0]),
                                brushes=[np.array([[1.,0,0,1.]])])
        space.leaves[0,11] = 1
        space.leaves[1,0] = -1
        probes = np.array([[-1.,0,0],[0.,0,0],[1.,0,0],[2.,0,0]])
        self.assertEqual(cp.available(space,probes).tolist(),[False,False,False,True])
        self.assertEqual(len(cp.available(space,probes[:0])),0)


if __name__ == "__main__":
    unittest.main()
