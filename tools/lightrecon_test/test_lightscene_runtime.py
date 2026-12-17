"""Exercise the screenshot thresholds without starting the game."""
import unittest
from lightscene_runtime import metrics, compare


class FrameTests(unittest.TestCase):
    base = bytes(640 * 360 * 3)

    def test_local_change_below_mean_threshold(self):
        sample = bytearray(self.base)
        sample[:12 * 3] = bytes([255]) * 36
        self.assertLess(metrics(self.base, sample)["mae"], .05)
        with self.assertRaisesRegex(AssertionError, "block"):
            compare(self.base, self.base, sample, "local")

    def test_partial_bottom_block(self):
        sample = bytearray(self.base)
        for y in range(352, 360):
            for x in range(16):
                sample[(y * 640 + x) * 3] = 8
        result = metrics(self.base, sample)
        self.assertEqual(result["block"], 8)
        self.assertEqual(result["fraction"], 0)

    def test_percentile_boundary(self):
        sample = bytearray(self.base)
        sample[:230 * 3:3] = bytes([9]) * 230
        self.assertEqual(metrics(self.base, sample)["p999"], 0)
        sample[230 * 3] = 9
        result = metrics(self.base, sample)
        self.assertEqual(result["p999"], 9)
        self.assertEqual(result["fraction"], 231 / (640 * 360))
