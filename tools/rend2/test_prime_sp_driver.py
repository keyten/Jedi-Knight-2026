"""Run with python -m unittest discover -s tools/rend2 -p test_prime_sp_driver.py."""
import unittest

from prime_sp_driver import measure


LOG = """DRIVER_BEGIN yavin1b
fr:0 all:1024
GLSL: driver warmup submitted 322 surfaces in 2 views (147 ms)
[map load] local map total               9079 ms
fr:2 all:7429 sv:  0
fr:3 all:147 sv:  0
fr:4 all: 56 sv:  0
fr:5 all: 11 sv:  0
DRIVER_DONE yavin1b
"""


class MeasureTest(unittest.TestCase):
    def test_maps_and_first_frames(self):
        rows = list(measure(LOG + LOG.replace("yavin1b", "hoth2"), ["yavin1b", "hoth2"]))
        self.assertEqual([r["map"] for r in rows], ["yavin1b", "hoth2"])
        self.assertEqual(rows[0], dict(map="yavin1b", surfaces=322, views=2,
                                       warm_ms=147, load_ms=9079, first_ms=147,
                                       second_ms=56, samples=3, worst_ms=147))

    def test_incomplete_load(self):
        for broken in ("DRIVER_BEGIN", "DRIVER_DONE", "local map total", "driver warmup"):
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                list(measure(LOG.replace(broken, "missing"), ["yavin1b"]))

    def test_no_coverage(self):
        for broken in (LOG.replace("322 surfaces", "0 surfaces"),
                       LOG.replace("fr:", "missing"), LOG + "ERROR: failed"):
            with self.assertRaises(ValueError):
                list(measure(broken, ["yavin1b"]))
