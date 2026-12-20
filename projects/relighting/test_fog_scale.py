"""Optional source-level scattering weight, independent of the fog switch."""
import json
import unittest

from .export_lightscene import HERE, check, compile_scene, load_scene
from .pipeline import load


class FogScaleTests(unittest.TestCase):
    def test_export(self):
        doc = load(HERE/"maps/academy1.lighting.json")
        sky = load(HERE/"sky_review.json")["academy1"]
        original = compile_scene(doc, sky)
        self.assertFalse(any("fogScale" in s for s in original["sources"]))
        lamp = doc["lights"][0]
        lamp["fogScale"] = .15
        changed = compile_scene(doc, sky)
        source = next(s for s in changed["sources"] if s["id"] == lamp["id"])
        self.assertEqual(source.pop("fogScale"), .15)
        def serialize(scene):
            return json.dumps(scene, default=lambda x: x.tolist())
        self.assertEqual(serialize(original), serialize(changed))
        source["future"] = {"fogScale": None}
        source["channels"]["future"] = []
        check(changed)
        for invalid in (True, None, "1", [], {}, -1, 1.1, float("nan"), float("inf")):
            source["fogScale"] = invalid
            with self.assertRaises(ValueError):
                check(changed)

    def test_input(self):
        for token in ('1.0000000000000001', '1e-99', '1e999', 'NaN', '0,"fogScale":1', 'null'):
            with self.assertRaises(ValueError):
                load_scene('{"sources":[{"fogScale":' + token + '}]}')
        for value in (0, .05, .15, .3, 1):
            self.assertEqual(load_scene(json.dumps({"sources":[{"fogScale":value}]}))
                             ["sources"][0]["fogScale"], value)
