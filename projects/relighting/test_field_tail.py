import unittest
from unittest.mock import patch
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .field_tail_report import verify

import numpy as np

from .field_tail import Candidate, losses
from .field_tail_cache import probes, routes
from .field_tail_diag import contributions


class TestTails(unittest.TestCase):
    def test_rare_growth_survives_mean_improvement(self):
        old = np.tile([0.,.01],(20,1))
        new = np.zeros_like(old)
        new[0,1] = .03
        drift,tail,peak = losses(old,new)
        self.assertLess(drift,0)
        self.assertAlmostEqual(tail,.01)
        self.assertAlmostEqual(peak,.02)

    def test_invalid_pairs_are_not_zero(self):
        old = np.zeros((24,2))
        old[1:,1] = np.nan
        self.assertEqual(losses(old,np.ones_like(old)*[0,1]),(1,1,1))

    def test_rank_and_veto(self):
        block = Candidate(0,((0,0,0),(16,0,0)),1,.02,.1,0,0,6,False,1,0,.002,.003)
        self.assertLess(block.merit("tail"),block.merit("planes"))
        block.drift = 1e-7
        self.assertEqual(block.merit("strict"),-np.inf)
        block.edge = block.center
        self.assertEqual(block.merit("tail"),-np.inf)

    def test_exact_signed_attribution(self):
        rng = np.random.default_rng(0)
        b,f,t,g,r = rng.random((5,8,40))
        old,new,terms = contributions(b,f,t,g,r)
        np.testing.assert_allclose(terms.sum(0),new-old,atol=1e-12)
        _,_,terms = contributions(b,f,t,g*0+1,r*0+1)
        np.testing.assert_array_equal(terms[1:],0)

    def test_holdout(self):
        cells = np.arange(144*3).reshape(-1,3)*16
        ids = np.arange(40)
        p,used = routes(cells,ids)
        train = probes(cells[ids])
        self.assertEqual(len(set(used)),48)
        self.assertFalse(np.intersect1d(p[:,:,2],train[:,2]).size)
        np.testing.assert_allclose(np.linalg.norm(np.diff(p,axis=1),axis=2),.5)
        np.testing.assert_allclose(np.linalg.norm(np.diff(train.reshape(-1,2,3),axis=1),axis=2),.5)

    @patch("projects.relighting.field_tail_report.inner_hash",return_value="inner")
    def test_metadata_must_match(self,inner):
        row = dict(map="t3_rift",sh1="a",od2="o",rx1="r")
        with TemporaryDirectory() as tmp:
            meta = Path(tmp)
            def write(name,**values):
                (meta/name).write_text(json.dumps(values),encoding="utf8")
            write("full.json",layer="a",added=[1])
            write("od.json",layer="a",sha256="o")
            write("rect.json",layer="inner",sha256="r")
            verify(row,[1],meta)
            with self.assertRaises(ValueError):
                verify(row,[2],meta)
            inner.assert_called_once()
            write("rect.json",layer="a",sha256="r")
            with self.assertRaises(ValueError):
                verify(row,[1],meta)
            with self.assertRaises(ValueError):
                verify(dict(row,od2="bad"),[1],meta)
