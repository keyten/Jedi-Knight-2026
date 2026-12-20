import unittest

from .sun_crowd import POINTS, commands
from .sun_crowd_report import check_trace, samples


def trace():
    return "".join(
        f"GridStart {frame} {i} 0 {x} {y} {z}.12\n"
        f"RefineStep 8 support=1 mix=1 used\nSunArea 0.2\nRefineSelected 8\n"
        f"GridEnd {frame} 0 0 0 -1 -1 -1 1\n"
        for frame in range(3) for i, (x, y, z) in enumerate(POINTS, 1)
    )


class CrowdTest(unittest.TestCase):
    def test_commands(self):
        c = commands("t3_hevil", "area", {})
        self.assertEqual(c.count("npc spawn stormtrooper"), 24)
        self.assertEqual(len(set(POINTS)), 24)
        self.assertEqual(c.count("echo TRACE_BEGIN"), 2)
        self.assertNotIn("r_lightSceneGridTrace 1", c[c.index("echo PERF_BEGIN"):c.index("echo PERF_END")])

    def test_reject_missing_duplicate_or_fallback(self):
        t = trace()
        self.assertEqual(len(check_trace(t, True)), 72)
        for bad in (t.replace("GridStart 0 2 ", "GridStart 0 1 "),
                    t.replace("SunArea 0.2", "SunArea 0", 1),
                    t.replace("RefineSelected 8", "RefineSelected 16", 1),
                    t.replace("2832", "2833", 1)):
            with self.assertRaises(ValueError):
                check_trace(bad, True)

    def test_profile(self):
        section = "TRACE_BEGIN\n" + trace() + "TRACE_END\n"
        perf = "".join(f"Main View {i}: 1.5ms\n" + f"GridCpu {i} 2.5 1\n" * (23 if i == 0 else 24)
                       + f"GridCpu {i} 1.0 0\n" for i in range(100))
        log = f"GridRefine ready\n{section}PERF_BEGIN\n{perf}PERF_END\n{section}SH_DONE"
        data = samples(log, "area")
        self.assertEqual(data["crowdUs"], [60.] * 99)
        self.assertEqual(data["allGridUs"], [58.5] + [61.] * 99)
        with self.assertRaises(ValueError):
            samples(log.replace(perf, perf * 4), "area")
