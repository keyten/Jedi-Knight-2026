"""Isolated Win32 SP verification for LightScene live FillLight."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import time
import zipfile

from fx26a_sp import BINARIES, WINDOW, inputs, poll_memory, sha256


# Eye position and source anchors. The first two lights are behind the
# initial camera. Move the third through their combined support.
SCENES = {
    "kor1": ((-480, -32, -3000), (-614, -58, -3008), (-602, 38, -3004),
             (-568, -10, -3001), (-360, -10, -3001), (-520, -44, -3001)),
    "kor2": ((3240, 3132, -2504), (3104, 3096, -2510), (3120, 3194, -2510),
             (3108, 3160, -2506), (3356, 3160, -2506), (3210, 3110, -2510)),
}
PACK = "zz_fx26b_fixture.pk3"
# IcarusImplementation.h and BlockStream.cpp. These are ordinary scripts
# compiled into the game's little-endian IBI 1.57 block-stream format.
TK_STRING, TK_FLOAT, TK_VECTOR = 4, 6, 14
ID_MOVE, ID_USE, ID_REMOVE = 21, 30, 34


def member(kind, payload):
    return struct.pack("<ii", kind, len(payload)) + payload


def number(value):
    return member(TK_FLOAT, struct.pack("<f", value))


def vector(xyz):
    return member(TK_VECTOR, struct.pack("<f", TK_VECTOR)), *(number(x) for x in xyz)


def name(value):
    return member(TK_STRING, value.encode("ascii") + b"\0")


def block(opcode, *members):
    return struct.pack("<iiB", opcode, len(members), 0) + b"".join(members)


def script(*blocks):
    return b"IBI\0" + struct.pack("<f", 1.57) + b"".join(blocks)


def entity_text(archives, map_name):
    bsp = None
    for archive in archives:
        with zipfile.ZipFile(archive) as z:
            for ext in ("bsp", "ent"):
                member_name = f"maps/{map_name}.{ext}"
                try:
                    data = z.read(member_name)
                except KeyError:
                    continue
                if ext == "ent":
                    return data.rstrip(b"\0")
                bsp = data
    if bsp is None or bsp[:4] not in (b"RBSP", b"IBSP"):
        raise ValueError(map_name)
    start, count = struct.unpack_from("<ii", bsp, 8)
    if start < 8 or count <= 0 or start + count > len(bsp):
        raise ValueError("invalid entity lump")
    return bsp[start:start + count].rstrip(b"\0")


def fixture(path, archives, maps):
    effects = {
        "ember": (290, 218, "1 .32 .12"),
        "azure": (290, 214, ".12 .38 1"),
        "moving": (250, 164, ".32 1 .38"),
        "flash": (28, 145, "1 .64 .20"),
    }
    with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as z:
        def add(filename, data):
            z.writestr(zipfile.ZipInfo(filename, (1980, 1, 1, 0, 0, 0)), data,
                       compress_type=zipfile.ZIP_DEFLATED)

        for key, (life, radius, color) in effects.items():
            add(f"effects/fx26b/{key}.efx",
                       f"FillLight\n{{\n life {life}\n shadows 1\n origin 0 0 0\n"
                       f" spawnFlags cheapOrgCalc\n size\n {{\n start {radius}\n }}\n"
                       f" rgb\n {{\n start {color}\n }}\n}}\n")
        for key in effects:
            add(f"scripts/fx26b/use_{key}.ibi", script(block(ID_USE, name("fx26b_" + key))))
        add("scripts/fx26b/remove_moving.ibi", script(block(ID_REMOVE, name("fx26b_moving"))))
        for m in maps:
            _, ember, azure, moving, goal, flash = SCENES[m]
            entries = []
            for key, pos in zip(effects, (ember, azure, moving, flash)):
                target = "fx26b_" + key
                entries.append({"classname": "fx_runner", "targetname": target,
                                "script_targetname": target, "fxFile": "fx26b/" + key,
                                "origin": " ".join(map(str, pos)), "delay": "100",
                                "spawnflags": "2" if key == "flash" else "1"})
            added = "".join("{\n" + "".join(f'"{k}" "{v}"\n' for k, v in ent.items()) + "}\n"
                            for ent in entries)
            add(f"maps/{m}.ent", entity_text(archives, m) + b"\n" + added.encode("ascii"))
            add(f"scripts/fx26b/{m}_move.ibi", script(block(ID_MOVE, *vector(goal), number(1600))))


def stamp(label, capture=True):
    yield f"echo LIVE26_{label}"
    yield "r_lightSceneGridTrace 1"
    yield "wait 4"
    yield "r_lightSceneGridTrace 0"
    if capture:
        yield f"screenshot_tga {label}"
        yield "wait 4"


def profile_block(label, flash=False, gpu=True):
    timer = "GPU" if gpu else "CPU"
    yield f"echo LIVE26_{timer}_{label}"
    if gpu:
        yield from ("developer 1", "r_particleProfile 2", "r_particleTest profile-reset",
                    "developer 0", "r_speeds 100")
    else:
        yield "com_speeds 1"
    if flash:
        for _ in range(32):
            yield "runscript fx26b/use_flash"
            yield "wait 20"
    else:
        yield "wait 640"
    if gpu:
        yield from ("r_speeds 0", "developer 1", "r_particleTest profile-dump",
                    "developer 0", "r_particleProfile 0")
    else:
        yield "com_speeds 0"
    yield f"echo LIVE26_{timer}_END"


def commands(maps, mode, budget, timing, stock):
    yield "wait 10"
    for m in maps:
        yield f"echo LIVE26_LOAD_{m}"
        yield f"devmap {m}"
        yield "wait 200"
        yield f"echo LIVE26_LOADED_{m}"
        yield from ("r_hiddenWindow", "r_offscreenPresent", "r_fullscreen", "r_lightSceneLiveFxGrid",
                    "r_lightSceneFxGrid", "r_lightSceneGrid", "r_pbrPhysical",
                    "r_removeLightsFromFx", "r_forwardPlus", "r_fxLights", "r_fxLightsMax",
                    "r_autoExposure", "r_lightSceneInfo", "r_vfogLightStats")
        for resource in (f"maps/{m}.bsp", f"maps/{m}.ent", f"maps/{m}.lightscene.json",
                         f"maps/{m}/lighting/grid.bin", f"maps/{m}/lighting/grid.sh1",
                         "effects/fx26b/ember.efx", "scripts/fx26b/use_ember.ibi"):
            yield f"which {resource}"
        yield from ("cam_disable", "lock_disable", "exitview", "god", "notarget", "noclip",
                    "cg_draw2D 0", "cg_drawGun 0", "cg_thirdPerson 1", "cg_thirdPersonRange 95",
                    "cg_thirdPersonVertOffset -8", "r_fxLightsMax 16",
                    f"r_lightSceneLiveFxGridBudget {budget}")
        eye = SCENES[m][0]
        yield "setviewpos " + " ".join(map(str, eye)) + " 0 0"
        yield "wait 126"
        yield from stamp(m + "-before")
        if stock:
            continue
        yield "r_lightSceneLiveFxGridTrace 1"
        yield f"echo LIVE26_SWITCH_ON_{m}"
        yield "runscript fx26b/use_ember"
        yield "wait 44"
        yield from stamp(m + "-fixed")
        yield "cg_thirdPersonAngle 150"
        yield "wait 30"
        yield from stamp(m + "-turned")
        yield "cg_thirdPersonAngle 0"
        yield "wait 30"
        yield "runscript fx26b/use_azure"
        yield "wait 40"
        yield from stamp(m + "-overlap")
        yield "r_fxLightsMax 0"
        yield "wait 4"
        yield from stamp(m + "-budget-zero")
        yield "r_fxLightsMax 16"
        yield "runscript fx26b/use_moving"
        yield "wait 24"
        yield f"echo LIVE26_MOVING_{m}"
        yield f"runscript fx26b_moving fx26b/{m}_move"
        yield "r_lightSceneGridTrace 1"
        yield "wait 90"
        yield "r_lightSceneGridTrace 0"
        yield from stamp(m + "-moving")
        yield "runscript fx26b/remove_moving"
        yield "wait 36"
        yield from stamp(m + "-removed")
        yield "runscript fx26b/use_ember"
        yield "runscript fx26b/use_azure"
        yield "wait 44"
        yield from stamp(m + "-off")
        yield f"echo LIVE26_FLASH_{m}"
        yield "r_lightSceneGridTrace 1"
        yield "runscript fx26b/use_flash"
        yield "wait 16"
        yield "r_lightSceneGridTrace 0"
        yield from stamp(m + "-after-flash")
        yield "r_lightSceneLiveFxGridBudget 0"
        yield f"echo LIVE26_BUILD_LIMIT_{m}"
        yield "runscript fx26b/use_ember"
        yield "wait 30"
        yield from stamp(m + "-build-limit")
        yield f"r_lightSceneLiveFxGridBudget {budget}"
        yield "wait 24"
        yield from stamp(m + "-recovered")
        # Hold actual player movement so receiver samples cross a grid boundary.
        if m == "kor1":
            yield f"echo LIVE26_WALK_{m}"
            yield from ("r_lightSceneGridTrace 1", "+forward", "wait 90", "-forward", "r_lightSceneGridTrace 0")
            yield "setviewpos " + " ".join(map(str, eye)) + " 0 0"
        yield "r_lightSceneLiveFxGridTrace 0"
        if timing:
            yield "wait 96"
            yield "r_lightSceneInfo"
            yield from profile_block(m + "-fire")
            yield from profile_block(m + "-fire", gpu=False)
            yield "r_lightSceneInfo"
            yield "runscript fx26b/use_ember"
            yield "wait 96"
            yield "r_lightSceneInfo"
            yield from profile_block(m + "-flash", flash=True)
            yield "wait 36"
            yield from profile_block(m + "-flash", flash=True, gpu=False)
            yield "r_lightSceneInfo"
        yield f"echo LIVE26_FINISHED_{m}"
    yield "echo LIVE26_COMPLETE"
    yield "quit"


def run(root, build, out, maps, mode, budget, timing, cache, stock):
    if os.name != "nt":
        raise RuntimeError("requires Windows hidden process controls")
    cache_bytes = sum(p.stat().st_size for p in cache.rglob("*") if p.is_file()) if cache else 0
    binary_bytes = sum((build / file).stat().st_size for file in BINARIES + ("rend2_glslc.exe",))
    # PK3 input uses hard links. Budget copies, TGA captures, logs and
    # temporary files separately for each sequential run.
    required = (96 << 20) + binary_bytes + cache_bytes + len(maps) * (24 << 20)
    free = shutil.disk_usage(root).free
    if free < required:
        raise RuntimeError(f"isolated profile needs {required >> 20} MiB; {free >> 20} MiB free")
    home, base = out / "home/base", out / "data/base"
    home.mkdir(parents=True)
    base.mkdir(parents=True)
    archives = inputs(root, False)
    for archive in archives:
        os.link(archive, base / archive.name)
    if not stock:
        fixture(base / PACK, archives, maps)
        (out / "fixture.sha256").write_text(sha256(base / PACK) + "\n")

    for filename in BINARIES + ("rend2_glslc.exe",):
        shutil.copy2(build / filename, (home if filename == BINARIES[2] else out) / filename)
    shutil.copy2(root / "build/campaign19/sp/main/SDL2.dll", out / "SDL2.dll")
    if cache and cache.is_dir():
        shutil.copytree(cache, home / "glslcache")
    exe = out / BINARIES[0]
    renderer = out / BINARIES[1]
    if b"r_hiddenWindow" not in exe.read_bytes() or not all(
            value.encode() in renderer.read_bytes() for value in (*WINDOW, "r_lightSceneLiveFxGrid")):
        raise RuntimeError("hidden SP, offscreen renderer or live FX cvar is unavailable")

    profile = json.loads((root / "build/od25/finalbody/profile.json").read_bytes())
    profile.update({**WINDOW, "r_lightSceneLiveFxGrid": mode, "r_lightSceneFxGrid": 0,
                    "r_lightSceneGrid": 1, "r_lightSceneGridGuard": 0,
                    "r_lightSceneGridAuthoritative": 0, "r_lightSceneObjectSpotPair": 0,
                    "r_lightSceneDirectLayers": 0, "r_lightSceneObjectSunProjection": 0,
                    "r_lightSceneFogOwner": 0, "r_shadowStats": 0, "r_autoExposure": 0,
                    "r_gameplayAutoExposure": 0, "r_cameraMode": 1, "r_cameraISO": 100,
                    "r_cameraAperture": 8, "r_cameraShutterSeconds": .016, "r_motionBlur": 0,
                    "r_shaderProgramLazy": 1, "r_shaderProgramCache": 1,
                    "r_shaderCompileProcesses": 0, "r_mode": -1, "r_customwidth": 640,
                    "r_customheight": 360, "r_picmip": 2, "r_swapInterval": 0,
                    "com_maxfps": 0 if timing else 125, "com_maxfpsUnfocused": 0 if timing else 125,
                    "com_maxfpsMinimized": 0 if timing else 125, "in_mouse": 0, "in_nograb": 1,
                    "con_notifytime": -1, "helpUsObi": 1, "fixedtime": 16})
    for key in ("ShaderAnimation", "ShaderStages", "CompilerLights", "AdditiveLights",
                "PatchLights", "ModelLights", "BrushLights"):
        profile["r_volumetric" + key] = 1
    (out / "profile.json").write_text(json.dumps(profile, indent=2))
    (home / "openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k,v in profile.items()))
    (home / "autoexec_sp.cfg").write_text("\n".join(commands(maps, mode, budget, timing, stock))+"\n")
    args = [str(exe)]
    options = {**WINDOW, "cl_renderer": "rdsp-rend2", "fs_homepath": home.parent,
               "fs_basepath": base.parent, "r_lightSceneLiveFxGrid": mode, "s_initsound": 0,
               "com_bootlogo": 0, "logfile": 2, "r_mode": -1, "r_customwidth": 640,
               "r_customheight": 360, "r_shaderProgramLazy": 1, "r_shaderProgramCache": 1,
               "r_shaderCompileProcesses": 0}
    for key, value in options.items():
        args.extend(["+set", key, str(value)])
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    (out / "args.json").write_text(json.dumps(args, indent=2))
    start = time.monotonic()
    print("starting", out.name, flush=True)
    with (out / "stdout.txt").open("w") as stdout, (out / "process.csv").open("w") as metrics:
        metrics.write("seconds,rss,peak_wset\n")
        process = subprocess.Popen(args, cwd=out, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW,
                                   stdout=stdout, stderr=subprocess.STDOUT)
        try:
            while process.poll() is None:
                if time.monotonic()-start > 900:
                    raise TimeoutError(out)
                if shutil.disk_usage(root).free < 56 << 20:
                    raise RuntimeError("disk filled during the isolated profile")
                mem = poll_memory(process)
                if mem:
                    metrics.write(f"{time.monotonic()-start:.3f},{mem[0]},{mem[1]}\n")
                    metrics.flush()
                time.sleep(.25)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    console = re.sub(r"\^\d", "", (home / "qconsole.log").read_text(errors="replace"))
    if process.returncode or "LIVE26_COMPLETE" not in console:
        raise RuntimeError(f"hidden SP exited {process.returncode}, see {home / 'qconsole.log'}")
    for key, value in {**WINDOW, "r_lightSceneLiveFxGrid": mode}.items():
        if console.count(f'{key} = "{value}"') < len(maps):
            raise RuntimeError(f"{key} was not verified on each map")
    resolved = dict(re.findall(r'File "([^"]+)" found in "([^"]+)"', console))
    for m in maps:
        expected = {
            f"maps/{m}.bsp": "assets0.pk3",
            f"maps/{m}.lightscene.json": "improv_20_lightscene.pk3",
            f"maps/{m}/lighting/grid.bin": "improv_20_lightscene.pk3",
            f"maps/{m}/lighting/grid.sh1": "improv_20_lightscene.pk3",
        }
        if not stock:
            expected.update({f"maps/{m}.ent": PACK, "effects/fx26b/ember.efx": PACK,
                             "scripts/fx26b/use_ember.ibi": PACK})
        for resource, archive in expected.items():
            if Path(resolved.get(resource, "")).name != archive:
                raise RuntimeError(f"unexpected VFS source for {resource}: {resolved.get(resource)}")
    print("completed", out.name, f"in {time.monotonic()-start:.1f}s", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--maps", nargs="+", choices=tuple(SCENES), default=list(SCENES))
    parser.add_argument("--mode", type=int, choices=(0, 1, 2), default=0)
    parser.add_argument("--budget", type=int, default=8192)
    parser.add_argument("--timing", action="store_true")
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--stock", action="store_true")
    parser.add_argument("--hash", action="store_true")
    a = parser.parse_args()
    root, build = a.root.resolve(), a.build.resolve()
    if a.hash:
        paths = inputs(root, False) + [build / name for name in BINARIES + ("rend2_glslc.exe",)]
        paths.append(root / "build/campaign19/sp/main/SDL2.dll")
        print(json.dumps({str(p): sha256(p) for p in paths}, indent=2))
        return
    run(root, build, a.out.resolve(), a.maps, a.mode, a.budget, a.timing,
        a.cache.resolve() if a.cache else None, a.stock)


if __name__ == "__main__":
    main()
