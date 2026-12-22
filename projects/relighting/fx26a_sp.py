"""Run the 26A paired captures using the isolated RC single-player inputs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import zipfile

import ctypes
from ctypes import wintypes

POSES = {
    "kor1": [(-3052.75, 2451.25, -2760, 0), (-480, -32, -3024, 0)],
    "kor2": [(3240, 3032, -2527.875, 0), (3240, 3132, -2528, 0),
             (14035.25, 1363.25, -3128, 270), (14483.25, -492.75, -3108.75, 90)],
}
CONTENT = ("assets0", "assets1", "assets2", "assets3", "improv_10_materials",
           "improv_11_materials", "improv_12_materials", "improv_13_materials", "improv_30_content")
WINDOW = {"r_hiddenWindow": 1, "r_offscreenPresent": 1, "r_fullscreen": 0}
BINARIES = ("openjk_sp.x86_64.exe", "rdsp-rend2_x86_64.dll", "jagamex86_64.dll")
UNSAFE_CFG = re.compile(r"(?im)^[^/\n]*\b(?:r_hiddenWindow|r_offscreenPresent|r_fullscreen|fs_homepath|fs_basepath|vid_restart)\b")


def sha256(path):
    with path.open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(4 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inputs(root, rooms, rooms18=False):
    assets = root / "build/campaign19/sp/install/base"
    archives = [assets / (name + ".pk3") for name in CONTENT]
    archives.append(root / "build/lighting-rc/improv_20_lightscene.pk3")
    if rooms:
        archives.append(root / "build/relighting/rooms19/zz_rooms19_korriban_fx.pk3")
    if rooms18:
        archives.append(root / "build/relighting/rooms18/zz_rooms18_korriban.pk3")
    for archive in archives:
        with zipfile.ZipFile(archive) as package:
            for name in package.namelist():
                lower = name.lower()
                if lower == "improv.cfg" or lower.startswith("mapcfg/") and lower.endswith(".cfg"):
                    if UNSAFE_CFG.search(package.read(name).decode(errors="replace")):
                        raise RuntimeError("hidden settings may be modified by " + name)
    return archives


def commands(timing, save, limit, mode, profile_first, profile_waits):
    yield "wait 10"
    for map_name, poses in POSES.items():
        yield from [f"echo FX26_LOAD_{map_name}", f"devmap {map_name}", "wait 100",
                    f"echo FX26_LOADED_{map_name}", "r_hiddenWindow", "r_offscreenPresent",
                    "r_fullscreen", "r_lightSceneFxGrid", "r_lightSceneGrid",
                    "r_removeLightsFromFx", "r_forwardPlus", "r_fxLightsMax", "r_autoExposure",
                    f"which maps/{map_name}.bsp", f"which maps/{map_name}.ent",
                    f"which maps/{map_name}.lightscene.json",
                    f"which maps/{map_name}/lighting/grid.bin", f"which maps/{map_name}/lighting/grid.sh1",
                    "which effects/env/small_fire.efx", "which effects/env/kor_fire_hall.efx",
                    "which effects/env/kor_fire_pair.efx", "which effects/env/kor_fire_vault.efx",
                    "which effects/env/kor_fire_row.efx", "r_lightSceneInfo", "r_vfogLightStats",
                    "wait 156", "cam_disable", "lock_disable", "exitview", "god", "notarget",
                    "noclip", "cg_draw2D 0", "cg_drawGun 0", "cg_thirdPerson 1",
                    "cg_thirdPersonRange 95", "cg_thirdPersonVertOffset -8",
                    f"r_fxLightsMax {limit}"]
        for i, (x, y, z, yaw) in enumerate(poses):
            label = f"{map_name}-{i}"
            yield from [f"setviewpos {x} {y} {z + 24} {yaw} 0", "wait 120"]
            if timing and i == (0 if profile_first else len(poses) - 1):
                yield from [f"echo FX26_TIMER_{label}", "r_particleProfile 2",
                            "developer 1", "r_particleTest profile-reset", "developer 0",
                            "r_speeds 100", f"wait {profile_waits}",
                            "r_speeds 0", "developer 1", "r_particleTest profile-dump", "developer 0",
                            "r_particleProfile 0",
                            "echo FX26_TIMER_END", f"echo FX26_CPU_{label}",
                            "r_lightSceneGridProfile 1", "com_speeds 1", f"wait {profile_waits}",
                            "com_speeds 0", "r_lightSceneInfo", "r_lightSceneGridProfile 0",
                            "echo FX26_CPU_END"]
            yield from [f"echo FX26_SHOT_{label}", "r_lightSceneGridTrace 1", "wait 4",
                        "r_lightSceneGridTrace 0", f"screenshot_tga {label}", "wait 4"]
            if (map_name == "kor1" and i == 1) or (map_name == "kor2" and i == 3):
                yield from ["cg_thirdPersonAngle 150", "wait 30", f"echo FX26_TURNED_{label}",
                            "r_lightSceneGridTrace 1", "wait 4", "r_lightSceneGridTrace 0",
                            f"screenshot_tga {label}-face",
                            "wait 4", "cg_thirdPersonAngle 0", "wait 30"]
        if mode:
            yield from [f"echo FX26_BUDGET_ZERO_{map_name}", "r_fxLightsMax 0",
                        "r_lightSceneGridTrace 1", "wait 4", "r_lightSceneGridTrace 0",
                        f"r_fxLightsMax {limit}", "wait 4"]
        yield from [f"echo FX26_MOTION_{map_name}", "r_lightSceneGridTrace 1",
                    "+forward", "wait 100", "-forward", "r_lightSceneGridTrace 0",
                    f"screenshot_tga {map_name}-motion", "wait 4"]
        if save and map_name == "kor2":
            yield from ["echo FX26_SAVE", "save fx26a", "wait 24", "load fx26a",
                        "wait 100", "r_lightSceneInfo", "r_lightSceneGridTrace 1",
                        "wait 2", "r_lightSceneGridTrace 0", "screenshot_tga kor2-save"]
    yield from ["echo FX26_COMPLETE", "quit"]


class ProcessMemory(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in
        ("peak", "rss", "quota_paged_peak", "quota_paged", "quota_nonpaged_peak",
         "quota_nonpaged", "pagefile", "pagefile_peak")
    ]


def poll_memory(process):
    mem = ProcessMemory()
    mem.cb = ctypes.sizeof(mem)
    query = ctypes.windll.psapi.GetProcessMemoryInfo
    query.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessMemory), wintypes.DWORD]
    if not query(int(process._handle), ctypes.byref(mem), mem.cb):
        return None
    return mem.rss, mem.peak


def run(root, build, out, rooms, rooms18, mode, timing, save, cache, limit,
        profile_first, profile_waits):
    if os.name != "nt":
        raise RuntimeError("the runner requires Windows hidden SP process controls")
    if shutil.disk_usage(root).free < 3 << 30:
        raise RuntimeError("less than 3 GiB free for isolated profiles, screenshots and cache")
    home = out / "home/base"
    base = out / "data/base"
    home.mkdir(parents=True)
    base.mkdir(parents=True)
    archives = inputs(root, rooms, rooms18)
    for archive in archives:
        os.link(archive, base / archive.name)

    old_sp = root / "build/campaign19/sp/main"
    for name in BINARIES:
        shutil.copy2(build / name, (home if name == BINARIES[2] else out) / name)
    shutil.copy2(old_sp / "SDL2.dll", out / "SDL2.dll")
    shutil.copy2(build / "rend2_glslc.exe", out / "rend2_glslc.exe")
    cache = cache or root / "build/lighting-rc/campaign/home/base/glslcache"
    if cache.is_dir():
        shutil.copytree(cache, home / "glslcache")
    exe = out / BINARIES[0]
    dll = out / BINARIES[1]
    if b"r_hiddenWindow" not in exe.read_bytes() or not all(
            v.encode() in dll.read_bytes() for v in (*WINDOW, "r_lightSceneFxGrid")):
        raise RuntimeError("hidden renderer or 26A cvar could not be verified")

    profile = json.loads((root / "build/od25/finalbody/profile.json").read_bytes())
    profile.update({
        **WINDOW, "r_lightSceneFxGrid": mode, "r_lightSceneGrid": 1,
        "r_lightSceneGridAuthoritative": 0, "r_lightSceneGridGuard": 0,
        "r_lightSceneDirectLayers": 0, "r_lightSceneObjectSunProjection": 0,
        "r_lightSceneObjectSpotPair": 0, "r_lightSceneFogOwner": 0, "r_shadowStats": 0,
        "r_autoExposure": 0, "r_gameplayAutoExposure": 0, "r_cameraMode": 1,
        "r_cameraISO": 100, "r_cameraAperture": 8, "r_cameraShutterSeconds": .016,
        "r_shaderProgramLazy": 1, "r_shaderCompileProcesses": 0,
        "r_shaderProgramCache": 1, "r_mode": -1, "r_customwidth": 640,
        "r_customheight": 360, "r_picmip": 2, "r_swapInterval": 0, "r_motionBlur": 0,
        "com_maxfps": 0 if timing else 125, "com_maxfpsUnfocused": 0 if timing else 125,
        "com_maxfpsMinimized": 0 if timing else 125, "in_mouse": 0, "in_nograb": 1,
        "con_notifytime": -1, "helpUsObi": 1, "fixedtime": 16,
    })
    for key in ("ShaderAnimation", "ShaderStages", "CompilerLights", "AdditiveLights",
                "PatchLights", "ModelLights", "BrushLights"):
        profile["r_volumetric" + key] = 1
    (out / "profile.json").write_text(json.dumps(profile, indent=2))
    (home / "openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k, v in profile.items()))
    (home / "autoexec_sp.cfg").write_text("\n".join(commands(timing, save, limit, mode, profile_first, profile_waits)) + "\n")
    options = {
        **WINDOW, "cl_renderer": "rdsp-rend2", "fs_basepath": base.parent,
        "fs_homepath": home.parent, "r_lightSceneFxGrid": mode, "s_initsound": 0,
        "logfile": 2, "com_bootlogo": 0, "r_mode": -1, "r_customwidth": 640,
        "r_customheight": 360, "r_shaderProgramLazy": 1,
        "r_shaderProgramCache": 1, "r_shaderCompileProcesses": 0,
    }
    args = [str(exe)]
    for key, value in options.items():
        args.extend(["+set", key, str(value)])
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,
                                     wShowWindow=subprocess.SW_HIDE)
    (out / "args.json").write_text(json.dumps(args, indent=2))
    start = time.monotonic()
    print(f"starting {out.name}", flush=True)
    with (out / "stdout.txt").open("w") as log, (out / "process.csv").open("w") as metrics:
        metrics.write("seconds,rss,peak_wset\n")
        process = subprocess.Popen(args, cwd=out, startupinfo=startup,
                                   creationflags=subprocess.CREATE_NO_WINDOW,
                                   stdout=log, stderr=subprocess.STDOUT)
        try:
            while process.poll() is None:
                if time.monotonic() - start > 900:
                    raise TimeoutError(out)
                mem = poll_memory(process)
                if mem:
                    metrics.write(f"{time.monotonic()-start:.3f},{mem[0]},{mem[1]}\n")
                    metrics.flush()
                time.sleep(.25)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    log = (home / "qconsole.log").read_text(errors="replace")
    if process.returncode or "FX26_COMPLETE" not in log:
        raise RuntimeError(f"incomplete launch {process.returncode}. See {home / 'qconsole.log'}")
    plain = re.sub(r"\^\d", "", log)
    for key, value in {**WINDOW, "r_lightSceneFxGrid": mode}.items():
        if plain.count(f'{key} = "{value}"') < len(POSES):
            raise RuntimeError(f"active value for {key} was not verified on both maps")
    print(f"completed {out.name} in {time.monotonic()-start:.1f}s", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    overlays = parser.add_mutually_exclusive_group()
    overlays.add_argument("--rooms", action="store_true")
    overlays.add_argument("--rooms18", action="store_true")
    parser.add_argument("--mode", type=int, choices=(0, 1, 2, 3), default=0)
    parser.add_argument("--limit", type=int, default=16)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--timing", action="store_true")
    parser.add_argument("--profile-first", action="store_true")
    parser.add_argument("--profile-waits", type=int, default=640)
    parser.add_argument("--save", action="store_true")
    parser.add_argument("--hash", action="store_true")
    args = parser.parse_args()
    root, build, out = (p.resolve() for p in (args.root, args.build, args.out))
    if args.hash:
        paths = inputs(root, args.rooms, args.rooms18) + [build / name for name in BINARIES + ("rend2_glslc.exe",)]
        print(json.dumps({str(p): sha256(p) for p in paths}, indent=2))
        return
    run(root, build, out, args.rooms, args.rooms18, args.mode, args.timing, args.save,
        args.cache.resolve() if args.cache else None, args.limit,
        args.profile_first, args.profile_waits)


if __name__ == "__main__":
    main()

