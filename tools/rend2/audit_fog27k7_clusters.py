"""Compare the conservative and plane-clipped 27K7 cluster masks in hidden SP."""
import argparse
from pathlib import Path
from types import SimpleNamespace

from audit_fog27k7 import COMBINED, MAP, ROOT, fog, prepare, read, shot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    parser.add_argument("--renderer", type=Path, required=True)
    parser.add_argument("--cache", type=Path)
    case = parser.add_mutually_exclusive_group()
    case.add_argument("--perf", choices=("both", "lamp15", "lamp20"))
    case.add_argument("--repeat-only", action="store_true", help="repeat the lamp20 A/B shots")
    parser.add_argument("--mask-cpu", action="store_true", help="compare mask reuse with plane clipping enabled")
    parser.add_argument("--size", nargs=2, type=int, default=(768, 432))
    opts = parser.parse_args()
    if opts.mask_cpu and not opts.perf:
        parser.error("--mask-cpu requires a --perf camera")
    views = read(ROOT / "build/air10/views.json")[MAP]
    views["both"] = COMBINED
    runner = fog.runner
    runner.CONTENT = tuple(f"assets{i}.pk3" for i in range(4)) + tuple(
        f"improv_{i}_materials.pk3" for i in range(10, 14))
    runner.POSES[MAP] = views[opts.perf or "lamp20"]

    def commands(*_):
        sequence = ["developer 1", "fixedtime 100", "exitview", "wait 210", "fixedtime 16", "timescale 1",
                    "r_volumetricFogTemporal 0", "r_volumetricFogHybrid 0", "r_volumetricFogL2 0",
                    "r_vfogAccentLibrary 1", "r_vfogArtDensity 1", "r_vfogArtScatter 1",
                    "r_vfogMapMode 1", "r_vfogModelBeams 1", "r_vfogReplaceBspBeams 1",
                    "r_vfogShaftIntegration 1"]
        if opts.perf:
            cvar = "r_vfogShaftMaskReuse" if opts.mask_cpu else "r_vfogShaftClusterCull"
            sequence += runner.settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0))
            for index, mode in enumerate((0, 1, 1, 0, 1, 0, 0, 1)):
                sequence += [f"{cvar} {mode}", *fog.camera(views[opts.perf]), "wait 48",
                             f"echo 27K7_CLUSTER_PERF {mode}-{index}", cvar, "r_vfogStatus"]
                sequence += runner.timing_windows(MAP, f"{mode}-{index}", 96)
            if opts.mask_cpu:
                sequence += runner.settings(dict(com_maxfps=125, com_maxfpsUnfocused=125, com_maxfpsMinimized=125))
                for index, mode in enumerate((0, 1, 1, 0)):
                    # Approach the test pose from the other area to exercise cache invalidation.
                    other = "both" if opts.perf == "lamp20" else "lamp20"
                    sequence += [*fog.camera(views[other]), "wait 7"]
                    sequence += shot(MAP, f"mask-{index}-{mode}", views[opts.perf],
                                     [f"{cvar} {mode}", "r_volumetricFogReset 1"])
        else:
            if not opts.repeat_only:
                views["inside"] = (-1918, -40, -131, 180, -15)
                for sampling in (1, 0):
                    for tag in ("lamp14", "lamp15", "lamp20", "inside", "lamp18"):
                        for mode in (0, 1):
                            sequence += shot(MAP, f"{tag}-sample{sampling}-{mode}", views[tag],
                                             [f"r_vfogShaftIntegration {sampling}", f"r_vfogShaftClusterCull {mode}",
                                              "r_volumetricFogReset 1"])
            # Keep the camera fixed for an A/B/B/A check of intermittent pixels.
            for index, mode in enumerate((0, 1, 1, 0)):
                sequence += shot(MAP, f"repeat-{index}", views["lamp20"],
                                 [f"r_vfogShaftClusterCull {mode}", "r_vfogShaftIntegration 1",
                                  "r_volumetricFogReset 1"])
            if not opts.repeat_only:
                sequence += ["r_volumetricFogTemporal 1"]
                for mode in (0, 1):
                    sequence += shot(MAP, f"temporal-{mode}", views["lamp20"],
                                     [f"r_vfogShaftClusterCull {mode}", "r_vfogShaftIntegration 1",
                                      "r_volumetricFogReset 1"], wait=96)
        return [cmd for cmd in sequence if cmd != "developer 0"]

    study = "beam27k7-mask-cpu" if opts.mask_cpu else "beam27k7-clusters"
    output = ROOT / "build" / study / opts.label
    output.parent.mkdir(parents=True, exist_ok=True)
    args = SimpleNamespace(main=ROOT, output=output, maps=[MAP], renderer=opts.renderer,
                           cache=opts.cache, seed=ROOT / "build/od25/finalbody/profile.json",
                           size=opts.size, timeout=2100, commit="27K7 cluster plane test",
                           mode="perf" if opts.perf else "visual", profile="rc", force_height=False,
                           force_sun=False, warmup=80, frames=96, paired=True, fx=False, repeats=1)
    marker = b"r_vfogShaftMaskReuse" if opts.mask_cpu else b"r_vfogShaftClusterCull"
    runner.run(args, commands, (marker,), minimum_free=(48 if opts.repeat_only else 100) * 1024**2,
               prepare_home=lambda home: prepare(home, "both"),
               engine_override=ROOT / "build/campaign19/sp/main/openjk_sp.x86_64.exe",
               seed_overrides=dict(r_vfogMix=1, r_lightSceneFogScaleEnable=1, r_bloom=1,
                                   r_depthPrepass=1, r_volumetricFog=2, r_mergeLeafSurfaces=1,
                                   r_volumetricFogFar=6400))


if __name__ == "__main__":
    main()
