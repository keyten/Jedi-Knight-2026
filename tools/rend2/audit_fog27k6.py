"""Package and replay the isolated 27K6 shaft experiment in hidden SP."""
import argparse
import json
import re
from pathlib import Path
import shutil
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile

import audit_fog27f as fog


WORK = Path(__file__).resolve().parents[2]
ROOT = WORK if (WORK / "build/air9").is_dir() else WORK.parents[1]
OUTPUT = ROOT / "build/rogue27k6"
DATA = WORK / "projects/relighting/lightscene/rogue27k6/t2_rogue.json"
MEMBER = "lighting/atmosphere/t2_rogue.json"


def package(path, source):
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        archive.write(source, MEMBER)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    parser.add_argument("--renderer", type=Path, required=True)
    parser.add_argument("--engine", type=Path, default=ROOT / "build/beam27k2/release/Release/openjk_sp.x86_64.exe")
    parser.add_argument("--source", type=Path, default=DATA)
    parser.add_argument("--maps", nargs="+", default=["t2_rogue"])
    parser.add_argument("--size", nargs=2, type=int, default=(768, 432))
    parser.add_argument("--modes", nargs="+", type=int, choices=(0, 1, 2, 3), default=[0, 1])
    parser.add_argument("--perf", action="store_true")
    parser.add_argument("--motion", action="store_true")
    parser.add_argument("--visual-and-motion", action="store_true")
    parser.add_argument("--jpeg", action="store_true")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--no-pack", action="store_true")
    parser.add_argument("--cache", type=Path, default=ROOT / "build/air9/sp/home/base/glslcache")
    parser.add_argument("--guards", action="store_true")
    args = parser.parse_args()
    OUTPUT.mkdir(exist_ok=True)

    final = ROOT / "build/air9/final"
    views = json.loads((final / "views.json").read_bytes())
    views["t2_rogue"] = {tag: pose for tag, pose in views["t2_rogue"].items() if tag.startswith("lamp")}
    academy = json.loads((ROOT / "build/air6/shafts/views.json").read_bytes())
    views["academy1"] = {"cross": academy["academy1"]["cross"]}
    for name, tag in (("t2_trip", "lamp0"), ("t2_wedge", "bsp-neck")):
        views[name] = {tag: views[name][tag]}
    for name in args.maps:
        fog.runner.POSES[name] = next(iter(views[name].values()))
    fog.runner.CONTENT = tuple(f"assets{i}.pk3" for i in range(4)) + tuple(
        f"improv_{i}_materials.pk3" for i in range(10, 14))

    def prepare(home):
        packs = ["build/hoth3-atmos/fog-accents-v2.pk3", "build/fog-families/beam-shapes.pk3",
                 "build/air9/air-27z-v8.pk3", "build/beam27k2/27k2-wedge-lenses.pk3"]
        if "academy1" in args.maps:
            # 27K5 predates AIR9 and also contains other maps. Override only Academy1.
            member = "lighting/atmosphere/academy1.json"
            with ZipFile(ROOT / "build/academy27k5/air-27k5.pk3") as original:
                with ZipFile(home / "zz-academy27k5.pk3", "w", ZIP_DEFLATED) as academy_pack:
                    academy_pack.writestr(member, original.read(member))
        for name in packs:
            shutil.copyfile(ROOT / name, home / Path(name).name)
        if not args.no_pack:
            package(home / "zzz-rogue27k6.pk3", args.source)
        for path in home.glob("*.pk3"):
            with ZipFile(path) as archive:
                assert not any(k.lower().endswith((".cfg", ".ent", ".bsp")) for k in archive.namelist())

    jpeg_shots = []
    def screenshot(name, label):
        if args.jpeg:
            jpeg_shots.append(f"{name}-{label}.jpg")
            return [f"echo 27K6_JPEG {name} {label}", f"screenshot {name}-{label}"]
        return [f"echo FOG27_SHOT {name} {label}", f"screenshot_tga {name}-{label}"]

    def motion_sequence(name):
        pose = views[name]["lamp1"]
        offsets = [*range(-60, 61, 3), *range(57, -61, -3)]
        commands = ["r_vfogMapMode 1", "r_volumetricFogDebug 0", "r_volumetricFogTemporal 1", "fixedtime 16"]
        for mode in args.modes:
            commands += [f"r_vfogShaftIntegration {mode}", "r_volumetricFogReset 1",
                         *fog.camera(pose), "wait 60"]
            for index, offset in enumerate(offsets):
                camera = [pose[0], pose[1] + offset, *pose[2:]]
                # Let the game tick apply fxcam before asking the renderer
                # for its asynchronous screenshot readback.
                commands += [*fog.camera(camera), "wait 5",
                             *screenshot(name, f"motion-{mode}-{index:03}"), "wait 5"]
        return commands

    def sequence(_, name, _game):
        commands = ["developer 1", "fixedtime 100", "cam_disable", "exitview", "wait 210",
                    "fixedtime 1", "cam_disable", "r_volumetricFogHybrid 0", "r_volumetricFogL2 0",
                    "r_vfogModelBeams 1", "r_vfogReplaceBspBeams 1", "r_vfogArtDensity 1",
                    f"r_vfogModelBeamDust {0.0008 if name == 't2_wedge' else 0.0005}",
                    "r_vfogArtScatter 1", "r_vfogAccentLibrary 1", "r_volumetricFogCompare 0", "r_screenshotJpegQuality 98"]
        if args.perf:
            commands += fog.runner.settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0))
            commands += ["r_volumetricFogTemporal 1", *fog.camera(fog.runner.POSES[name])]
            for index, mode in enumerate(args.modes + list(reversed(args.modes))):
                commands += ["r_vfogMapMode 1", f"r_vfogShaftIntegration {mode}", "wait 60",
                             "r_vfogStatus", "r_vfogLightStats"]
                commands += fog.runner.timing_windows(name, f"{mode}-{index}", 120)
            return commands
        if args.motion and name == "t2_rogue":
            return commands + motion_sequence(name)
        poses = list(views[name].items())
        for tag, pose in poses[:1] if args.quick else poses:
            cases = [("stock", 0, 0, 0, 0)]
            for mode in args.modes:
                cases += [(f"mode{mode}-t{temporal}", 1, mode, temporal, 0) for temporal in (0, 1)]
            cases += [("outline", 1, args.modes[-1], 0, 18)]
            for label, mapmode, mode, temporal, debug in cases:
                shot = f"{tag}-{label}"
                commands += [f"r_vfogMapMode {mapmode}", f"set r_vfogShaftIntegration {mode}",
                             f"r_volumetricFogTemporal {temporal}", f"r_volumetricFogDebug {debug}",
                             "r_volumetricFogReset 1", *fog.camera(pose), "wait 50", *fog.camera(pose),
                             f"echo 27K6 {name} {shot}", "r_vfogStatus", "r_vfogBeamStatus",
                             *screenshot(name, shot), "wait 8"]
                if name == "t2_rogue" and label == "outline":
                    for x, y in ((49, 5), (49, 15), (49, 30)):
                        commands += [f"echo 27K6 DEPTH {tag} {x} {y}", f"r_vfogProbe {x} {y}", "wait 5"]
        if args.guards and name == "t2_rogue":
            pose = views[name]["lamp0"]
            commands += [*fog.camera(pose), "r_volumetricFogDebug 0", "r_volumetricFogTemporal 0",
                         "r_vfogMapMode 1", "r_vfogShaftIntegration 1", "wait 24"]
            def guard(label):
                return [f"echo 27K6 GUARD {label}", "r_vfogStatus",
                        *screenshot(name, label), "wait 10"]
            commands += ["r_vfogArtDensity 0", "wait 16", *guard("density0"),
                         "r_vfogArtDensity 1", "r_drawfog 0", "wait 16", *guard("fog-off"),
                         "r_drawfog 1", "set sv_cheats 1"]
            commands += ["r_fogvol add box size 400 400 400 opaque 1000000 noise 0 at 5240 -3260 -690"] * 64
            commands += ["wait 20", *guard("budget"), "r_fogvol clear", "wait 20", *guard("recovered")]
        if args.visual_and_motion and name == "t2_rogue":
            commands += motion_sequence(name)
        return [command for command in commands if command != "developer 0"]

    options = SimpleNamespace(main=ROOT, output=OUTPUT / args.label, maps=args.maps,
        renderer=args.renderer, cache=args.cache,
        seed=ROOT / "build/od25/finalbody/profile.json", mode="perf" if args.perf else "visual",
        profile="rc", force_height=False, force_sun=False, warmup=80, frames=120 if args.perf else 0,
        paired=args.perf, fx=False, repeats=1, size=args.size, timeout=1200, commit="27K6")
    markers = (b"r_vfogReplaceBspBeams",)
    if any(args.modes):
        markers += (b"r_vfogShaftIntegration",)
    fog.runner.run(options, sequence, markers, prepare_home=prepare,
        engine_override=args.engine, minimum_free=128 * 1024**2,
        seed_overrides={"r_vfogMix": 1, "r_lightSceneFogScaleEnable": 1,
                        "r_volumetricFogDlightShadows": 1, "r_bloom": 1, "r_depthPrepass": 1,
                        "r_volumetricFog": 2, "r_noborder": 1})
    log = (options.output / "home/base/qconsole.log").read_text(errors="replace")
    render_sizes = re.findall(r"MODE: -1, (\d+) x (\d+) (?:noborder )?windowed", log)
    if not render_sizes or tuple(map(int, render_sizes[-1])) != tuple(args.size):
        raise RuntimeError(f"Requested {tuple(args.size)} but renderer reported {render_sizes}")
    missing = [name for name in jpeg_shots if not (options.output / "home/base/screenshots" / name).is_file()]
    if missing:
        raise RuntimeError(f"Missing JPEG screenshots: {missing}")


if __name__ == "__main__":
    main()
