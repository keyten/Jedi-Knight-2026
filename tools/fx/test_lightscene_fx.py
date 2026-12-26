"""Checks for the map-scoped LightScene follow-up package."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.fx.audit_stock_fx import Corpus, effect_path, fields, parse
from tools.fx.build_lightscene_fx import (
    EXTRAS, FIRE_FILTER, GENERIC_SPARKS, IMPACT, MAPS, PACK, SPARK_BURSTS,
    TARGET_LIGHTS, TRACED_BOLTS, bolt_with_contact, map_entities, mapcfg,
)
from tools.rend2.stock_lights.extract import entities


def primitives(raw, kind):
    return [fields(node["group"]) for node in parse(raw.decode("cp1252"))
            if node["key"].lower() == kind.lower()]


class MapEffectsTest(unittest.TestCase):
    def test_mapcfg_preserves_existing_commands(self):
        original = b"r_bloomIntensity 0.15\r\nr_forceSun 0\r\n"
        self.assertEqual(mapcfg(original, "env/small_fire"),
                         original + b'\r\nset r_removeLightsFromFx "env/small_fire"\r\n')

    def test_only_the_traced_line_gets_the_lit_impact(self):
        bolt = b"""Line
{
  spawnFlags org2fromTrace traceImpactFx
  impactFx
  [
    env/btend
  ]
}
Line
{
  spawnFlags org2isOffset traceImpactFx
  impactFx
  [
    env/btend
  ]
}
"""
        self.assertEqual([node["impactfx"] for node in primitives(bolt_with_contact(bolt), "Line")],
                         [[IMPACT], ["env/btend"]])


def verify(base, pack):
    corpus = Corpus(sorted((p for p in base.glob("*.pk3") if p.name.lower() != PACK.lower()),
                           key=lambda p: p.name.upper()))
    counts, selections, used = Counter(), {}, {effect_path(IMPACT)}
    try:
        with ZipFile(pack) as overlay:
            assert overlay.testzip() is None
            for map_name, value in FIRE_FILTER.items():
                path = f"mapcfg/{map_name}.cfg"
                original = corpus.read(path) if path in corpus.index else b""
                assert overlay.read(path) == mapcfg(original, value)
                used.add(path)
            for map_name in MAPS:
                path = f"maps/{map_name}.ent"
                before = entities(map_entities(corpus, map_name))
                after = entities(overlay.read(path))
                used.add(path)
                assert len(before) == len(after)
                changed = {}
                for i, (previous, current) in enumerate(zip(before, after)):
                    old, new = previous["pairs"], current["pairs"]
                    assert [k for k, _ in old] == [k for k, _ in new]
                    diff = [(k.lower(), v, w) for (k, v), (_, w) in zip(old, new) if v != w]
                    if not diff:
                        continue
                    [(key, previous_fx, alias)] = diff
                    assert key == "fxfile" and previous["keys"]["classname"] == "fx_runner"
                    stock = effect_path(previous_fx)
                    name = stock[8:-4]
                    if name in GENERIC_SPARKS:
                        assert i in SPARK_BURSTS[map_name]
                    member = effect_path(alias)
                    assert member != stock
                    source = corpus.read(stock)
                    updated = overlay.read(member)
                    lights = primitives(updated, "FillLight")
                    if name in TRACED_BOLTS:
                        assert not lights and updated == bolt_with_contact(source)
                        owners = [line for line in primitives(updated, "Line")
                                  if line.get("impactfx") == [IMPACT]]
                        assert len(owners) == 1
                    else:
                        assert updated.startswith(source)
                        assert len(lights) == (2 if name == "env/tractor_beam" else 1)
                        assert all(p["count"] == ["1"] and p["shadows"] == ["0"] for p in lights)
                    used.add(member)
                    counts[name] += 1
                    changed[i] = alias
                selections[map_name] = changed
            contact = overlay.read(effect_path(IMPACT))
            assert contact.startswith(corpus.read(effect_path("env/btend")))
            [flash] = primitives(contact, "FillLight")
            assert flash["count"] == ["1"]
            assert set(overlay.namelist()) == used
            assert counts.keys() == EXTRAS.keys() | TRACED_BOLTS | TARGET_LIGHTS.keys()
    finally:
        corpus.close()
    return {"archive_sha256": sha256(pack.read_bytes()).hexdigest(), "mapcfg": FIRE_FILTER,
            "counts": dict(sorted(counts.items())), "entities": selections}


if __name__ == "__main__":
    if "--verify" in sys.argv:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--verify", action="store_true")
        parser.add_argument("--base", type=Path, required=True)
        parser.add_argument("--pack", type=Path, required=True)
        args = parser.parse_args()
        print(json.dumps(verify(args.base, args.pack), indent=2))
    else:
        unittest.main()
