"""Replay the kor2 statue exposure and lighting controls in hidden Windows SP."""

import argparse
import lzma
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading

from projects.relighting.rc29_capture import ASSETS, HIDDEN, MODES, digest
from tools.rend2.audit_fog27a import verify_cfg


POSES = {
    "entrance": (3240, 3032, -2503.875),
    "portal": (11584, 2672, -3040),
    "statue": (14483.25, -492.75, -3084.75),
}
CONTROLS = {
    "rc": {},
    "layers": {"r_lightSceneModelDebug": 6},
    "rooms19": {},
    "no-fx": {"r_fxLights": 0},
    "26a": {"r_lightSceneFxGrid": 1},
    "26b": {"r_lightSceneLiveFxGrid": 1},
    "bsp": {"r_lightSceneGrid": 0},
    "exposure": {},
    "kor2-highlights": {"r_cameraHighlightRolloff": 1},
    "profile": {},
}


def settings(values):
    return [f'set {key} "{value}"' for key, value in values.items()]


def replay(case, map_name):
    lines = [f"devmap {map_name}", "wait 240", f"echo RC29B_MAP {map_name}"]
    for member in (f"maps/{map_name}.bsp", f"maps/{map_name}.ent",
                   f"maps/{map_name}.lightscene.json", f"maps/{map_name}/lighting/grid.bin",
                   f"mapcfg/{map_name}.cfg"):
        lines.append(f"which {member}")
    lines.extend((*HIDDEN, "r_lightSceneInfo", "cg_draw2D 0", "cg_drawGun 0"))
    post_map = {
        "r_lightSceneGrid", "r_lightSceneDirectLayers", "r_lightSceneObjectDirect",
        "r_lightSceneObjectSunProjection", "r_cameraMode", "r_cameraHighlightRolloff",
        "r_cameraAutoEVMin", "r_cameraAutoEVMax", "r_gameplayAutoExposure",
        "r_gameplayAutoExposureHeadroom", "r_autoExposure", "r_toneMapMode",
        "r_volumetricFog", "r_lightSceneFogOwner", "r_fxLights", "r_forwardPlus",
        "r_exposureCompensation", "r_lightSceneFxGrid", "r_lightSceneLiveFxGrid",
    }
    lines.extend(sorted(post_map))
    lines.extend(settings(CONTROLS[case]))
    if CONTROLS[case]:
        lines.append("echo RC29B_ACTIVE")
        lines.extend(sorted(CONTROLS[case]))
    shots = []

    def shot(label, hdr=False, png=True):
        index = len(shots) + 1
        shots.append({"label": label, "hdr": index if hdr else None, "png": png})
        lines.append(f"echo RC29B_SHOT {label}")
        if hdr:
            lines.append(f"r_cameraCaptureHDR {index}")
        if png:
            lines.append(f"screenshot_png {label}")
        lines.append("wait 4")

    def pose(name, angle):
        x, y, z = POSES[name]
        lines.extend((f"setviewpos {x} {y} {z} 0 0", f"cg_thirdPersonAngle {angle}",
                      "wait 110"))

    def trace(name):
        lines.extend((f"echo RC29B_GRID {name}", "r_lightSceneGridTrace 1", "wait 2",
                      "r_lightSceneGridTrace 0"))

    if map_name == "kor2":
        lines.extend(("cam_disable", "lock_disable", "exitview", "god", "notarget",
                      "noclip", "cg_thirdPerson 1", "cg_thirdPersonRange 100",
                      "cg_thirdPersonVertOffset -14", "cg_thirdPersonCameraDamp 1",
                      "cg_thirdPersonTargetDamp 1", "r_captureShaderTime 1000"))
    else:
        lines.extend(("cam_disable", "lock_disable", "exitview"))
    if map_name == "hoth2":
        lines.extend(("noclip", "cg_thirdPerson 0", "setviewpos 1728 -576 1040 135 5", "wait 120"))
    if case == "profile":
        lines.append("r_captureShaderTime -1")
        if map_name == "kor2":
            pose("statue", 150)
        for repeat, enabled in enumerate((0, 1, 1, 0, 1, 0, 0, 1)):
            lines.extend((f"r_cameraHighlightRolloff {enabled}", "wait 90",
                          f"echo RC29B_TIMER {repeat} {enabled}", "r_speeds 100",
                          "com_speeds 1", "wait 360", "r_speeds 0", "com_speeds 0",
                          "echo RC29B_TIMER_END"))
    elif case == "exposure":
        # Exposure history uses the scene clock. Keep it running for these comparisons.
        lines.extend(("r_captureShaderTime -1", "r_cameraDebug 2"))
        for name in ("entrance", "portal", "statue"):
            pose(name, 150)
            lines.extend(("r_cameraHighlightRolloff 0", "wait 12"))
            shot(f"{name}-auto-a", hdr=name == "statue")
            lines.extend(("r_cameraHighlightRolloff 1", "wait 8"))
            shot(f"{name}-auto-b", hdr=name == "statue")
            lines.extend(("r_cameraHighlightRolloff 0", "wait 8"))
            shot(f"{name}-auto-a2")
        for headroom in (2, 1):
            lines.extend((f"r_gameplayAutoExposureHeadroom {headroom}", "wait 140"))
            shot(f"statue-headroom-{headroom}")
        lines.extend(("r_gameplayAutoExposureHeadroom 3", "r_exposureCompensation -0.75",
                      "wait 32"))
        shot("statue-minus-ev")
        lines.append("r_exposureCompensation 0")
        for enabled in (0, 1):
            lines.extend((f"r_cameraHighlightRolloff {enabled}",
                          "setviewpos 14483.25 -492.75 -3084.75 180 8",
                          "cg_thirdPersonAngle 0", "wait 145"))
            shot(f"turn-{enabled}-before")
            lines.extend((f"echo RC29B_TURN {enabled}", "+left", "wait 42", "-left"))
            shot(f"turn-{enabled}-during")
            lines.append("wait 50")
            shot(f"turn-{enabled}-after")
    elif case == "layers":
        lines.extend(("r_cameraMode 1", "r_autoExposure 0", "r_gameplayAutoExposure 0",
                      "r_cameraISO 100", "r_cameraAperture 8",
                      "r_cameraShutterSeconds 0.016", "r_volumetricFog 0",
                      "r_bloom 0", "r_ssgi 0", "r_ssr 0", "r_skinSSS 0",
                      "r_cameraDebug 2"))
        for angle, side in ((0, "back"), (150, "face")):
            pose("statue", angle)
            trace(side)
            for name, index in MODES.items():
                lines.extend((f"r_lightSceneModelDebug {index}", "wait 4"))
                shot(f"statue-{side}-{name}", hdr=True, png=name == "beauty" or name == "sh")
            lines.append("r_lightSceneModelDebug 6")
    elif case == "rc":
        lines.append("r_cameraDebug 2")
        if map_name == "kor2":
            for name in ("entrance", "portal", "statue"):
                for angle, side in ((0, "back"), (150, "face")):
                    lines.append("r_cameraHighlightRolloff 0")
                    pose(name, angle)
                    if name == "statue":
                        trace(side)
                    shot(f"{name}-{side}-rc", hdr=name == "statue" and side == "face")
                    lines.extend(("r_cameraHighlightRolloff 1", "wait 3"))
                    shot(f"{name}-{side}-rolloff", hdr=name == "statue" and side == "face")
            lines.extend(("r_cameraHighlightRolloff 0", "r_captureShaderTime -1"))
            pose("entrance", 150)
            lines.extend(("wait 160", "echo RC29B_TRANSITION entrance-to-statue",
                          "setviewpos 14483.25 -492.75 -3084.75 0 0",
                          "cg_thirdPersonAngle 0", "wait 12"))
            shot("transition-back")
            lines.extend(("wait 25", "echo RC29B_TURN", "cg_thirdPersonAngle 150", "wait 1"))
            shot("turn-early")
            lines.append("wait 28")
            shot("turn-mid")
            lines.append("wait 110")
            shot("turn-settled")
            lines.extend(("r_cameraMode 1", "r_autoExposure 0", "r_gameplayAutoExposure 0",
                          "r_cameraISO 100", "r_cameraAperture 8",
                          "r_cameraShutterSeconds 0.016", "wait 18"))
            shot("statue-face-fixed", hdr=True)
        else:
            lines.append("wait 160")
            shot("snow-rc")
            lines.extend(("r_cameraHighlightRolloff 1", "wait 3"))
            shot("snow-rolloff")
    else:
        if case == "kor2-highlights":
            lines.append("r_captureShaderTime -1")
        lines.append("r_cameraDebug 2")
        for name in ("entrance", "portal", "statue"):
            pose(name, 150)
            if case == "26b":
                lines.append("r_lightSceneLiveFxGridTrace 1")
            trace(name)
            lines.extend(("r_lightSceneLiveFxGridTrace 0", "r_lightSceneInfo"))
            shot(f"{name}-face-{case}", hdr=name == "statue")
    lines.extend(("r_cameraDebug 0", "wait 24", "echo RC29B_COMPLETE", "quit"))
    return lines, shots


def sample_gpu(path, stop, startup):
    query = ["nvidia-smi", "--query-gpu=timestamp,name,driver_version,pstate,clocks.gr,"
             "temperature.gpu,utilization.gpu", "--format=csv,noheader,nounits"]
    with path.open("wb") as log:
        log.write(b"timestamp,name,driver,pstate,clock_mhz,temp_c,gpu_pct\n")
        log.flush()
        while not stop.is_set():
            subprocess.run(query, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW,
                           stdout=log, stderr=subprocess.DEVNULL, check=False)
            log.flush()
            stop.wait(.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="Source of the existing RC archives and SP binaries")
    parser.add_argument("out", type=Path, help="New run directory on the same volume")
    parser.add_argument("case", choices=CONTROLS)
    parser.add_argument("--renderer", type=Path, required=True)
    parser.add_argument("--sp-release", type=Path, help="Compatible SP executable and home/base game DLL")
    parser.add_argument("--revision", required=True)
    parser.add_argument("--map", choices=("kor2", "hoth2"), default="kor2")
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--size", nargs=2, type=int, default=(640, 360))
    args = parser.parse_args()
    if args.map != "kor2" and args.case not in ("rc", "profile"):
        parser.error("hoth2 supports the snow control and its profile")
    root, out, renderer = (path.resolve() for path in (args.repo, args.out, args.renderer))
    source = root / "build/campaign19/sp"
    release = args.sp_release.resolve() if args.sp_release else source / "main"
    exe = release / "openjk_sp.x86_64.exe"
    game = release / "home/base/jagamex86_64.dll"
    binaries = [exe, renderer, game, release / "SDL2.dll", release / "rend2_glslc.exe"]
    rc = root / "build/lighting-rc"
    profile = rc / "campaign/profile.json"
    packages = [source / "install/base" / name for name in ASSETS]
    packages.append(rc / "improv_20_lightscene.pk3")
    if args.case == "rooms19":
        packages.append(root / "build/relighting/rooms19/zz_rooms19_korriban_fx.pk3")
    renderer_bytes = renderer.read_bytes()
    if os.name != "nt" or b"r_hiddenWindow" not in exe.read_bytes() or not all(
            key.encode() in renderer_bytes for key in HIDDEN):
        raise RuntimeError("Hidden Windows SP and offscreen present are required")
    verify_cfg(packages)
    reserve = {"layers": 49, "exposure": 24, "profile": 18}.get(args.case, 18)
    if not args.cache:
        reserve -= 11
    if args.map == "hoth2" and args.case == "rc" and not args.cache:
        reserve = 4
    if shutil.disk_usage(out.parent).free < reserve * 1024**2:
        raise RuntimeError(f"Need {reserve} MiB for this replay")
    out.mkdir()
    home, base = out / "home/base", out / "data/base"
    home.mkdir(parents=True)
    base.mkdir(parents=True)
    for src in packages + binaries:
        dst = base if src in packages else home if src == game else out
        os.link(src, dst / ("rdsp-rend2_x86_64.dll" if src == renderer else src.name))
    flags = dict(HIDDEN, cl_renderer="rdsp-rend2", fs_basepath=base.parent,
                 fs_homepath=home.parent, s_initsound=0, com_bootlogo=0,
                 logfile=1 if args.case == "profile" else 2,
                 fs_cdpath="", fs_game="", fs_basegame="", fs_dirbeforepak=0,
                 r_mode=-1, r_customwidth=args.size[0], r_customheight=args.size[1])
    seed = json.loads(profile.read_text(encoding="utf-8-sig"))
    seed.update(HIDDEN, r_mode=-1, r_customwidth=args.size[0], r_customheight=args.size[1],
                r_shaderCompileProcesses=0, r_shaderProgramLazy=1, r_shaderProgramCache=int(bool(args.cache)),
                r_shaderProgramCacheMaxMB=16, r_lightSceneGridGuard=0, r_motionBlur=0,
                r_fxLights=1, r_cameraHighlightRolloff=0, r_lightSceneFxGrid=0,
                r_lightSceneLiveFxGrid=0, r_cameraDebug=0, r_lightSceneModelDebug=0,
                com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0)
    # The kor2 correction is applied only after this isolated SP loads kor2.
    if args.case != "kor2-highlights":
        seed.update(CONTROLS[args.case])
    if args.cache:
        cache = home / "glslcache"
        cache.mkdir()
        shutil.copyfile(args.cache, cache / "rend2_sp.bin")
    (home / "openjk_sp.cfg").write_text("\n".join(settings(seed)) + "\n", encoding="ascii")
    lines, shots = replay(args.case, args.map)
    lines = [*settings(seed), "helpUsObi 1", "fixedtime 16", "wait 12", *lines]
    scripts = []
    for offset in range(0, len(lines), 110):
        name = f"rc29b_{offset:04d}.cfg"
        (home / name).write_text("\n".join(lines[offset:offset + 110]) + "\n", encoding="ascii")
        scripts.append(f"exec {name}")
    (home / "autoexec_sp.cfg").write_text("\n".join(scripts) + "\n", encoding="ascii")
    command = [str(out / exe.name)]
    for key, value in flags.items():
        command.extend(("+set", key, str(value)))
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,
                                     wShowWindow=subprocess.SW_HIDE)
    inputs = [*packages, *binaries, profile]
    if args.cache:
        inputs.append(args.cache)
    manifest = dict(revision=args.revision, command=command, seed=seed, shots=shots,
                    case=args.case, map=args.map, sha256={str(p): digest(p) for p in inputs},
                    SW_HIDE=startup.wShowWindow, CREATE_NO_WINDOW=subprocess.CREATE_NO_WINDOW)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    monitor = None
    stop_monitor = threading.Event()
    if args.case == "profile" and shutil.which("nvidia-smi"):
        monitor = threading.Thread(target=sample_gpu, args=(out / "gpu.csv", stop_monitor, startup))
        monitor.start()
    try:
        subprocess.run(command, cwd=out, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW,
                       stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, timeout=600, check=True)
    finally:
        if monitor is not None:
            stop_monitor.set()
            monitor.join()
        # GLSL caches belong only to this isolated home and can be regenerated.
        for name in ("rend2_sp.bin", "rend2_sp_used.txt"):
            (home / "glslcache" / name).unlink(missing_ok=True)
    log = re.sub(r"\^[0-9]", "", (home / "qconsole.log").read_text(errors="replace"))
    map_log = log.split(f"RC29B_MAP {args.map}", 1)[-1]
    if "RC29B_COMPLETE" not in log or "offscreen present buffer: on" not in log.lower():
        raise RuntimeError(f"Incomplete hidden replay: {out}")
    for key, value in HIDDEN.items():
        if f'Cvar {key} = "{value}"' not in map_log:
            raise RuntimeError(f"Unexpected {key} after map load: {out}")
    if CONTROLS[args.case]:
        if "RC29B_ACTIVE" not in map_log:
            raise RuntimeError(f"Control settings were not recorded: {out}")
        active = map_log.split("RC29B_ACTIVE", 1)[1]
        for key, value in CONTROLS[args.case].items():
            if f'Cvar {key} = "{value}"' not in active:
                raise RuntimeError(f"Unexpected control setting {key}: {out}")
    for member in (f"maps/{args.map}.lightscene.json", f"maps/{args.map}/lighting/grid.bin"):
        receipt = re.search(rf'File "{re.escape(member)}" found in "([^"]+)"', map_log)
        if not receipt or Path(receipt[1]).name != "improv_20_lightscene.pk3":
            raise RuntimeError(f"RC did not supply {member}: {out}")
    if re.search(r"GLSL.*(?:compile|link) (?:error|failed)|ERROR: [0-9]+:[0-9]+:", log, re.I):
        raise RuntimeError(f"Shader failure: {out}")
    screens = home / "screenshots"
    for shot in shots:
        if shot["png"] and not (screens / f'{shot["label"]}.png').is_file():
            raise RuntimeError(f'Missing screenshot {shot["label"]}: {out}')
        if shot["hdr"]:
            pfm = screens / f'exposure-{shot["hdr"]:06d}.pfm'
            with pfm.open("rb") as original, lzma.open(pfm.with_suffix(".pfm.xz"), "wb", preset=3) as zipped:
                shutil.copyfileobj(original, zipped)
            pfm.unlink()
    print(out, flush=True)


if __name__ == "__main__":
    main()
