"""Reproduce 27K8 screenshots and paired GPU timing in isolated hidden SP."""
import argparse
import json
from math import cos, radians, sin
from pathlib import Path
import shutil
from types import SimpleNamespace
from zipfile import ZipFile

from audit_fog27k7 import ROOT, fog, read, shot

AIR11 = ROOT / "build/air11"
OUT = ROOT / "build/beam27k8"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    parser.add_argument("--renderer", type=Path, required=True)
    parser.add_argument("--pack", type=Path)
    parser.add_argument("--fresh-shaders", action="store_true", help="build a small cache inside the run")
    parser.add_argument("--mode", choices=("pairs", "missing", "baseline", "hash", "vectors",
                                           "slots", "boundary", "motion", "entity", "perf"), default="pairs")
    parser.add_argument("--maps", nargs="+", default=("taspir1", "taspir2"))
    parser.add_argument("--views", type=Path, default=AIR11 / "views.json")
    parser.add_argument("--tag")
    parser.add_argument("--pose", nargs=5, type=float)
    parser.add_argument("--groups", type=int, choices=(31, 32, 33), default=33)
    parser.add_argument("--far", type=int, default=4096)
    parser.add_argument("--curve-lod", type=int, help="override r_lodCurveError for patch comparison")
    reload_mode = parser.add_mutually_exclusive_group()
    reload_mode.add_argument("--save-reload", action="store_true", help="save and reload after the entity sequence")
    reload_mode.add_argument("--reload-autosave", action="store_true", help="reload the map autosave after the entity sequence")
    parser.add_argument("--size", nargs=2, type=int, default=(768, 432))
    opts = parser.parse_args()
    if (opts.save_reload or opts.reload_autosave) and opts.mode != "entity":
        parser.error("save/reload controls require --mode entity")
    if opts.mode == "entity" and any(level not in ("t2_wedge", "t3_byss", "t3_bounty") for level in opts.maps):
        parser.error("entity mode requires an inline-model map")
    if opts.mode in ("hash", "vectors", "slots", "boundary") and not opts.pack:
        parser.error("this mode requires --pack")
    poses = read(opts.views)
    views = {level: ({"manual": opts.pose} if opts.pose else
                     {opts.tag: poses[level][opts.tag]} if opts.tag else poses[level])
             for level in opts.maps}
    runner = fog.runner
    runner.CONTENT = tuple(f"assets{i}.pk3" for i in range(4)) + tuple(
        f"improv_{i}_materials.pk3" for i in range(10, 14))
    for level in views:
        runner.POSES[level] = next(iter(views[level].values()))

    def prepare(home):
        for relative in ("build/hoth3-atmos/fog-accents-v2.pk3", "build/fog-families/beam-shapes.pk3"):
            source = ROOT / relative
            shutil.copyfile(source, home / source.name)
        if opts.mode != "missing":
            shutil.copyfile(AIR11 / "air-27z-v10.pk3", home / "air-27z-v10.pk3")
        if not opts.pack or opts.mode in ("missing", "baseline"):
            return
        with ZipFile(opts.pack) as pack, ZipFile(home / "zz-air-27k8.pk3", "x") as out:
            for member in pack.namelist():
                level = Path(member).stem
                if level not in views:
                    continue
                doc = json.loads(pack.read(member))
                if opts.mode == "hash":
                    doc["bspSha256"] = "0" * 64
                if opts.mode in ("vectors", "slots", "boundary"):
                    eye = runner.POSES[level]
                    yaw, pitch = map(radians, eye[3:])
                    forward = (cos(pitch) * cos(yaw), cos(pitch) * sin(yaw), -sin(pitch))
                    def aim_distance(zone):
                        return sum((zone["Origin"][i] - eye[i] - 192 * forward[i]) ** 2 for i in range(3))
                    hull = min((z for z in doc["zones"] if "shaftGroup" in z), key=aim_distance)
                    group = hull["shaftGroup"]
                    if opts.mode == "boundary":
                        groups = doc["BspShaftGroups"]
                        selected = [g for g in groups if g["id"] != group][:opts.groups - 1]
                        selected += [g for g in groups if g["id"] == group]
                        if len(selected) != opts.groups:
                            raise ValueError(f"{level}: pack supplies fewer than {opts.groups} groups")
                        ids = {g["id"] for g in selected}
                        doc["BspShaftGroups"] = selected
                        doc["zones"] = [z for z in doc["zones"] if z.get("shaftGroup", group) in ids]
                    else:
                        count = 65 if opts.mode == "slots" else 40
                        doc["zones"].extend(dict(hull, id=f"stress-{i}") for i in range(count))
                    print(level, "diagnostic group", group)
                out.writestr(member, json.dumps(doc, separators=(",", ":")))

    def sequence(_, level, _game):
        commands = ["developer 1", "god", "notarget", "fixedtime 100", "exitview", "wait 210", "fixedtime 1", "timescale 1",
                    "r_volumetricFogTemporal 0", "r_volumetricFogHybrid 0", "r_volumetricFogL2 0",
                    "r_vfogAccentLibrary 1", "r_vfogArtScatter 1", "r_vfogArtDensity 1",
                    "r_vfogShaftIntegration 1", "r_vfogShaftClusterCull 1", "r_vfogMapMode 1"]
        if opts.curve_lod is not None:
            commands += [f"r_lodCurveError {opts.curve_lod}"]
        if opts.mode == "perf":
            commands += ["fixedtime 16"]
            commands += runner.settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0))
            pose = runner.POSES[level]
            for index, enabled in enumerate((0, 1, 1, 0, 1, 0, 0, 1)):
                label = f"{enabled}-{index}"
                commands += [f"r_vfogReplaceBspBeams {enabled}", *fog.camera(pose), "wait 48",
                             f"echo 27K8_PERF {label}", "viewpos", "r_vfogStatus"]
                commands += runner.timing_windows(level, label, 96)
            return commands
        if opts.mode == "entity":
            targets = {"t2_wedge": ("Hanger_Beams", "inner_shell_1"),
                       "t3_byss": ("claw_field",), "t3_bounty": ("upper_bluegrad",)}
            pose = runner.POSES[level]
            commands += shot(level, "stock", pose, ["r_vfogReplaceBspBeams 0"])
            commands += shot(level, "start", pose, ["r_vfogReplaceBspBeams 1"])
            for target in targets[level]:
                commands += shot(level, f"{target}-first", pose, [f"use {target}", "wait 30"])
                commands += shot(level, f"{target}-second", pose, [f"use {target}", "wait 30"])
            if opts.save_reload:
                slot = f"coverage-{level}"
                commands += ["exitview", "wait 25", f"save {slot}", "wait 42", f"load {slot}", "wait 240"]
                commands += shot(level, "reloaded", pose)
            if opts.reload_autosave:
                commands += [f"load auto_{level}", "wait 400", "developer 1", "exitview", "wait 20"]
                commands += shot(level, "autosave", pose, ["r_vfogReplaceBspBeams 1"])
            return commands
        if opts.mode == "motion":
            x, y, z, yaw, pitch = runner.POSES[level]
            angle = radians(yaw)
            commands += ["fixedtime 16", "r_volumetricFogTemporal 1"]
            for enabled in (0, 1):
                commands += [f"r_vfogReplaceBspBeams {enabled}", "r_volumetricFogReset 1"]
                steps = [*range(17), *range(15, -1, -1)]
                for index, step in enumerate(steps):
                    pose = (x + 4 * step * cos(angle), y + 4 * step * sin(angle), z, yaw, pitch)
                    commands += shot(level, f"motion-{enabled}-{index:02}", pose, wait=2)
            return commands
        for tag, pose in views[level].items():
            commands += shot(level, f"{tag}-off", pose, ["r_vfogReplaceBspBeams 0"])
            commands += shot(level, f"{tag}-on", pose, ["r_vfogReplaceBspBeams 1"])
            commands += shot(level, f"{tag}-zero", pose, ["r_vfogArtDensity 0"])
            commands += ["r_vfogArtDensity 1"]
        return commands

    args = SimpleNamespace(main=ROOT, output=OUT / opts.label, maps=list(views),
                           renderer=opts.renderer.resolve(), cache=None if opts.fresh_shaders else
                           ROOT / "build/beam27k7-clusters/final-repeat/home/base/glslcache",
                           seed=ROOT / "build/od25/finalbody/profile.json", size=opts.size,
                           timeout=2100, commit="27K8", mode="perf" if opts.mode == "perf" else "visual",
                           profile="rc", force_height=False, force_sun=False, warmup=80, frames=96,
                           paired=True, fx=False, repeats=1)
    def replay(*values):
        return [command for command in sequence(*values) if command != "developer 0"]

    runner.run(args, replay, (b"r_vfogReplaceBspBeams",), minimum_free=200 * 1024**2,
               prepare_home=prepare, engine_override=ROOT / "build/campaign19/sp/main/openjk_sp.x86_64.exe",
               seed_overrides=dict(r_vfogMix=1, r_lightSceneFogScaleEnable=1, r_bloom=1,
                                   r_depthPrepass=1, r_volumetricFog=2, r_mergeLeafSurfaces=1,
                                   r_volumetricFogFar=opts.far))
    if opts.save_reload or opts.reload_autosave:
        log = (args.output / "home/base/qconsole.log").read_text(errors="replace")
        if "Failed to open savegame" in log or "Can't find saves/coverage-" in log:
            raise RuntimeError("SP did not reload the requested save. See qconsole.log.")


if __name__ == "__main__":
    main()
