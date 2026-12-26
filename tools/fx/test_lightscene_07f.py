"""Unit tests and input verification for the LightScene 07F overlay."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.fx.audit_stock_fx import Corpus, effect_path, fields, parse
from tools.fx.build_lightscene_07f import FIRE, LAVA, RINGS, build
from tools.rend2.stock_lights.extract import bsp_lumps, entities


def digest(blob):
    return sha256(blob).hexdigest()


def csv_rows(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def primitives(data):
    return [node for node in parse(data.decode("cp1252")) if "group" in node]


def light_owners(corpus, path):
    pending, visited, owners = [path], set(), {}
    while pending:
        path = pending.pop()
        if path in visited:
            continue
        visited.add(path)
        nodes = primitives(corpus.read(path))
        light_types = [node["key"].lower() for node in nodes
                       if node["key"].lower() in {"light", "filllight"}]
        if light_types:
            owners[path] = light_types
        for node in nodes:
            props = fields(node["group"])
            for key in ("playfx", "emitfx", "impactfx", "deathfx"):
                pending.extend(effect_path(value) for value in props.get(key, []))
    return owners


class OverlayTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.base = self.root / "base"
        self.base.mkdir()
        self.stock = b"repeatDelay 300\nParticle\n{\n life 600\n}\n"
        with ZipFile(self.base / "assets1.pk3", "w") as archive:
            archive.writestr(LAVA, self.stock)
            archive.writestr(FIRE, b"wrong archive")
            archive.writestr("effects/env/small_fire.efx", b"already supported")
        with ZipFile(self.base / "~rend2_stock_fx.pk3", "w") as archive:
            archive.writestr(FIRE, self.stock)

    def test_only_exact_p0_paths_are_overridden(self):
        pack = build(self.base, self.root / "output")
        first = pack.read_bytes()
        self.assertEqual(first, build(self.base, pack.parent).read_bytes())
        with ZipFile(pack) as archive:
            self.assertEqual(archive.namelist(), [FIRE, LAVA])
            for path, expected in ((FIRE, 1), (LAVA, 2)):
                data = archive.read(path)
                self.assertTrue(data.startswith(self.stock))
                fills = primitives(data)[1:]
                self.assertEqual(len(fills), expected)
                for node in fills:
                    self.assertEqual(node["key"], "FillLight")
                    fill = fields(node["group"])
                    self.assertEqual(fill["count"], ["1"])
                    self.assertEqual(fill["shadows"], ["0"])
                    self.assertGreater(int(fill["life"][0]), 200)
                    self.assertIn("cullrange", fill)
                    self.assertEqual(fill.get("fireresponse"), ["light"] if path == FIRE else None)

    def test_rejects_new_light_ownership(self):
        for suffix in (b"FillLight\n{\n life 290\n}\n",
                       b"Particle\n{\n impactFx child\n}\n"):
            with ZipFile(self.base / "~~another.pk3", "w") as archive:
                archive.writestr(FIRE, self.stock + suffix)
            with self.assertRaisesRegex(ValueError, "already has light or delegates"):
                build(self.base, self.root / "output")


def verify_inputs(base, rooms, pack):
    manifest = json.loads((rooms / "manifest.json").read_bytes())
    catalog = {effect_path(row["effect"]): row for row in csv_rows(rooms / "catalog.csv")}
    proposed = csv_rows(rooms / "proposed.csv")
    links = csv_rows(rooms / "links.csv")
    instances = csv_rows(rooms / "instances.csv")
    assert {effect_path(row["effect"]) for row in proposed if row["priority"] == "P0"} == {FIRE, LAVA}
    corpus = Corpus(sorted(base.glob("*.pk3"), key=lambda path: path.name.upper()))
    result = {"manifest": digest((rooms / "manifest.json").read_bytes()), "maps": {},
              "effects": {}, "rooms": {}, "pack": digest(pack.read_bytes())}
    try:
        expected = {"kor1": (FIRE, 292), "kor2": ("effects/env/small_fire.efx", 30),
                    "yavin2": ("effects/env/small_fire.efx", 30),
                    "t3_bounty": ("effects/env/small_fire.efx", 3),
                    "taspir2": (LAVA, 5), "t1_rail": (RINGS, 10)}
        for path, name in ((FIRE, "torch"), (LAVA, "lava"), (RINGS, "rings"),
                           ("effects/env/small_fire.efx", "generic_torch")):
            owners = light_owners(corpus, path)
            assert bool(owners) == (name == "generic_torch")
            assert catalog[path]["pk3"] == corpus.source(path)["archive"]
            result["effects"][path] = dict(corpus.source(path), sha256=digest(corpus.read(path)),
                                           owners=owners)
        with ZipFile(base / "assets0.pk3") as stock, ZipFile(pack) as overlay:
            assert overlay.testzip() is None and overlay.namelist() == [FIRE, LAVA]
            for path in overlay.namelist():
                assert overlay.read(path).startswith(corpus.read(path))
                result["effects"][path]["overlaySha256"] = digest(overlay.read(path))
            for name, record in manifest.items():
                raw = (rooms / "maps" / (name + ".lightscene.json")).read_bytes()
                scene = json.loads(raw)
                assert len(raw) == record["bytes"] and digest(raw) == record["sha256"]
                bsp = f"maps/{name}.bsp"
                original = stock.read(bsp)
                assert scene["bspSha256"] == digest(original)
                active = corpus.read(bsp)
                if active != original:
                    changed = [i for i, (a, b) in enumerate(zip(bsp_lumps(original), bsp_lumps(active)))
                               if a != b]
                    result["rooms"][name] = dict(installed=digest(active), original=digest(original),
                                                 changedLumps=changed)
                fx_lights = [source for source in scene["sources"] if source.get("efx")]
                for source in fx_lights:
                    assert source["authoredChannels"] and not any(source["channels"].values())
                if name not in expected:
                    continue
                effect, count = expected[name]
                ent_path = f"maps/{name}.ent"
                ent = corpus.read(ent_path) if ent_path in corpus.index else bytes(bsp_lumps(active)[0])
                indices = {}
                for row in entities(ent):
                    keys = {key.lower(): value for key, value in row["keys"].items()}
                    if keys.get("classname") == "fx_runner" and "fxfile" in keys:
                        if effect_path(keys["fxfile"]) == effect:
                            indices[row["index"]] = keys
                assert len(indices) == count
                assert set(indices) == {int(row["entity"]) for row in instances
                                        if row["map"] == name and effect_path(row["effect"]) == effect}
                linked = {int(i) for row in links if row["map"] == name and row["role"] == "direct"
                          and effect_path(row["effect"]) == effect for i in row["entities"].split()}
                assert {source["origin"]["fxEntity"] for source in fx_lights
                        if effect_path(source["origin"]["effect"]) == effect} == linked
                delays = Counter((row.get("delay", "200"), row.get("random", "0"))
                                 for row in indices.values())
                assert delays == {("200", "0"): count}
                result["maps"][name] = dict(effect=effect, entities=sorted(indices),
                                            linked=sorted(linked), bsp=corpus.source(bsp),
                                            sceneSha256=digest(raw), entitySha256=digest(ent),
                                            bounce=sum(bool(s.get("efxBounce")) for s in scene["sources"]))
                if name == "t1_rail":
                    sources = {source["id"]: source for source in scene["sources"]}
                    pairs = {}
                    for ring in fx_lights:
                        panel = sources[ring["origin"]["pairedFixture"]]
                        reserved = ring["emitter"]["luminanceNits"]
                        stable = panel["emitter"]["luminanceNits"]
                        assert math.isclose(reserved / (reserved + stable), 0.25)
                        assert panel["channels"]["direct"]
                        pairs[ring["id"]] = dict(panel=panel["id"], ringNits=reserved,
                                                 panelNits=stable)
                    assert len(pairs) == 8
                    result["maps"][name]["pairs"] = pairs
    finally:
        corpus.close()
    return result


if __name__ == "__main__":
    if "--verify" in sys.argv:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--verify", action="store_true")
        parser.add_argument("--base", type=Path, required=True)
        parser.add_argument("--rooms", type=Path, required=True)
        parser.add_argument("--pack", type=Path, required=True)
        args = parser.parse_args()
        print(json.dumps(verify_inputs(args.base, args.rooms, args.pack), indent=2))
    else:
        unittest.main()
