import json
import struct
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from prepare_sp import (CAMPAIGN, command, identity, install_recipes, observations,
                        offline_rows, program_keys, resume_index, validate, write_json)


LOG = """GLSL cache: 171 from glslcache/rend2_sp.bin, 0 compiled and stored, 0 rejected, 177.0 MB
DRIVER_BEGIN yavin1b
material DDC: 4 hits, 2 misses, 0 invalid, 0 writes
bevel: cache hit cache/bevel/yavin1b.bnc
material DDC: 50 hits, 0 misses, 0 invalid, 0 writes
GLSL: 21 lightall permutations for this level, 14 built (14 from cache)
GLSL: driver warmup submitted 322 surfaces in 2 views (147 ms)
[map load] local map total               9079 ms
fr:2 all:7429 sv:  0
fr:3 all:147 sv:  0
fr:4 all: 56 sv:  0
DRIVER_DONE yavin1b
"""


class InstallerTests(unittest.TestCase):
    def test_measurement(self):
        rows = observations(LOG, ["yavin1b"])
        validate(LOG, rows)
        self.assertEqual(rows[0]["hits"], 54)
        self.assertEqual(rows[0]["misses"], 2)
        self.assertEqual(rows[0]["bevel_hit"], 1)
        self.assertEqual(rows[0]["load_ms"], 9079)

    def test_rebuild_is_not_a_hit(self):
        for bad in ["normal maps: 23 lookups, 1 generated", "bevel: generated",
                    "GLSL: 2 of 2 programs linked in 2 helper processes",
                    "GLSL: 17 lightall permutations for this level, 12 built (9 from cache)",
                    "material DDC: 1 hits, 0 misses, 1 invalid, 0 writes",
                    "material DDC: 1 hits, 0 misses, 0 invalid, 1 writes"]:
            text = LOG.replace("DRIVER_DONE", bad + "\nDRIVER_DONE")
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate(text, observations(text, ["yavin1b"]))
        with self.assertRaises(ValueError):
            validate(LOG.replace("0 compiled", "5 compiled"), observations(LOG, ["yavin1b"]))

    def test_checkpoint(self):
        maps = ["yavin1b", "hoth2"]
        self.assertEqual(resume_index(maps, []), 0)
        self.assertEqual(resume_index(maps, ["yavin1b"]), 1)
        for wrong in [["hoth2"], maps * 2]:
            with self.assertRaises(ValueError):
                resume_index(maps, wrong)

    def test_input_changes_and_atomic_state(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            args = SimpleNamespace(basepath=path, config=path/"cfg", exe=path/"sp.exe", maps=["kor2"])
            for f in [args.exe, args.config, path/"rdsp-rend2_x86_64.dll"]:
                f.touch()
            state = identity(args)
            write_json(path/"state.json", state)
            self.assertEqual(state, json.loads((path/"state.json").read_text()))
            args.config.write_text("changed")
            self.assertNotEqual(state, identity(args))

    def test_shader_key_check(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "rend2_sp.bin"
            def binary(generation, keys):
                return struct.pack("<4sIQII", b"R2GC", 2, 42, generation, len(keys)) + b"".join(
                    struct.pack("<QIIIIQ", k, 0, 3, generation, 1, 0) + b"abc" + bytes(4) for k in keys)
            path.write_bytes(binary(1, [11]))
            before = program_keys(path)
            path.write_bytes(binary(2, [34, 11]))
            self.assertEqual(program_keys(path) - before, {34})
            for bad in (b"", binary(1, [11])[:-1], binary(1, [])):
                path.write_bytes(bad)
                with self.assertRaises(ValueError):
                    program_keys(path)

    def test_offline_evidence(self):
        data = """DRIVER_BEGIN yavin1b
OFFLINE_ASSETS yavin1b 10 pairs 2 batches 6 workers 122 ms
GLSL: driver warmup submitted 322 surfaces in 2 views (147 ms)
OFFLINE_READY yavin1b 1234 ms
DRIVER_DONE yavin1b
"""
        self.assertEqual(offline_rows(data, ["yavin1b"])[0]["pairs"], 10)
        for invalid in (data.replace("OFFLINE_READY", ""), data + "Server Initialization",
                        data.replace("322 surfaces", "0 surfaces"), data.replace("DRIVER_DONE", "")):
            with self.assertRaises(ValueError):
                offline_rows(invalid, ["yavin1b"])

    def test_campaign_manifest(self):
        with tempfile.TemporaryDirectory() as folder:
            mod = Path(folder)
            source = Path(__file__).with_name("sp_assets.txt")
            expected = install_recipes(mod, CAMPAIGN, source)
            self.assertEqual(expected, source.read_text().count("\nM "))
            directory = mod / "prepare"
            self.assertIn("refraction 18", (directory / "usage.txt").read_text())
            self.assertIn("lightall ", (directory / "usage.txt").read_text())
            def lines(name):
                return (directory / (name + ".txt")).read_text().splitlines()
            for name in CAMPAIGN:
                self.assertTrue(any(s.startswith("S ") for s in lines(name)))
            first, second = CAMPAIGN[:2]
            shared = [s for s in lines(first) if s.startswith("M ")]
            self.assertTrue(shared)
            self.assertTrue(set(shared).isdisjoint(lines(second)))
            original = lines(second)
            install_recipes(mod, [second], source)
            self.assertEqual(lines(second), shared + original)

    def test_paths_and_mode(self):
        args = SimpleNamespace(exe="sp.exe", basepath="game data")
        for bake in [True, False]:
            cmd = command(args, "work home", bake)
            self.assertEqual(cmd[cmd.index("fs_homepath")+1], "work home")
            self.assertEqual(cmd[cmd.index("fs_basepath")+1], "game data")
            self.assertEqual(cmd[cmd.index("r_preparedMaterials")+1], "2" if bake else "1")
            self.assertNotIn("fs_cdpath", cmd)
            self.assertEqual("cl_prepareSP" in cmd, bake)
        args.full = True
        self.assertNotIn("cl_prepareSP", command(args, "work home", True))
