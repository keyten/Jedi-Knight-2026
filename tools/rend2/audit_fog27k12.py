"""Run the 27K12 control matrix against an isolated hidden SP renderer."""
import argparse
import json
import os
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile

import audit_fog27a as runner

VIEWS = {
    "hoth3": ("hall",),
    "t1_rail": ("new182",),
    "vjun1": ("panel-11285-0", "panel-11936-0", "panel-11239-0"),
    "vjun2": ("panel-13005-0",),
    "vjun3": ("panel-7957-0", "panel-7822-0"),
    "t3_stamp": ("pair",),
}
LOCAL_INPUTS = ("Fx", "Gameplay", "Placed", "AutoLtc", "Map", "Glow",
                "Emissive", "SurfaceLight", "Additive")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("renderer", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--case", choices=("matrix", "pairs", "baseline", "missing", "off", "perf", "legacy-perf"), default="matrix")
    parser.add_argument("--maps", nargs="+", choices=VIEWS)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    root, case = args.root.resolve(), args.case
    maps = args.maps or list(VIEWS)
    views = json.loads((root / "build/air13/views.json").read_bytes())
    views["t3_stamp"] = {"pair": [-6250, -2190, 680, 8, -34]}
    runner.POSES.update({name: views[name][VIEWS[name][0]] for name in maps})
    runner.CONTENT = tuple(f"assets{i}.pk3" for i in range(4)) + tuple(
        f"improv_{i}_materials.pk3" for i in range(10, 14))

    def prepare(home):
        ui = home / "ui"
        ui.mkdir()
        (ui / "ingame.txt").write_text('loadmenu { "ui/fixture-pause.menu" }\n', encoding="ascii")
        (ui / "fixture-pause.menu").write_text(
            'menuDef { name "fixture_pause" rect 0 0 0 0 fullScreen 0 visible 1 '
            'onOpen { setcvar "cl_paused" "1"; } }\n', encoding="ascii")
        for name in ("hoth3-atmos/fog-accents-v2.pk3", "fog-families/beam-shapes.pk3"):
            source = root / "build" / name
            os.link(source, home / source.name)
        air = root / "build/air13/air-27z-v12.pk3"
        if case == "missing":
            with ZipFile(air) as source, ZipFile(home / air.name, "w", ZIP_DEFLATED) as target:
                for name in source.namelist():
                    if not name.startswith("lighting/fixture-beams/"):
                        target.writestr(name, source.read(name))
        else:
            os.link(air, home / air.name)
            if "t3_stamp" in maps:
                with ZipFile(root / "build/fixture27k10/zz-27k10-static-fixtures.pk3") as source:
                    name = "lighting/fixture-beams/t3_stamp.json"
                    with ZipFile(home / "zz-27k10-stamp.pk3", "w", ZIP_DEFLATED) as target:
                        target.writestr(name, source.read(name))

    def sequence(_, level, _exposure):
        legacy = case in ("baseline", "legacy-perf")
        controls = {
            "Scene": 0, "Accent": 0, "Bsp": 1, "Sun": 1, "Sh": 0,
            "MapMode": 1, "ReplaceBspBeams": 1, "ModelBeams": 1, "ShaftIntegration": 1,
            "FixtureBeams": 1, "FixtureBeamMix": 1 if legacy else 2, "FixtureBeamScale": 1,
            **{name: 0 for name in LOCAL_INPUTS},
        }
        if not legacy:
            controls.update(LocalLights=1, FixtureAttached=1, FixtureStandalone=1, FixtureMedium=1,
                            FixturePanels=1, FixtureCurtains=1, FixtureSpots=1, FixtureTubes=1,
                            FixtureModels=1, FixtureSurfaces=1, FixtureBudget=8)

        def settings(overrides):
            return [f"r_vfog{name} {value}" for name, value in {**controls, **overrides}.items()]

        pose = "fxcam " + " ".join(map(str, runner.POSES[level]))
        commands = [
            "r_we outsideshake 0", "fixedtime 100", "exitview", "wait 210", pose,
            "wait 30", "exitview", "cam_disable", "lock_disable", "wait 80", pose, "wait 30",
            "fixedtime 1", "r_volumetricFogTemporal 0", "r_volumetricFogHybrid 0", "r_volumetricFogL2 0",
            "r_vfogModelBeamHideOnly 0", "r_vfogModelBeamDust 0.0005", "r_vfogAccentLibrary 1",
            "r_we seed 27027", "r_we freeze", "fx_freeze 2", "d_npcfreeze 1",
            "cam_disable", "wait 8", "uimenu fixture_pause", "wait 24", "cl_paused", "sv_paused", pose,
        ]
        if case.endswith("perf"):
            commands += runner.settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0))
            profiles = [("scene-off", dict(Scene=1, FixtureBeams=0)), ("attached", dict(Scene=1)),
                        ("no-medium", dict(Scene=1, FixtureMedium=0)),
                        ("empty-inputs-off", dict(FixtureBeams=0)), ("standalone", {})]
            if legacy:
                profiles = profiles[:2]
            for index, (label, profile) in enumerate(profiles + list(reversed(profiles))):
                block = f"{label}-{index}"
                commands += settings(profile) + ["wait 40", f"echo K12_STATUS {level} perf {block}", "r_vfogStatus"]
                commands += runner.timing_windows(level, block, 32)
                for _ in range(5):
                    commands += ["wait 4", "r_vfogStatus"]
            return commands
        for tag in VIEWS[level]:
            pose = "fxcam " + " ".join(map(str, views[level][tag]))
            profiles = {}
            if case == "off":
                profiles = {"off": {}, "off-shapes": dict(FixtureBeams=0)}
            elif case == "pairs":
                profiles = {
                    "legacy-off": dict(Scene=1, FixtureBeamMix=1, FixtureBeams=0),
                    "legacy-on": dict(Scene=1, FixtureBeamMix=1),
                    "off": dict(FixtureBeams=0),
                    "standalone": {},
                    "limit0": dict(FixtureBudget=0),
                    "no-lights": dict(Scene=1, Accent=1, LocalLights=0,
                                      **{name: 1 for name in LOCAL_INPUTS}),
                    "original-shells": dict(ReplaceBspBeams=0, ModelBeams=0, FixtureBeams=0),
                }
            elif case == "baseline":
                profiles = {"legacy-off": dict(Scene=1, FixtureBeams=0), "legacy-on": dict(Scene=1)}
            elif case == "missing":
                profiles = {"legacy-off": dict(Scene=1, FixtureBeams=0, FixtureBeamMix=1), "missing": dict(Scene=1)}
            elif tag == VIEWS[level][0]:
                for bsp in (0, 1):
                    for scene, accent in ((0, 0), (0, 1), (1, 0), (1, 1)):
                        for shape in (0, 1):
                            profiles[f"b{bsp}s{scene}a{accent}f{shape}"] = dict(Bsp=bsp, Scene=scene, Accent=accent, FixtureBeams=shape)
                profiles.update({
                    "legacy-off": dict(Scene=1, FixtureBeamMix=1, FixtureBeams=0),
                    "legacy-on": dict(Scene=1, FixtureBeamMix=1),
                    "no-lights": dict(Scene=1, Accent=1, LocalLights=0,
                                      **{name: 1 for name in LOCAL_INPUTS}),
                    "original-shells": dict(ReplaceBspBeams=0, ModelBeams=0, FixtureBeams=0),
                    "models": dict(FixtureSurfaces=0), "panels": dict(FixtureModels=0, FixtureCurtains=0),
                    "curtains": dict(FixtureModels=0, FixturePanels=0),
                    "attached": dict(Scene=1, FixtureStandalone=0), "standalone": dict(FixtureAttached=0),
                    "no-duplicate": dict(Scene=1, FixtureAttached=0),
                    "no-medium": dict(FixtureMedium=0), "limit0": dict(FixtureBudget=0),
                    "limit1": dict(FixtureBudget=1), "restore": {},
                })
            else:
                profiles = {"diagnose-full": dict(Scene=1), "diagnose": {}}
            for label, profile in profiles.items():
                commands += settings(profile) + [
                    pose, "wait 12", f"echo K12_STATUS {level} {tag} {label}", "r_vfogStatus",
                    f"echo K12_SHOT {level} {tag} {label}", f"screenshot_tga {level}-{tag}-{label}", "wait 6",
                ]
                if label.startswith("diagnose"):
                    commands += ["r_lightSceneInfo", "r_ltcShadowStats", "r_forwardPlusStats"]
            if case == "matrix" and tag == VIEWS[level][0]:
                commands += settings({}) + [
                    "r_lightSceneLocalSurfaces 0", "wait 12", f"echo K12_STATUS {level} {tag} no-surfaces",
                    "r_vfogStatus", f"screenshot_tga {level}-{tag}-no-surfaces", "wait 6",
                    "r_lightSceneLocalSurfaces 1", "r_vfogLightVerify", "wait 6",
                ]
        if case == "matrix" and level == "hoth3":
            commands += ["r_vfogArtDensity 0", "r_volumetricFogScale 0", "r_volumetricFogHeight 0"]
            for label, overrides in (
                ("empty-off", dict(FixtureBeams=0)),
                ("empty-standalone", dict(FixtureAttached=0)),
                ("empty-no-medium", dict(FixtureMedium=0)),
                ("empty-attached", dict(Scene=1, FixtureStandalone=0)),
                ("empty-accent", dict(Accent=1, FixtureStandalone=0)),
            ):
                commands += settings(dict(ModelBeams=0, ReplaceBspBeams=0, **overrides))
                commands += [pose, "wait 16", f"echo K12_STATUS {level} hall {label}", "r_vfogStatus",
                             f"screenshot_tga {level}-hall-{label}", "wait 6"]
            commands += ["r_vfogArtDensity 1", "r_volumetricFogScale 1", "r_volumetricFogTemporal 1",
                         "r_lightSceneMotionTrace 1"] + settings({})
            for label, toggle in (("history-master-off", "r_vfogLocalLights 0"),
                                  ("history-master-on", "r_vfogLocalLights 1"),
                                  ("history-medium-off", "r_vfogFixtureMedium 0"),
                                  ("history-medium-on", "r_vfogFixtureMedium 1")):
                commands += [f"echo K12_HISTORY {label}", toggle, "wait 16"]
            commands += ["r_lightSceneMotionTrace 0", "r_volumetricFogTemporal 0"]
        return commands

    perf = case.endswith("perf")
    opts = SimpleNamespace(main=root, output=args.output, maps=maps, renderer=args.renderer,
                           cache=args.cache, seed=root / "build/od25/finalbody/profile.json",
                           size=(1280, 720) if perf else (640, 360), timeout=2400, commit="27K12",
                           mode="perf" if perf else "visual", profile="rc", force_height=False,
                           force_sun=False, warmup=45, frames=32, paired=True, fx=False, repeats=1)
    markers = () if case in ("baseline", "legacy-perf") else (b"r_vfogLocalLights", b"r_vfogFixtureMedium")
    runner.run(opts, sequence, markers, minimum_free=48 * 1024**2, prepare_home=prepare,
               seed_overrides=dict(r_vfogMix=1, r_lightSceneFog=1, r_lightSceneFogScaleEnable=1,
                                   r_volumetricFogDlightShadows=1, r_bloom=1, r_depthPrepass=1,
                                   r_volumetricFog=0 if case == "off" else 2, r_mergeLeafSurfaces=1,
                                   r_volumetricFogFar=6400))


if __name__ == "__main__":
    main()
