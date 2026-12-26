"""Data contract checks for atmosphere packs, independent of the game install."""
from copy import deepcopy
from unittest import TestCase

from .fog_atmosphere_pack import validate_shafts


class ShaftContract(TestCase):
    def setUp(self):
        self.doc = {
            "version": 2, "profiles": [],
            "BspShaftGroups": [{"id": g, "material": "a", "surfaces": [i]}
                               for i, g in enumerate(("east", "west"))],
            "zones": [{"Shaft": {"planes": [{}] * 6}, "shaftGroup": g}
                      for g in ("east", "west")],
        }

    def test_group_ownership(self):
        validate_shafts(self.doc)
        for field, value in (("id", "east"), ("surfaces", [0]), ("surfaces", [1, 1]),
                             ("surfaces", [-1]), ("surfaces", [])):
            d = deepcopy(self.doc)
            d["BspShaftGroups"][1][field] = value
            with self.assertRaises(ValueError):
                validate_shafts(d)

    def test_references(self):
        for key in ("east", "unknown"):
            self.doc["zones"][1]["shaftGroup"] = key
            with self.assertRaises(ValueError):
                validate_shafts(self.doc)

    def test_version_and_budget(self):
        self.doc["zones"] *= 16
        validate_shafts(self.doc)
        self.doc["version"] = 1
        with self.assertRaises(ValueError):
            validate_shafts(self.doc)
        self.doc["BspShafts"] = self.doc.pop("BspShaftGroups")[0]
        for zone in self.doc["zones"]:
            zone.pop("shaftGroup", None)
        with self.assertRaises(ValueError):
            validate_shafts(self.doc)
        self.doc["zones"] = self.doc["zones"][:1]
        validate_shafts(self.doc)
        self.doc["version"] = 2
        with self.assertRaises(ValueError):
            validate_shafts(self.doc)
