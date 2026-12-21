import unittest

import numpy as np

from .grid_tail import samples,summarize
from .interior_replay import child_queries


class TailTests(unittest.TestCase):
    def test_frozen_route(self):
        controls=np.array([[1,1,1],[1.125,1,1],[1,1,1]])
        prior={"levels":[[0,[]]]*5+[[2,[[0,0,0]]]]}
        layer={"levels":[[0,[]]]*5+[[2,[[0,0,0],[4,0,0]]]],"settings":{"childCorners":5}}
        a,b,c=np.split(child_queries(controls,layer,prior),3)
        np.testing.assert_array_equal(a,c)
        np.testing.assert_array_equal(a,[[1,1,1],[5,1,1]])
        np.testing.assert_array_equal(b,[[1.125,1,1],[5.125,1,1]])
        np.testing.assert_array_equal(child_queries(controls,layer,layer),controls)

    def test_preserve_tail_and_validate_identity(self):
        group={str(i) for i in range(24)}
        lines=[]
        for f in range(128):
            for i in range(24):
                lines.extend([f"GridWork {f} {i} 7 2 100000",
                              f"GridSearch {f} {i} {int(f%4 in (1,2))} 1 1",
                              f"GridActor {f} {50000 if (f,i)==(2,8) else 100} 1 {i}"])
        data="\n".join(lines)
        rows=list(summarize("test",samples(data,group,True)))
        self.assertEqual(len(rows),128)
        self.assertEqual(rows[2]["slowMs"],50)
        self.assertEqual(rows[2]["usualMs"],.1)
        self.assertEqual(rows[2]["usualMcycles"],.1)
        self.assertEqual(rows[2]["ms"],52.3)
        self.assertEqual(rows[2]["casts"],168)
        self.assertEqual(rows[2]["misses"],48)
        self.assertEqual(rows[2]["Mcycles"],2.4)
        for bad in ("GridWork 0 1 7 2 100000","GridWork 0 0 7 2 0",""):
            with self.assertRaises(ValueError):
                samples(data.replace(lines[0],bad,1),group,True)
