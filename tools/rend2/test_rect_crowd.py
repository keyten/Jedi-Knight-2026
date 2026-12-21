import unittest
import hashlib

import numpy as np

from projects.relighting.grid_occlusion import pack
from .rect_crowd import POINTS
from .rect_crowd_report import actors


class OcclusionTests(unittest.TestCase):
    def test_mesh(self):
        raw = pack("a"*64,np.arange(18).reshape(2,3,3))
        self.assertEqual(raw[:4],b"OC01")
        self.assertEqual(raw[4:68],hashlib.sha256(raw[68:]).hexdigest().encode())
        self.assertEqual(raw[68:132],b"a"*64)
        np.testing.assert_equal(np.frombuffer(raw,"<f4",offset=132),np.arange(18))
        for bad in (np.empty((0,3,3)),np.zeros((3,2,3)),np.full((1,3,3),np.inf)):
            with self.assertRaises(ValueError):
                pack("a"*64,bad)

    def test_actor_coverage(self):
        rows = "".join(f"GridStart {frame} e{i} 0 {x} {y} {z}\nGridRect gain 1 source 42\n"
                       f"RefineSelected 1\nGridEnd {frame} 0 0 0 -1 -1 -1 1\n"
                       for frame in range(3) for i,(x,y,z) in enumerate(POINTS))
        self.assertEqual(len(actors(rows,True)),24)
        for bad in (rows.replace("gain 1","gain 0",1),rows.replace("e0 ","e1 ",1),
                    rows.replace("GridStart","Missing",1),rows.replace("Selected 1","Selected 2",1)):
            with self.assertRaises(ValueError):
                actors(bad,True)
