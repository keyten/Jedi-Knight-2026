"""Replay 27K7 with the existing isolated hidden-SP harness."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile

import audit_fog27f as fog

WORK = Path(__file__).resolve().parents[2]
ROOT = WORK.parents[1] if WORK.parent.name == "build" else WORK
OUT = ROOT / "build/beam27k7"
MAP = "t3_bounty"
COMBINED = (-1368, -30, 219, 163, 3)
WATCH = (11, 12, 13, 14, 15, 16, 18, 19, 20, 21, 22, 23)
CASES = ("both", "night", "dust", "hash", "vectors", "legacy", "perf", "scan", "reject", "guards")


def read(path):
    return json.loads(path.read_bytes())


def payload(mode):
    full = read(WORK / "projects/relighting/lightscene/27k7-experimental/t3_bounty.json")
    if mode in ("night", "dust"):
        full["BspShaftGroups"] = [g for g in full["BspShaftGroups"] if g["id"] == mode]
        full["zones"] = [z for z in full["zones"] if z.get("shaftGroup", mode) == mode]
    if mode == "hash":
        full["bspSha256"] = "0" * 64
    if mode == "vectors":
        # An intentionally oversized group, with all stress hulls in the same frustum.
        hull = next(z for z in full["zones"] if z.get("profile") == "lower")
        for i in range(16):
            zone = deepcopy(hull)
            zone["id"] = f"stress-{i}"
            full["zones"].append(zone)
    return json.dumps(full, allow_nan=False).encode()


def prepare(home, mode):
    for name in ("build/hoth3-atmos/fog-accents-v2.pk3", "build/fog-families/beam-shapes.pk3"):
        source = ROOT / name
        shutil.copyfile(source, home / source.name)
    with ZipFile(home / "zz-air-27k7-test.pk3", "w", ZIP_DEFLATED) as pack:
        if mode != "legacy":
            pack.writestr(f"lighting/atmosphere/{MAP}.json", payload(mode))
            return
        for map_name, source in (
            ("academy1", "build/academy27k5/air-27k5.pk3"),
            ("t2_trip", "build/air10/air-27z-v9.pk3"),
            ("t2_wedge", "build/air10/air-27z-v9.pk3"),
            ("t3_rift", "build/air10/air-27z-v9.pk3"),
        ):
            path = f"lighting/atmosphere/{map_name}.json"
            with ZipFile(ROOT / source) as previous:
                pack.writestr(path, previous.read(path))


def shot(name, label, pose, settings=(), wait=14):
    return [*settings, *fog.camera(pose), f"wait {wait}", *fog.camera(pose), "wait 4",
            f"echo FOG27_SHOT {name} {label}", "viewpos", "r_vfogStatus",
            f"screenshot_tga {name}-{label}", "wait 5"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=CASES)
    parser.add_argument("label")
    parser.add_argument("--renderer", type=Path, required=True)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--far", type=int)
    parser.add_argument("--integration", type=int, choices=(0, 1))
    parser.add_argument("--pose", nargs=5, type=float)
    parser.add_argument("--maps", nargs="+", choices=("academy1", "t2_trip", "t2_wedge", "t3_rift"))
    parser.add_argument("--tags", nargs="+", choices=[f"lamp{i}" for i in WATCH])
    parser.add_argument("--size", nargs=2, type=int, default=(768, 432))
    args = parser.parse_args()
    if args.far is None:
        args.far = 4096 if args.mode in ("both", "night", "dust", "legacy") else 12000
    poses = read(ROOT / "build/air10/views.json")
    bounty = poses[MAP]
    views = {MAP: {tag: bounty[tag] for tag in args.tags or [f"lamp{i}" for i in WATCH]}}
    if args.mode == "legacy":
        tier2 = read(ROOT / "build/air9/final/views.json")
        academy = read(ROOT / "build/air6/shafts/views.json")
        legacy = {
            "t2_trip": {tag: tier2["t2_trip"][tag] for tag in ("lamp0", "scene1")},
            "t2_wedge": {tag: tier2["t2_wedge"][tag] for tag in ("lamp0", "bsp-neck")},
            "t3_rift": {tag: poses["t3_rift"][tag] for tag in ("crystal", "chasm")},
            "academy1": {"cross": academy["academy1"]["cross"]},
        }
        views = {name: legacy[name] for name in (args.maps or legacy)}
    if args.mode in ("scan", "perf", "guards"):
        views[MAP] = {"profile": args.pose or COMBINED}
    if args.mode in ("hash", "vectors", "reject"):
        views[MAP] = {tag: bounty[tag] for tag in ("lamp14", "lamp15", "lamp20")}
        views[MAP]["profile"] = args.pose or COMBINED

    runner = fog.runner
    runner.CONTENT = tuple(f"assets{i}.pk3" for i in range(4)) + tuple(
        f"improv_{i}_materials.pk3" for i in range(10, 14))
    for name, cameras in views.items():
        runner.POSES[name] = next(iter(cameras.values()))

    def sequence(_, name, _game):
        commands = ["developer 1", "fixedtime 100", "exitview", "wait 210", "fixedtime 16", "timescale 1",
                    "r_volumetricFogTemporal 0", "r_volumetricFogHybrid 0", "r_volumetricFogL2 0",
                    "r_vfogAccentLibrary 1", "r_vfogArtDensity 1", "r_vfogArtScatter 1",
                    "r_vfogMapMode 1", "r_vfogModelBeams 1", "r_vfogReplaceBspBeams 1"]
        if args.integration is not None:
            commands += [f"r_vfogShaftIntegration {args.integration}"]
        if args.mode == "perf":
            commands += runner.settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0))
            for index, enabled in enumerate((0, 1, 1, 0, 1, 0, 0, 1)):
                commands += [f"r_vfogReplaceBspBeams {enabled}", *fog.camera(runner.POSES[name]),
                             "wait 48", f"echo 27K7_PERF {enabled}-{index}", "r_vfogStatus"]
                commands += runner.timing_windows(name, f"{enabled}-{index}", 96)
            return commands
        if args.mode == "guards":
            pose = runner.POSES[name]
            commands += shot(name, "long-range", pose)
            commands += shot(name, "short-range", pose, ["r_volumetricFogFar 1024"])
            commands += shot(name, "long-range-recovered", pose, [f"r_volumetricFogFar {args.far}"])
            commands += shot(name, "off", pose, ["r_vfogReplaceBspBeams 0"])
            commands += shot(name, "freeze", pose, ["r_vfogReplaceBspBeams 1", "r_volumetricFogFreeze 1"])
            commands += shot(name, "thaw", pose, ["r_volumetricFogFreeze 0"])
            commands += ["r_vfogZone export"]
            for tag in ("lamp11", "lamp14", "lamp15", "lamp16", "lamp20"):
                for distance in (4096, 12000):
                    commands += shot(name, f"{tag}-{distance}", bounty[tag],
                                     [f"r_volumetricFogFar {distance}", "r_volumetricFogReset 1"])
            return commands
        if args.mode == "scan":
            scans = [bounty[tag] for tag in ("lamp14", "lamp15", "lamp20", "lamp21", "view9")]
            scans += [(-3750, 900, 600, yaw, 9) for yaw in range(0, 360, 30)]
            scans += [(-3680, -6600, 800, yaw, 5) for yaw in (74, 82, 90, 98, 106)]
            if args.pose:
                scans.insert(0, args.pose)
            commands += ["r_volumetricFogFar 12000", "wait 20"]
            scans += [COMBINED, (-7452, 1568, 64, 350, 0)]
            for i, pose in enumerate(scans):
                commands += shot(name, f"scan-{i:02}", pose)
            return commands
        for tag, pose in views[name].items():
            commands += shot(name, f"{tag}-on", pose)
            if args.mode in ("both", "legacy"):
                commands += shot(name, f"{tag}-off", pose, ["r_vfogReplaceBspBeams 0"])
                commands += ["r_vfogReplaceBspBeams 1"]
        if args.mode == "both" and not args.tags:
            pose = bounty["lamp15"]
            commands += ["r_volumetricFogTemporal 1", "r_volumetricFogReset 1"]
            x, y, z, yaw, pitch = pose
            for i, angle in enumerate((yaw, yaw + 35, yaw + 75, yaw + 135, yaw + 180, yaw)):
                commands += shot(name, f"turn-{i}", (x, y, z, angle, pitch), wait=5)
            commands += shot(name, "zero", pose, ["r_vfogArtDensity 0"])
            commands += shot(name, "recovered", pose, ["r_vfogArtDensity 1"])
            commands += shot(name, "short-range", COMBINED, ["r_volumetricFogFar 1024"])
            commands += shot(name, "long-range", COMBINED, ["r_volumetricFogFar 12000"])
            commands += shot(name, "freeze", COMBINED, ["r_volumetricFogFreeze 1"])
            commands += shot(name, "thaw", COMBINED, ["r_volumetricFogFreeze 0"])
        return commands

    # Keep camera and status commands in the same developer session as AIR10.
    build_sequence = sequence

    def sequence_no_developer_reset(*values):
        return [cmd for cmd in build_sequence(*values) if cmd != "developer 0"]

    opts = SimpleNamespace(
        main=ROOT, output=OUT / args.label, maps=list(views), renderer=args.renderer,
        cache=args.cache or ROOT / "build/weather27r2-evidence/final-vjun1/home/base/glslcache",
        seed=ROOT / "build/od25/finalbody/profile.json", size=args.size, timeout=2100, commit="27K7",
        mode="perf" if args.mode == "perf" else "visual", profile="rc", force_height=False,
        force_sun=False, warmup=80, frames=96, paired=True, fx=False, repeats=1,
    )
    runner.run(opts, sequence_no_developer_reset, (b"r_vfogReplaceBspBeams",), minimum_free=200 * 1024**2,
               prepare_home=lambda home: prepare(home, args.mode),
               engine_override=ROOT / "build/campaign19/sp/main/openjk_sp.x86_64.exe",
               seed_overrides=dict(r_vfogMix=1, r_lightSceneFogScaleEnable=1, r_bloom=1,
                                   r_depthPrepass=1, r_volumetricFog=2, r_mergeLeafSurfaces=1,
                                   r_volumetricFogFar=args.far))


if __name__ == "__main__":
    main()
