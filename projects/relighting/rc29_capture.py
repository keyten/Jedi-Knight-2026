"""Capture RC model-lighting evidence in isolated hidden Windows SP sessions."""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import zipfile


STARTS = ("t1_rail", "t2_dpred", "t3_bounty", "academy2", "t1_inter", "t1_surprise", "t2_wedge")
ASSETS = (
    "assets0.pk3", "assets1.pk3", "assets2.pk3", "assets3.pk3",
    "improv_10_materials.pk3", "improv_11_materials.pk3", "improv_12_materials.pk3",
    "improv_13_materials.pk3", "improv_30_content.pk3",
)
HIDDEN = {"r_hiddenWindow": 1, "r_offscreenPresent": 1, "r_fullscreen": 0}
MODES = {"beauty": 6, "sh": 1, "projected": 2, "fill": 3, "other_direct": 4, "specular": 5}


def digest(file):
    result = hashlib.sha256()
    with file.open("rb") as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--renderer", required=True, type=Path)
    parser.add_argument("--cache-from", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--rooms19", action="store_true")
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument("--starts-only", action="store_true")
    parser.add_argument("--fixed", action="store_true")
    parser.add_argument("--decompose", action="store_true")
    parser.add_argument("--projection", action="store_true")
    parser.add_argument("--edge-sweep", action="store_true")
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--maps", nargs="+", default=STARTS + ("kor1", "kor2", "t3_hevil"))
    args = parser.parse_args()

    repo, out = args.repo.resolve(), args.out.resolve()
    # The archives are hard links. Reserve space for renderer caches and
    # captures, then recheck before each fresh-map process.
    if os.name != "nt":
        raise SystemExit("Hidden Windows SP is required")
    if shutil.disk_usage(out.parent).free < 2 * 1024**3:
        raise SystemExit("Free space is below 2 GiB")
    source = repo / "build/campaign19/sp"
    rc = repo / "build/lighting-rc"
    fire = repo / "build/relighting/rooms19"
    exe = source / "main/openjk_sp.x86_64.exe"
    renderer = args.renderer.resolve()
    renderer_data = renderer.read_bytes()
    if b"r_hiddenWindow" not in exe.read_bytes() or not all(k.encode() in renderer_data for k in HIDDEN):
        raise SystemExit("Binary lacks hidden window or offscreen support")
    if args.decompose and b"r_lightSceneModelDebug" not in renderer_data:
        raise SystemExit("Renderer lacks model lighting decomposition")

    packages = [source / "install/base" / name for name in ASSETS]
    packages.append(rc / "improv_20_lightscene.pk3")
    if args.rooms19:
        packages.append(fire / "zz_rooms19_korriban_fx.pk3")
    for package in packages:
        with zipfile.ZipFile(package) as archive:
            for name in archive.namelist():
                if name.lower().endswith(".cfg") and (
                    name.lower().startswith("mapcfg/") or name.lower() in ("improv.cfg", "autoexec_sp.cfg")
                ):
                    if re.search(
                        rb"(?im)^\s*(?!//)[^\r\n]*\b(?:r_hiddenWindow|r_offscreenPresent|r_fullscreen|fs_homepath|fs_basepath|vid_restart)\b",
                        archive.read(name),
                    ):
                        raise SystemExit(f"Unsafe runtime setting in {package.name}/{name}")

    profile = json.loads((rc / "campaign/profile.json").read_text())
    profile.update(HIDDEN, r_shaderCompileProcesses=0, r_shaderProgramLazy=1,
                   r_shaderProgramCache=1, r_motionBlur=0, r_fxLights=1,
                   r_lightSceneDirectLayers=int(args.projection),
                   r_lightSceneObjectSunProjection=int(args.projection))
    if args.fixed:
        profile.update(r_cameraMode=1, r_autoExposure=0, r_gameplayAutoExposure=0,
                       r_cameraISO=100, r_cameraAperture=8, r_cameraShutterSeconds=.016)
    if args.decompose:
        profile.update(r_lightSceneModelDebug=6, r_volumetricFog=0, r_bloom=0,
                       r_ssgi=0, r_ssr=0, r_skinSSS=0)
    if args.profile:
        profile.update(r_customwidth=1920, r_customheight=1080,
                       com_maxfps=0, com_maxfpsMinimized=0, com_maxfpsUnfocused=0)

    poses = {
        "kor1": [("stairs", -3968, 1968, -2660, 90, 2.1),
                 ("aisle", -480, -32, -3024, 0, 0)],
        "kor2": [("entrance", 3240, 3032, -2527.875, 0, 0),
                 ("portal", 11584, 2672, -3064, 0, 0),
                 ("statue", 14483.25, -492.75, -3108.75, 0, 0)],
        "t3_hevil": [("edge0", 512, -704, -758, 0, 0), ("edge1", 512, 448, 1802, 0, 0)],
        "academy2": [("outside", -1530, -996, 696, 0, 0)],
    }
    with (fire / "braziers.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["map"] == "kor1" and 394 <= int(row["entity"]) <= 401:
                # Rooms19 review coordinates are eyes, while the other poses are model origins.
                poses["kor1"].append(("bowl" + row["entity"], float(row["viewX"]),
                                      float(row["viewY"]), float(row["viewZ"]) - 24,
                                      float(row["yaw"]), float(row["pitch"])))

    files = [*packages, exe, renderer, source / "main/SDL2.dll", source / "main/rend2_glslc.exe",
             source / "main/home/base/jagamex86_64.dll"]
    out.mkdir()
    (out / "inputs.json").write_text(json.dumps({
        "revision": args.revision,
        "sha256": {str(path): digest(path) for path in files},
        "profile": profile, "args": vars(args),
    }, default=str, indent=2))
    data = out / "data/base"
    data.mkdir(parents=True)
    for package in packages:
        os.link(package, data / package.name)
    os.link(exe, out / exe.name)
    shutil.copy2(renderer, out / "rdsp-rend2_x86_64.dll")
    os.link(source / "main/SDL2.dll", out / "SDL2.dll")
    os.link(source / "main/rend2_glslc.exe", out / "rend2_glslc.exe")

    for map_set in ((m,) for m in args.maps) if args.fresh else (tuple(args.maps),):
        if shutil.disk_usage(out).free < 2 * 1024**3:
            raise SystemExit("Free space dropped below 2 GiB")
        home = out / (map_set[0] if args.fresh else "sequence") / "base"
        home.mkdir(parents=True)
        cache = args.cache_from or rc / "campaign/home/base/glslcache"
        shutil.copytree(cache, home / "glslcache")
        os.link(source / "main/home/base/jagamex86_64.dll", home / "jagamex86_64.dll")
        (home / "openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k, v in profile.items()))
        profile_commands = [f"set {key} {value}" for key, value in profile.items()]
        lines = [*profile_commands, "set helpUsObi 1", "fixedtime 16", "wait 10"]
        shots = []

        def shot(label, mode="beauty"):
            index = len(shots) + 1
            shots.append({"id": index, "label": label, "mode": mode})
            if args.decompose:
                lines.extend((f"r_lightSceneModelDebug {MODES[mode]}", "wait 2"))
            lines.extend((f"echo RC29_SHOT {index} {label} {mode}", "r_cameraDebug 2"))
            if not args.profile:
                lines.append(f"r_cameraCaptureHDR {index}")
            if mode == "beauty":
                lines.append(f"screenshot_png {label}")
            lines.extend(("wait 4", "r_cameraDebug 0"))

        for m in map_set:
            lines.extend((f"echo RC29_MAP {m}", f"devmap {m}", "set helpUsObi 1",
                          "fixedtime 16", "wait 85", "fixedtime"))
            for resource in (f"maps/{m}.bsp", f"maps/{m}.ent", f"maps/{m}.lightscene.json",
                             f"maps/{m}/lighting/grid.bin", f"mapcfg/{m}.cfg"):
                lines.append(f"which {resource}")
            lines.extend((*HIDDEN, "r_lightSceneGrid", "r_lightSceneGridGuard", "r_lightSceneGridRefine",
                          "r_lightSceneObjectDirect", "r_lightSceneObjectSunProjection", "r_lightSceneDirectLayers",
                          "r_pbrPhysical", "r_dlightMode", "r_removeLightsFromFx", "r_fxLightsMax",
                          "r_cameraMode", "r_lightSceneInfo", "cg_draw2D 0", "cg_drawGun 0"))
            if not args.profile:
                lines.append("wait 32")
                shot(m + "-early")
                lines.append("wait 215")
                shot(m + "-settled")
            if args.starts_only or m not in poses:
                continue
            lines.extend(("cam_disable", "lock_disable", "exitview", "god", "notarget", "noclip",
                          "cg_thirdPerson 1", "cg_thirdPersonRange 100", "cg_thirdPersonVertOffset -14",
                          "cg_thirdPersonCameraDamp 1", "cg_thirdPersonTargetDamp 1",
                          "r_captureShaderTime 1000"))
            for tag, x, y, z, yaw, pitch in poses[m][:1] if args.profile else poses[m]:
                lines.extend((f"setviewpos {x} {y} {z + 24} {yaw} {pitch}", "wait 50"))
                for angle, side in ((0, "back"), (150, "face")):
                    lines.extend((f"cg_thirdPersonAngle {angle}", "wait 60"))
                    if args.profile:
                        for repeat, mode in enumerate((0, 1, 1, 0)):
                            lines.extend((f"r_fxFillLightFastSelect {mode}", "fx_freeze 0", "wait 35",
                                          f"echo RC29_TIMER {m}-{tag}-{side} {repeat} {mode}",
                                          "r_speeds 100", "com_speeds 1", "r_fxFillLightSelectStats 1",
                                          "wait 310", "r_speeds 0", "com_speeds 0",
                                          "r_fxFillLightSelectStats 0", "echo RC29_TIMER_END"))
                        continue
                    lines.extend((f"echo RC29_POSE {m} {tag} {side}", "r_lightSceneGridTrace 1",
                                  "wait 2", "r_lightSceneGridTrace 0"))
                    label = f"{m}-{tag}-{side}"
                    shot(label)
                    if args.decompose:
                        for mode in tuple(MODES)[1:]:
                            shot(label, mode)
                        lines.append("r_lightSceneModelDebug 6")
            if args.edge_sweep and m == "t3_hevil":
                # 09b documents the opening around Y=432..472. Repeat the
                # same walk with the full SH and with direct reconstruction.
                lines.extend(("cg_thirdPersonAngle 150", "cl_run 0"))
                for layer in (4, 1):
                    lines.extend((f"r_lightSceneDirectLayers {layer}", "setviewpos 512 432 1826 90 0", "wait 60"))
                    for point in range(7):
                        lines.extend((f"echo RC29_POSE {m} sweep-{layer}-{point}", "r_lightSceneGridTrace 1",
                                      "wait 2", "r_lightSceneGridTrace 0"))
                        shot(f"{m}-sweep-{layer}-{point}")
                        if point != 6:
                            lines.extend(("+forward", "wait 16", "-forward", "wait 8"))
                lines.extend((f"r_lightSceneDirectLayers {profile['r_lightSceneDirectLayers']}", "cl_run 1"))
            lines.extend(("cg_thirdPersonAngle 0", "r_captureShaderTime 0"))
        # Allow asynchronous screenshot readback to finish before quitting.
        lines.extend(("wait 32", "echo RC29_COMPLETE", "quit"))
        # Keep nested exec files short enough for the command buffer.
        program = []
        for idx in range(0, len(lines), 135):
            cfg = f"rc29_{idx:04d}.cfg"
            (home / cfg).write_text("\n".join(lines[idx:idx + 135]) + "\n")
            program.append("exec " + cfg)
        (home / "autoexec_sp.cfg").write_text("\n".join(program) + "\n")
        (home.parent / "shots.json").write_text(json.dumps(shots, indent=2))

        command = [str(out / exe.name)]
        for key, value in dict(HIDDEN, fs_basepath=data.parent, fs_homepath=home.parent,
                               cl_renderer="rdsp-rend2", s_initsound=0, com_bootlogo=0,
                               logfile=2, r_shaderCompileProcesses=0, r_shaderProgramLazy=1,
                               r_shaderProgramCache=1, r_mode=-1, r_customwidth=profile["r_customwidth"],
                               r_customheight=profile["r_customheight"]).items():
            command.extend(("+set", key, str(value)))
        (home.parent / "command.json").write_text(json.dumps(command, indent=2))
        startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
        with (home.parent / "stdout.txt").open("w") as log:
            subprocess.run(command, cwd=out, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW,
                           stdout=log, stderr=subprocess.STDOUT, timeout=1800, check=True)
        log = re.sub(r"\^[0-9]", "", (home / "qconsole.log").read_text(errors="replace"))
        if "RC29_COMPLETE" not in log or any(f"RC29_MAP {m}" not in log for m in map_set):
            raise RuntimeError(f"Run did not complete: {home}")
        for key, value in HIDDEN.items():
            states = re.findall(rf'Cvar {key} = "([^"]*)"', log)
            if len(states) != len(map_set) or any(state != str(value) for state in states):
                raise RuntimeError(f"Unexpected {key} after map load: {states}")
        for map_name in map_set:
            for resource in (f"maps/{map_name}.lightscene.json", f"maps/{map_name}/lighting/grid.bin"):
                receipt = re.search(rf'File "{re.escape(resource)}" found in "([^"]+)"', log)
                if not receipt or Path(receipt[1]).name != "improv_20_lightscene.pk3":
                    raise RuntimeError(f"RC package did not supply {resource}")
        print("Captured", ", ".join(map_set), flush=True)


if __name__ == "__main__":
    main()
