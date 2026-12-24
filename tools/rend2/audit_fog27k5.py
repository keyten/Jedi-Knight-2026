"""Replay the 27K5 A/B and CPU/GPU timing windows in hidden SP."""
import argparse
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace

WORK = Path(__file__).resolve().parents[2]
ROOT = WORK if (WORK / "build/air6").is_dir() else WORK.parents[1]
OUT = ROOT / "build/academy27k5"
sys.path.insert(0, str(WORK / "tools/rend2"))
import audit_fog27f as fog

parser = argparse.ArgumentParser()
parser.add_argument("label")
parser.add_argument("--renderer", type=Path, required=True)
parser.add_argument("--maps", nargs="+")
parser.add_argument("--replace", action="store_true")
parser.add_argument("--guards", action="store_true",
                    help="Stress the fog budget on Academy1 and check other maps with replacement on")
parser.add_argument("--cache", type=Path, default=ROOT / "build/beam27k3/final-sp/home/base/glslcache")
parser.add_argument("--probe", action="store_true")
parser.add_argument("--extended", action="store_true")
parser.add_argument("--motion", action="store_true",
                    help="Capture a round trip across a lower shaft with temporal fog enabled")
parser.add_argument("--raster", action="store_true")
parser.add_argument("--legacy", action="store_true")
parser.add_argument("--merge", type=int, choices=(0, 1), default=1)
parser.add_argument("--perf", action="store_true")
parser.add_argument("--sun", action="store_true")
parser.add_argument("--engine", type=Path,
                    default=ROOT / "build/beam27k4/msvc/Release/openjk_sp.x86_64.exe")
parser.add_argument("--pack", type=Path, default=ROOT / "build/air6/air-27z-v5.pk3")
args = parser.parse_args()
if args.probe and args.replace:
    parser.error("--probe and --replace are separate replays")
if args.renderer.name != "rdsp-rend2_x86_64.dll":
    parser.error("--renderer must point to a DLL named rdsp-rend2_x86_64.dll")
views = json.loads((ROOT / "build/air6/shafts/views.json").read_bytes())
maps = args.maps or list(views)
for name in maps:
    if name in views:
        fog.runner.POSES[name] = views[name]["cross" if args.perf else "entry"]

fog.runner.CONTENT = tuple(f"assets{i}.pk3" for i in range(4)) + tuple(
    f"improv_{i}_materials.pk3" for i in range(10, 14)
)

def prepare(home):
    shutil.copyfile(args.pack, home / args.pack.name)

def sequence(_, name, _game):
    commands = ["developer 1", "fixedtime 100", "cam_disable", "exitview", "wait 210",
                "fixedtime 1", "cam_disable", "r_volumetricFogTemporal 0",
                "r_volumetricFogHybrid 0", "r_volumetricFogL2 0", "r_volumetricFogHeight 0",
                "r_vfogAccentLibrary 0", "r_vfogModelBeams 0", "r_vfogArtDensity 1",
                "r_vfogArtScatter 1", "r_volumetricFogCompare 0", "r_vfogBsp 1",
                "r_pbrPhysical", "r_mergeLeafSurfaces", "r_sunlightMode", "r_forceSun",
                "r_lightReconInfo"]
    if args.replace:
        commands += ["r_vfogReplaceBspBeams 1"]
    if args.perf:
        commands += fog.runner.settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0))
        for index, mode in enumerate((0, 1, 1, 0, 1, 0, 0, 1)):
            commands += [f"r_vfogMapMode {mode}",
                         *fog.camera(views[name]["cross"]), "wait 45", "r_vfogStatus"]
            commands += fog.runner.timing_windows(name, f"{mode}-{index}", 90)
        return commands
    if args.motion and name in views:
        commands += ["r_vfogMapMode 1", "r_volumetricFogTemporal 1", "r_volumetricFogReset 1",
                     *fog.camera([-1480, -1040, 805, 270, -12]), "wait 80"]
        route = list(range(-1480, -1335, 8))
        route += list(reversed(route[:-1]))
        for frame, x in enumerate(route):
            commands += [*fog.camera([x, -1040, 805, 270, -12]), "wait 5",
                         f"screenshot_tga {name}-motion-{frame:02d}", "wait 5"]
        return commands + ["fixedtime 16"]
    poses = views.get(name, {"entry": fog.runner.POSES[name]})
    if args.extended and name in views:
        poses = dict(poses)
        for x in range(-1472, -1343, 16):
            poses[f"move{abs(x)}"] = [x, -1040, 805, 270, -12]
        poses["wall"] = [-1408, -1450, 900, 270, -18]
    for tag, pose in poses.items():
        if not args.extended and tag not in ("entry", "steps", "cross", "high", "profile", "up"):
            continue
        cases = [("stock", 0, 0, 1), ("zones", 1, 0, 1)]
        if args.probe:
            cases = [("stock", 0, 0, 1), ("stack", 1, 0, 1), ("empty", 0, 1, 1),
                     ("zones", 1, 1, 1), ("repeat", 0, 0, 1)]
        if args.extended and tag == "cross":
            cases += [("density0", 1, 0, 0), ("repeat", 0, 0, 1)]
        if args.replace:
            cases += [("replace", 1, 0, 1)]
            if name not in views:
                cases = [("zones", 1, 0, 1), ("replace", 1, 0, 1)]
            if tag == "cross":
                cases += [("zero-gain", 1, 0, 0), ("emission-off", 1, 0, 1),
                          ("fog-off", 1, 0, 1), ("fallback-mode0", 0, 0, 1)]
        commands += fog.camera(pose)
        for label, zones, probe, strength in cases:
            if args.replace:
                replace = int(label not in ("stock", "zones"))
                commands += [f"r_vfogReplaceBspBeams {replace}",
                             f"r_volumetricEmission {int(label != 'emission-off')}",
                             f"r_drawfog {int(label != 'fog-off')}"]
            shot = f"{name}-{tag}-{label}"
            if args.probe:
                commands += [f"set r_academyDustProbe {probe}"]
            commands += [f"r_vfogMapMode {zones}", f"r_vfogArtDensity {strength}",
                         "r_volumetricFogReset 1", "wait 12", *fog.camera(pose), "wait 2",
                         f"echo 27K5 {shot}", "r_vfogStatus", f"screenshot_tga {shot}", "wait 8"]
    if args.guards and name == "academy1":
        commands += ["set sv_cheats 1", "r_vfogMapMode 1", "r_vfogArtDensity 1", "r_vfogReplaceBspBeams 1",
                     "r_drawfog 1", "r_volumetricEmission 1", *fog.camera(views[name]["cross"])]
        commands += ["r_fogvol add box size 400 400 400 opaque 1000000 noise 0 at -1656 -1056 784"] * 64
        commands += ["wait 16", "echo 27K5 BUDGET", "r_vfogStatus", "r_fogvol list",
                     "screenshot_tga academy1-budget", "wait 8", "r_fogvol clear", "wait 16",
                     "echo 27K5 BUDGET_RECOVERED", "r_vfogStatus",
                     "screenshot_tga academy1-budget-recovered", "wait 8",
                     "r_drawfog 0", "wait 10", "echo 27K5 NO_FROXELS", "r_vfogStatus",
                     "screenshot_tga academy1-no-froxels", "wait 8", "r_drawfog 1"]
    return commands + ["r_vfogLightVerify", "wait 10", "fixedtime 16"]

options = SimpleNamespace(main=ROOT, output=OUT / args.label, maps=maps, renderer=args.renderer,
    cache=args.cache,
    seed=ROOT / "build/od25/finalbody/profile.json", mode="perf" if args.perf else "visual",
    profile="rc", force_height=False, force_sun=args.sun, warmup=80,
    frames=90 if args.perf else 0, paired=args.perf, fx=False, repeats=1,
    size=(768, 432), timeout=1500, commit="27K5")
fog.runner.run(options, sequence, (), prepare_home=prepare,
    engine_override=args.engine,
    seed_overrides={"r_vfogMix": 1, "r_bloom": 1, "r_volumetricFog": 2,
                    "r_pbrPhysical": int(not args.legacy), "r_mergeLeafSurfaces": args.merge,
                    "r_gl43": int(not args.raster), "r_volumetricFogLightCompute": int(not args.raster),
                    "r_sunlightMode": int(args.sun), "r_drawSun": int(args.sun)})
