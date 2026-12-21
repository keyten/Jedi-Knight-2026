"""Half-unit SH addressing, interpolation and rejection tests."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from . import adaptive_reader as cpu
from .adaptive_grid import pack
from .detail_grid import half_level
from .test_adaptive import fixture
from .half_audit import interpolate


class TestHalf(unittest.TestCase):
    def test_affine(self):
        rng = np.random.default_rng(20)
        p = rng.uniform(-64,64,(64,3))
        for h in (1,.5,.25):
            xyz = (np.floor(p[:,None,:]/h)+cpu.CORNERS)*h
            for v in interpolate(p,xyz@[1,2,3],h):
                np.testing.assert_allclose(v,p@[1,2,3],atol=1e-10)

    def test_half(self):
        with tempfile.TemporaryDirectory(dir="build") as tmp:
            path,identity,layout,coarse,data = fixture(Path(tmp))
            cfg = data["settings"] = dict(data["settings"],detail=1,half=1,depth=8,nodes=128)
            data["levels"].extend([h,[[64]*3]] for h in (32,16,8,4,2,1))
            data["levels"].append([.5,[[64.5,64.,64.],[65.,64.,64.]]])
            for i in range(3):
                for j in range(2):
                    for k in range(2):
                        data["nodes"].append([64.5+i*.5,64+j*.5,64+k*.5]+[0]*3+[i]+[0]*30)
            def read():
                path.write_bytes(pack(data))
                return cpu.load(path,identity,layout,coarse,cpu.sha(cpu.encode(cfg)))
            layer = read()
            self.assertIsNotNone(layer)
            reader = cpu.Reader(layout,coarse,np.ones(8),lambda p:True,lambda p,q:True,layer)
            for x in (64.5,64.75,64.99999,65,65.00001,65.25):
                self.assertAlmostEqual(reader.sample([x,64.25,64.25])[0],(x-64.5)*2)
            cfg["depth"] = 9
            data["levels"].append([.25,[[64.5,64.,64.]]])
            data["nodes"].append([64.75,64.25,64.25]+[0]*3+[5]+[0]*30)
            finer = read()
            self.assertIsNotNone(finer)
            last = cpu.Reader(layout,coarse,np.ones(8),lambda p:True,lambda p,q:True,finer)
            self.assertAlmostEqual(last.sample([64.75,64.25,64.25])[0],5.)
            data["levels"].pop()
            data["nodes"].pop()
            cfg["depth"] = 8
            cfg.pop("half")
            self.assertIsNone(read())
            cfg["half"] = 1
            data["levels"][-1][1][0][0] = 64.25
            self.assertIsNone(read())
            data["levels"][-1][1][0][0] = 64.5
            data["nodes"][-1][0] += .125
            self.assertIsNone(read())

    @patch("projects.relighting.detail_grid.bake_vertices")
    def test_midpoint_selects_only_curved_cell(self, bake):
        cores = [[0,0,0],[1,0,0]]
        nodes = [[i,j,k]+[0]*34 for i in range(3) for j in range(2) for k in range(2)]
        data = dict(nodes=nodes,settings=dict(memory=64<<20),
                    levels=[[h,[]] for h in (64,32,16,8,4,2)]+[[1,cores]])
        def trace(p):
            values = np.zeros((len(p),31))
            values[:,0:3] = 10000*np.maximum(0,1-p[:,0,None])
            return values
        scene = SimpleNamespace(coarse={},visible=lambda p,q:True,valid=lambda p:True,trace=trace)
        half_level(scene,data,100)
        self.assertEqual(data["levels"][-1],[.5,list(map(tuple,cpu.CORNERS*.5))])
        bake.assert_called_once_with(scene,data,data["levels"][-1][1],.5)
