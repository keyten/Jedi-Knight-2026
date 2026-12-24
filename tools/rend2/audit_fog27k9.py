"""Build the 27K9 test PK3 and replay the t1_rail pilot in isolated hidden SP."""
import argparse
import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from audit_fog27k7 import ROOT, WORK, fog, shot


MAP = "t1_rail"
SOURCE = WORK / "projects/relighting/lightscene/27k9-experimental/t1_rail.json"
PACKAGE = "zz-27k9-fixtures-test.pk3"


def make_package(path, bad_hash=False, scatter_only=False):
    doc = json.loads(SOURCE.read_bytes())
    if bad_hash:
        doc["sceneSha256"] = "0" * 64
    if scatter_only:
        for fixture in doc["fixtures"]:
            fixture.pop("density", None)
    entry = ZipInfo(f"lighting/fixture-beams/{MAP}.json")
    with ZipFile(path, "w") as archive:
        archive.writestr(entry, json.dumps(doc, allow_nan=False) + "\n", ZIP_DEFLATED)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    parser.add_argument("--renderer", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--case", choices=("visual", "scatter", "perf", "baseline", "compare-off", "art", "bad-hash", "missing", "campaign", "motion"),
                        default="visual")
    parser.add_argument("--tags", nargs="+", default=["new122", "new182", "new4637", "new4638", "new4641", "new4645"])
    parser.add_argument("--size", nargs=2, type=int)
    parser.add_argument("--maps", nargs="+", choices=("hoth3", "t3_stamp", "t2_dpred",
                                                       "vjun1", "vjun2", "vjun3", "t3_bounty"))
    parser.add_argument("--paused", action="store_true", help="freeze SP for repeated pixel comparisons")
    parser.add_argument("--static-world", action="store_true",
                        help="isolate BSP geometry and fog in a frozen baseline comparison")
    parser.add_argument("--package-only", action="store_true")
    args = parser.parse_args()
    output = ROOT / "build/fixture27k9"
    output.mkdir(exist_ok=True)
    if args.package_only:
        make_package(output / PACKAGE)
        return
    if not args.renderer:
        parser.error("--renderer is required for SP")
    if args.static_world and not args.paused:
        parser.error("--static-world requires --paused")
    views = json.loads((ROOT / "build/air11/pilot/views.json").read_bytes())[MAP]
    runner = fog.runner
    runner.CONTENT = tuple(f"assets{i}.pk3" for i in range(4)) + tuple(
        f"improv_{i}_materials.pk3" for i in range(10, 14))
    runner.POSES[MAP] = views[args.tags[0]]
    maps = [MAP]
    if args.case == "campaign" or args.maps:
        air = json.loads((ROOT / "build/air11/views.json").read_bytes())
        stamp = json.loads((ROOT / "build/air10/views.json").read_bytes())["t3_stamp"]
        hoth = json.loads((ROOT / "build/hoth3-atmos/air2/manifest.json").read_bytes())["poses"]
        campaign = {"hoth3": hoth["hoth3"], "t3_stamp": stamp["view9"],
                    "t2_dpred": air["t2_dpred"]["lamp0"], "vjun1": air["vjun1"]["lamp13390"],
                    "vjun2": air["vjun2"]["lamp13869"], "vjun3": air["vjun3"]["lamp9950"],
                    "t3_bounty": [-3216, -832, 159, -90, 0]}
        maps = args.maps or list(campaign)
        runner.POSES.update(campaign)
        if args.case != "campaign":
            if len(maps) != 1 or args.case not in ("baseline", "compare-off", "missing"):
                parser.error("a single --maps level is supported for a baseline comparison")
            args.tags = ["world"]
            views = {"world": campaign[maps[0]]}

    def prepare(home):
        if args.paused:
            ui = home / "ui"
            ui.mkdir()
            (ui / "ingame.txt").write_text('loadmenu { "ui/fixture-pause.menu" }\n', encoding="ascii")
            (ui / "fixture-pause.menu").write_text(
                'menuDef { name "fixture_pause" rect 0 0 0 0 fullScreen 0 visible 1 '
                'onOpen { setcvar "cl_paused" "1"; } }\n', encoding="ascii")
        sources = [
            ROOT / "build/hoth3-atmos/fog-accents-v2.pk3",
            ROOT / "build/fog-families/beam-shapes.pk3",
            ROOT / ("build/air11/air11-rail-plus-six.pk3" if args.case == "art"
                    else "build/air11/air-27z-v10.pk3"),
        ]
        for path in sources:
            shutil.copy2(path, home / path.name)
        if args.case in ("visual", "scatter", "perf", "baseline", "compare-off", "bad-hash", "campaign", "motion"):
            make_package(home / PACKAGE, args.case == "bad-hash", args.case == "scatter")

    def commands(_, map_name, _exposure):
        sequence = [
            "developer 1", "fixedtime 100", "exitview", "wait 210", "fixedtime 1",
            "r_volumetricFogTemporal 0", "r_volumetricFogHybrid 0", "r_volumetricFogL2 0",
            "r_vfogAccentLibrary 1", "r_vfogAccent 0", "r_vfogScene 1", "r_vfogMapMode 1",
            "r_vfogArtDensity 1", "r_vfogArtScatter 1", "r_vfogModelBeams 1",
            "r_vfogShaftIntegration 1",
        ]
        if args.case == "campaign":
            pose = runner.POSES[map_name]
            if map_name == "t3_bounty":
                sequence += ["echo 27K9_BOUNTY_TARGET_BEFORE", "use list"]
            for mode in (0, 1, 2):
                sequence += shot(map_name, f"missing-library-{mode}", pose,
                                 [f"r_vfogFixtureBeams {mode}", "r_vfogReplaceBspBeams 1",
                                  "r_volumetricFogReset 1"])
            if map_name == "t3_bounty":
                for stage in ("toggle", "restore"):
                    sequence += ["use upper_bluegrad", "wait 14"]
                    sequence += shot(map_name, stage, pose, ["r_vfogFixtureBeams 1"])
        elif args.case == "motion":
            sequence += ["fixedtime 16", "r_vfogFixtureBeams 1", "r_vfogReplaceBspBeams 1"]
            for temporal in (0, 1):
                sequence += [f"r_volumetricFogTemporal {temporal}", "exitview",
                             "setviewpos 6340 0 306 0 0", "wait 24", "r_volumetricFogReset 1",
                             "+forward"]
                for i in range(4):
                    sequence += ["wait 12", "viewpos", "r_vfogStatus",
                                 f"screenshot_tga {MAP}-walk{temporal}-{i}", "wait 5"]
                sequence += ["-forward", "wait 8"]
            sequence += ["r_vfogMapMode 0", "r_vfogModelBeams 0", "wait 16", "r_vfogStatus",
                         f"screenshot_tga {MAP}-independent", "wait 8"]
        elif args.paused:
            sequence += ["d_npcfreeze 1", "fx_freeze 2", "uimenu fixture_pause",
                         "wait 24", "cl_paused", "sv_paused"]
            if args.static_world:
                sequence += ["r_drawEntities 0", "r_vfogScene 0", "wait 12"]
            for tag in args.tags:
                for replacement in (0, 1):
                    for index, mode in enumerate((0, 1, 1, 0)):
                        settings = [f"r_vfogReplaceBspBeams {replacement}", "r_volumetricFogReset 1"]
                        if args.case != "baseline":
                            settings += [f"r_vfogFixtureBeams {mode}"]
                        sequence += shot(map_name, f"{tag}-frozen{replacement}-{index}", views[tag], settings)
                    if args.case == "visual":
                        for suffix, scale in (("zero", 0), ("high", 4)):
                            sequence += shot(map_name, f"{tag}-frozen{replacement}-{suffix}", views[tag],
                                             ["r_vfogFixtureBeams 1", f"r_vfogFixtureBeamScale {scale}",
                                              "r_volumetricFogReset 1"])
                        sequence += ["r_vfogFixtureBeamScale 1"]
        elif args.case == "perf":
            sequence += runner.settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0))
            for i, mode in enumerate((0, 1, 1, 0)):
                label = f"fixture{mode}-{i}"
                sequence += [f"r_vfogFixtureBeams {mode}", "r_vfogReplaceBspBeams 1",
                             "wait 48", "r_vfogStatus"]
                sequence += runner.timing_windows(MAP, label, 32)
                for _ in range(8):
                    sequence += ["wait 4", "r_vfogStatus"]
        else:
            for tag in args.tags:
                for replace in (0, 1):
                    modes = (0,) if args.case in ("baseline", "compare-off", "art") else (0, 1)
                    for mode in modes:
                        settings = [f"r_vfogReplaceBspBeams {replace}",
                                    "r_volumetricFogReset 1"]
                        if args.case != "baseline":
                            settings += [f"r_vfogFixtureBeams {mode}"]
                        sequence += shot(MAP, f"{tag}-r{replace}-f{mode}", views[tag], settings)
            if args.case == "visual":
                tag = args.tags[0]
                sequence += shot(MAP, f"{tag}-scale0", views[tag],
                                 ["r_vfogFixtureBeams 1", "r_vfogFixtureBeamScale 0",
                                  "r_volumetricFogReset 1"])
                sequence += ["r_vfogFixtureBeamScale 1", "r_volumetricFogTemporal 1"]
                for mode in (0, 1):
                    sequence += shot(MAP, f"{tag}-temporal{mode}", views[tag],
                                     [f"r_vfogFixtureBeams {mode}", "r_volumetricFogReset 1"], wait=96)
        return [command for command in sequence if command != "developer 0"]

    perf = args.case == "perf"
    options = SimpleNamespace(main=ROOT, output=output / args.label, maps=maps, renderer=args.renderer,
                              cache=args.cache, seed=ROOT / "build/od25/finalbody/profile.json",
                              size=args.size or ((1920, 1080) if perf else (768, 432)),
                              timeout=2100, commit="27K9", mode="perf" if perf else "visual",
                              profile="rc", force_height=False, force_sun=False, warmup=80,
                              frames=32, paired=True, fx=False, repeats=1)
    markers = () if args.case == "baseline" else (b"r_vfogFixtureBeams",)
    runner.run(options, commands, markers, minimum_free=56 * 1024**2, prepare_home=prepare,
               seed_overrides=dict(r_vfogMix=1, r_lightSceneFog=1, r_lightSceneFogScaleEnable=1,
                                   r_volumetricFogDlightShadows=1, r_bloom=1, r_depthPrepass=1,
                                   r_volumetricFog=2, r_mergeLeafSurfaces=1, r_volumetricFogFar=6400))


if __name__ == "__main__":
    main()
