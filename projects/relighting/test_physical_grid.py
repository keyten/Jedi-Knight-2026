"""Physical SH1 invariants, independent of campaign or renderer captures."""
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from . import adaptive_reader as cpu, grid_calibration, physical_grid
from .test_adaptive import fixture


class PhysicalGrid(unittest.TestCase):
    def test_isolated_peak_includes_both_sides_and_clips_at_edge(self):
        layout = np.array([[-64,0,0],[64,64,64],[3,2,2]])
        coarse = {tuple(q): (q,np.ones(3)) for q in layout[0]+64*cpu.CORNERS}
        scene = SimpleNamespace(layout=layout,coarse=coarse)
        self.assertEqual(physical_grid.contrast_cells(scene,1),[])
        coarse[(0,0,0)] = (np.zeros(3),np.full(3,1e5))
        cells = physical_grid.contrast_cells(scene,1)
        self.assertEqual(len(cells),16)
        self.assertEqual(cells[0],(-64,0,0))
        self.assertEqual(cells[-1],(32,32,32))

    def test_coverage_is_a_set_clipped_to_grid(self):
        layout = np.array([[-16,0,8],[32,16,24],[2,3,2]])
        a, b = (-16,0,8), (-8,0,8)
        grown = physical_grid.expand(layout,[b,a,b])
        self.assertEqual(grown,physical_grid.expand(layout,[a,b]))
        self.assertEqual(grown,sorted(set(grown)))
        self.assertEqual(len(grown),12)
        self.assertEqual(physical_grid.expand(layout,[]),[])

    def test_scene_only_and_transition(self):
        Path("build").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir="build") as tmp:
            path, identity, layout, coarse, _ = fixture(Path(tmp))
            scene = SimpleNamespace(layout=layout,identity=identity,coarse=coarse,
                                    masks=[0]*len(coarse),space=None,g=None,
                                    scene={"environment":{"directional":None}})
            scene.reader = lambda layer: cpu.Reader(layout, coarse, np.ones(8),
                                                     lambda p: True,lambda p,q: True,layer)

            def place(space, geometry, xyz):
                records = np.zeros(len(xyz),[("delta","<f4",3)])
                records["delta"][:,0] = .5
                return np.ones(len(xyz),bool),records

            def trace(xyz):
                result = np.zeros((len(xyz),31))
                result[:,0] = xyz[:,0]
                return result

            scene.trace = trace
            levels = [[64,[]],[32,[]],[16,[]],[8,[[96,96,96],[104,96,96]]]]
            with patch.object(physical_grid.ag,"place",place), patch.object(
                    grid_calibration,"solve",side_effect=AssertionError("probe fit")):
                reader,data,_ = physical_grid.bake(scene,levels,path)
                first = path.read_bytes()
                physical_grid.bake(scene,levels,path)
                self.assertEqual(first,path.read_bytes())
                physical_grid.bake(scene,data["levels"],path,expanded=True)
                self.assertEqual(first,path.read_bytes())
            keys = [tuple(row[:3]) for row in data["nodes"]]
            self.assertEqual(len(keys),len(set(keys)))
            for row in data["nodes"]:
                self.assertEqual(row[6],row[0]+.5)
            # The old guard cell has full resolution and a new guard fades
            # smoothly to the constant coarse signal outside its footprint.
            for x in (88.,90.125,96.,103.75,112.,119.99):
                self.assertAlmostEqual(reader.sample([x,99,98])[0],x+.5)
            for x in (80.,88.,96.,104.,112.,120.,128.):
                a,b = [reader.sample([x+d,99,98])[0] for d in (-1e-6,1e-6)]
                self.assertLess(abs(a-b),1e-4)
            self.assertAlmostEqual(reader.sample([84,99,98])[0],(1+84.5)/2)
            self.assertAlmostEqual(reader.sample([80,99,98])[0],1.)

    def test_production_builder(self):
        self.assertIs(grid_calibration.build, physical_grid.build)
