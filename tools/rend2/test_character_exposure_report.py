import tempfile
import unittest
from pathlib import Path

import numpy as np

from tools.rend2.character_exposure_report import metrics, read_pfm


class CharacterExposureReportTest(unittest.TestCase):
    def test_pfm_endian_and_row_order(self):
        image = np.arange(12, dtype=np.float32).reshape(2, 2, 3)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.pfm"
            for dtype, scale in (("<f4", -1), (">f4", 1)):
                path.write_bytes(f"PF\n2 2\n{scale}\n".encode() + image[::-1].astype(dtype).tobytes())
                np.testing.assert_array_equal(read_pfm(path), image)

    def test_lost_edges_require_hdr_detail_and_clipping_on_both_endpoints(self):
        hdr = np.array([[[1, 2, 1], [2, 2, 2], [4, 2, 4]]], dtype=np.float32)
        ldr = np.array([[[255, 255, 240], [255, 255, 255], [255, 255, 255]]], dtype=np.uint8)
        result = metrics(hdr, ldr, np.ones((1, 3), dtype=bool))
        self.assertEqual(result["lostEdgeR"], 1.0)
        self.assertEqual(result["lostEdgeG"], 0.0)
        self.assertEqual(result["lostEdgeB"], .5)
        self.assertAlmostEqual(result["clipB"], 2 / 3)
        ldr[0, :, 2] = [200, 200, 210]
        result = metrics(hdr, ldr, np.ones((1, 3), dtype=bool))
        self.assertEqual(result["lostEdgeB"], 0.0)
        self.assertEqual(result["flatEdgeB"], .5)


if __name__ == "__main__":
    unittest.main()
