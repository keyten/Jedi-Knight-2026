"""Offline regression tests for non-dyadic BSP sizes and full receipts."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from . import adaptive_grid as ag, adaptive_reader as cpu, full_grid
from .test_adaptive import fixture


SIZES = ((96,96,144), (144,128,192), (112,96,160), (224,224,272), (128,112,176), (80,80,144))


class SparseLevels(unittest.TestCase):
    def setUp(self):
        Path("build").mkdir(exist_ok=True)
        tmp = TemporaryDirectory(dir="build")
        self.addCleanup(tmp.cleanup)
        self.path, self.identity, _, _, self.data = fixture(Path(tmp.name))
        self.data["settings"] = dict(nodes=128, memory=131072, depth=4, sparseLevels=True)
        self.data["levels"] = [[64, []], [32, []], [16, [[16]*3]], [8, []]]
        self.data["nodes"] = [[*(16*np.array(q)).tolist(), 0, 0, 0, 3, *([0]*30)]
                              for q in np.ndindex(4,4,4) if any(q)]
        self.data["disk"] = [0]*8

    def load(self, step):
        step = np.array(step)
        layout = np.zeros(3,int), step, np.full(3,2)
        coarse = {tuple(p*step): (p*step, np.ones(31)) for p in cpu.CORNERS}
        self.path.write_bytes(ag.pack(self.data))
        layer = cpu.load(self.path, self.identity, layout, coarse, cpu.sha(cpu.encode(self.data["settings"])))
        if layer:
            return cpu.Reader(layout,coarse,np.ones(8),lambda p: True,lambda p,q: True,layer)

    def test_nonuniform_axes(self):
        for step in SIZES:
            with self.subTest(step=step):
                reader = self.load(step)
                for x, expected in [(0,1), (8,2), (16,3), (24,3), (32,3), (40,2), (48,1)]:
                    self.assertAlmostEqual(reader.sample([x,24,24])[0],expected)
                self.assertEqual(reader.sample(step)[0],1)
                self.assertIsNone(reader.sample(np.array(step)+.01))
                reader.styles[:] = -1
                self.assertIsNone(reader.sample([24]*3))

    def test_incompatible_occupied_level(self):
        self.data["levels"][0][1].append([0,0,0])
        for step in SIZES:
            self.assertIsNone(self.load(step))

    def test_level_order(self):
        self.data["levels"].pop(0)
        self.assertIsNone(self.load(SIZES[0]))

    def test_partial_package(self):
        args = SimpleNamespace(root=None, maps=["academy1"], output=self.path.parent)
        with patch.object(ag.bg.bsp,"archive_view",return_value={}), patch.object(
                ag,"verify",return_value={str(i):{} for i in range(34)}):
            with self.assertRaises(ValueError):
                full_grid.package(args)
        self.assertFalse((args.output/"rooms5-full.zip").exists())

    def test_pilot_receipt(self):
        args = SimpleNamespace(output=self.path.parent)
        dest = args.output/"academy1"
        dest.mkdir()
        for name in ["full","full-base"]:
            (dest/(name+".json")).write_text(json.dumps(dict(scope="pilot")))
        with self.assertRaises(ValueError):
            full_grid.verify(args,"academy1",{"academy1":{"sha256":"0"*64}})

    def test_batch_receipts_distinguish_pilot_and_campaign(self):
        root = self.path.parent/"scenes"
        root.mkdir()
        output = self.path.parent
        manifest = {"academy1": {}, "academy2": {}}
        (root/"manifest.json").write_bytes(cpu.encode(manifest))
        for name in manifest:
            folder = output/name
            folder.mkdir()
            (folder/"full.json").write_bytes(cpu.encode({"map":name}))
        args = SimpleNamespace(root=root, output=output, maps=["academy1"])
        with patch.object(full_grid,"verify") as verify:
            pilot = full_grid.seal_collection(args, manifest)
            verify.assert_called_once_with(args,"academy1",manifest)
            args.maps = list(manifest)
            campaign = full_grid.seal_collection(args, manifest)
        pilot_receipt, campaign_receipt = [json.loads(p.read_bytes()) for p in (pilot,campaign)]
        self.assertEqual(pilot_receipt["scope"],"pilot")
        self.assertEqual(set(pilot_receipt["maps"]),{"academy1"})
        self.assertEqual(campaign_receipt["scope"],"campaign")
        self.assertEqual(set(campaign_receipt["maps"]),set(manifest))

    def test_full_grid_preserves_existing_campaign_pilot(self):
        output = self.path.parent
        dest = output/"academy1"
        dest.mkdir()
        marker = dest/"points.json"
        marker.write_bytes(b"pilot receipt")
        args = SimpleNamespace(output=output)
        with patch.object(full_grid.full_base,"bake") as bake:
            with self.assertRaisesRegex(ValueError,"overwrit.*campaign pilot"):
                full_grid.build(("academy1",args,{}))
            bake.assert_not_called()
        self.assertEqual(marker.read_bytes(),b"pilot receipt")

    def test_overflow_rejects_whole_touching_rings(self):
        from . import full_cones
        scene = SimpleNamespace(layout=(np.zeros(3,int),np.full(3,128),np.full(3,2)),
                                g=SimpleNamespace(tri=np.empty((0,3,3))),
                                scene={"environment":{"directional":{
                                    "toEmitter":[0,0,1], "diameterDegrees":.53}}})
        cores = [[16,16,16],[32,16,16],[80,80,80]]

        def candidates(tri, centers, direction, radius):
            cell = np.flatnonzero((centers==[28,20,20]).all(1))[0]
            for i in range(cpu.MAX_TRIANGLES+1):
                yield cell,i

        with patch.object(full_cones.sun, "candidates", candidates):
            rejected, count = full_cones.oversized(scene, cores)
        self.assertEqual(rejected,cores[:2])
        self.assertEqual(count,513)
