import math
import unittest

from .academy_shafts import dot
from .fog_coverage_pack import connected_brushes, patch_sections, patch_zone


class FogCoveragePackTests(unittest.TestCase):
    def test_shared_faces_are_transitive(self):
        hulls = [({1, 2}, "a"), ({4}, "isolated"), ({2, 3}, "b"), ({3, 5}, "c")]
        self.assertEqual([["a", "b", "c"], ["isolated"]],
                         [[zone for _, zone in group] for group in connected_brushes(hulls)])

    def test_quadratic_sections_and_volume(self):
        section = [(-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0),
                   (1, 1), (0, 1), (-1, 1), (-1, 0)]
        controls = [(x * width + dx, y * width, z)
                    for width, dx, z in ((32, 0, 0), (21, .5, 32), (10, 1, 64))
                    for x, y in section]
        zone = patch_zone(12, controls, "fixture")
        self.assertEqual("grid-12", zone["shaftGroup"])
        self.assertEqual(12, len(zone["Shaft"]["planes"]))
        rings = list(patch_sections(controls))
        for clip in zone["Shaft"]["planes"]:
            plane = clip["p"]
            self.assertTrue(math.isclose(dot(plane[:3], plane[:3]), 1))
            self.assertTrue(all(dot(plane, p) + plane[3] >= -.001 for ring in rings for p in ring))
        gradient = zone["Shaft"]["gradient"]
        self.assertAlmostEqual(0, dot(gradient, rings[0][0]) + gradient[3])
        self.assertAlmostEqual(1, dot(gradient, rings[-1][0]) + gradient[3])


if __name__ == "__main__":
    unittest.main()
