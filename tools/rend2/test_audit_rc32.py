"""Regression tests for the package audit's fixtures and replay summaries."""
import unittest

from audit_rc32 import CAP_MODEL, SHADER_ERROR, caps_ent, timings


class CapsFixtureTest(unittest.TestCase):
    def setUp(self):
        self.original = (b'{\n"classname" "misc_model_static"\n"model" "' + CAP_MODEL + b'"\n}\n') * 8
        self.patch = self.original.replace(b'\n}', b'\n"zoffset" "23"\n}')

    def test_applies_exactly_eight_offsets(self):
        self.assertEqual(caps_ent(self.original, self.patch), self.patch)

    def test_rejects_different_offset(self):
        with self.assertRaisesRegex(ValueError, 'Unexpected change'):
            caps_ent(self.original, self.patch.replace(b'"23"', b'"24"', 1))

    def test_rejects_incomplete_patch(self):
        with self.assertRaisesRegex(ValueError, 'Expected 8'):
            caps_ent(self.original, self.patch.replace(b'"zoffset" "23"\n', b'', 1))


class ShaderLogTest(unittest.TestCase):
    def test_shader_asset_name_is_not_a_failure(self):
        self.assertIsNone(SHADER_ERROR.search('[map load] slow shader 1: 217 ms textures/skies/t1_fatal'))
        self.assertIsNotNone(SHADER_ERROR.search('GLSL program link failed'))
        self.assertIsNotNone(SHADER_ERROR.search("Couldn't compile shader"))
        self.assertIsNotNone(SHADER_ERROR.search('2026-12-23 17:03:01 ERROR: 0:92: syntax error'))

class TimingTest(unittest.TestCase):
    def test_cpu_and_gpu_have_separate_samples(self):
        stats = timings(
            'RC32_CPU_BEGIN\nfr:1 all: 8 sv: 1\nfr:2 all: 10 sv: 1\nRC32_CPU_END\n'
            'fr:3 all: 99 sv: 1\n'
            'RC32_GPU_BEGIN\nMain View 4: 2.300ms Forward+ cluster build: 0.049ms\n'
            'Main View 4: 2.100ms Forward+ cluster build: 0.048ms\nRC32_GPU_END\n'
        )
        self.assertEqual(stats['cpu_ms'], {'n': 2, 'median': 9, 'p95': 10, 'p99': 10})
        self.assertAlmostEqual(stats['gpu_ms']['Main View']['median'], 2.2)
        self.assertEqual(stats['gpu_ms']['Forward+ cluster build']['n'], 2)


if __name__ == '__main__':
    unittest.main()
