"""Replay lighting routes in isolated hidden Windows single player."""

import argparse
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

from rc29_capture import ASSETS, HIDDEN, digest


VISUAL_CASES = ("auto", "fixed", "shadow", "lboff", "odoff")


# Coordinates here are lighting origins. setviewpos takes the eye position.
# Movement segments use held input and ordinary player collision.
ROUTES = {
    "hevil-upper": ("t3_hevil", (512, 432, 1802, 90), (("forward", 48), ("back", 48))),
    "hevil-lower": ("t3_hevil", (512, -704, -758, 270), (("moveright", 35), ("moveleft", 70))),
    "rail": ("t1_rail", (1059.28, -220.24, 336, 0), (("moveleft", 75), ("moveright", 100))),
    "hoth": ("hoth3", (9619.25, -620.75, -159.875, 0), (("moveright", 70), ("moveleft", 100))),
    "dpred": ("t2_dpred", (3603.25, -2412.75, -73.5625, 0), (("forward", 70), ("back", 140))),
    "kor2-entrance": ("kor2", (3240, 3032, -2527.875, 0), (("forward", 1250),)),
    "kor2-portal": ("kor2", (10980, 2648, -2820, 0), (("forward", 950),)),
    "kor2-full": ("kor2", (3240, 3032, -2527.875, 0), ()),
    "kor1": ("kor1", (-850, -32, -3024, 0), (("forward", 1050),)),
    "taspir": ("taspir1", (-1456, 1960, 1304, 270), (("forward", 650),)),
}
SAFE_SETTINGS = re.compile(
    rb"(?im)^\s*(?!//)[^\r\n]*\b(?:r_hiddenWindow|r_offscreenPresent|r_fullscreen|fs_homepath|fs_basepath|vid_restart)\b"
)


def check_receipts(log, map_name, base):
    for name, value in HIDDEN.items():
        states = re.findall(rf'Cvar {name} = "([^"]*)"([^\n]*)', log)
        if len(states) != 1 or states[0][0] != str(value) or 'latched =' in states[0][1]:
            raise RuntimeError(f"Unexpected {name} after map load")
    if "offscreen present buffer: on" not in log or "RC30_COMPLETE" not in log:
        raise RuntimeError("SP did not complete with offscreen present enabled")
    for suffix in (".bsp", ".ent", ".lightscene.json", "/lighting/grid.bin"):
        resource = f"maps/{map_name}{suffix}"
        receipt = re.search(rf'File "{re.escape(resource)}" found in "([^"]+)"', log)
        if suffix == ".ent" and not receipt and f'File not found: "{resource}"' in log:
            continue  # This map uses the entities embedded in its checked BSP.
        if not receipt:
            raise RuntimeError(f"Missing receipt for {resource}")
        package = Path(receipt[1])
        if package.parent.resolve() != base.resolve() or package.name not in (*ASSETS, "improv_20_lightscene.pk3"):
            raise RuntimeError(f"Unexpected archive for {resource}: {package}")
        if suffix in (".lightscene.json", "/lighting/grid.bin") and package.name != "improv_20_lightscene.pk3":
            raise RuntimeError(f"RC package did not supply {resource}")


def commands(route, case):
    map_name, (x, y, z, yaw), segments = ROUTES[route]
    lines = ["set helpUsObi 1", "fixedtime 16", "wait 10", f"devmap {map_name}",
             "wait 270", "set helpUsObi 1", "fixedtime 16", "fixedtime", *HIDDEN, "fs_homepath", "fs_basepath",
             *(f"which maps/{map_name}{path}" for path in (".bsp", ".ent", ".lightscene.json", "/lighting/grid.bin")),
             f"which mapcfg/{map_name}.cfg", "r_lightSceneGrid", "r_lightSceneGridRefine",
             "r_lightSceneObjectDirect", "r_lightSceneGridAuthoritative", "r_cameraMode", "r_lightSceneInfo",
             "cam_disable", "lock_disable", "exitview", "god", "notarget", "cg_draw2D 0",
             "cg_thirdPerson 1", "cg_thirdPersonRange 90", "cg_thirdPersonVertOffset -12",
             "cg_thirdPersonCameraDamp 1", "cg_thirdPersonTargetDamp 1", "cg_thirdPersonAngle 0",
             "d_npcfreeze 1", "cl_run 0", "noclip", f"setviewpos {x} {y} {z + 58} {yaw} 0",
             "wait 4", "noclip", "wait 90", "viewpos"]

    shot_number = 0

    def capture(duration, interval=1):
        nonlocal shot_number
        for offset in range(0, duration, interval):
            name = f"motion-{shot_number:04d}"
            lines.extend((f"echo RC30_SHOT {name}", f"screenshot {name}",
                          f"wait {min(interval, duration-offset)}"))
            shot_number += 1

    if case == "pilot":
        lines += ["echo RC30_BEGIN walk", "r_lightSceneGridTrace 1"]
    elif case.startswith("perf"):
        lines += ["com_maxfps", "com_maxfpsMinimized", "com_maxfpsUnfocused", "r_swapInterval",
                  "r_lightSceneGridVisibilityFirst", "r_speeds 100", "wait 60", "com_speeds 1",
                  f"r_lightSceneGridProfile {2 if case == 'perfabba' else 1}", "echo RC30_BEGIN walk"]
    else:
        lines += ["echo RC30_BEGIN still", "r_lightSceneMotionTrace 1", "r_lightSceneGridTrace 1",
                  "r_lightSceneGridAudit 1", "r_cameraDebug 2", "r_lightSceneMeter 39"]
        capture(32)
        lines.append("echo RC30_BEGIN orbit")
        for angle in [*range(2, 73, 2), *range(70, -1, -2)]:
            lines.append(f"cg_thirdPersonAngle {angle}")
            capture(1)
        capture(20)
        lines.append("echo RC30_BEGIN walk")

    if route == "kor2-full":
        lines += ['set rc30_nav_continue "exec rc30_nav_tick.cfg"', 'vstr rc30_nav_continue']

    for segment in segments:
        action, duration, *turn = segment
        if turn:
            # Change aim through mouse-equivalent keyboard input. The angle is
            # reached while the player is still grounded at the junction.
            direction, frames = turn
            lines += [f"+{direction}", f"wait {frames}", f"-{direction}"]
        lines += [f"+{action}", f"echo RC30_MOVE {action} {duration}"]
        if case == "pilot" or case in VISUAL_CASES:
            capture(duration, 25 if case == "pilot" else 1)
        else:
            lines.append(f"wait {duration}")
        lines += [f"-{action}", "viewpos"]

    lines.append("echo RC30_BEGIN rest")
    if case.startswith("perf"):
        lines += ["r_speeds 0", "com_speeds 0", "r_lightSceneInfo", "r_lightSceneGridProfile 0", "wait 30"]
    elif case in VISUAL_CASES:
        capture(30)
    else:
        lines.append("wait 30")
    lines += ["viewpos", "r_speeds 0", "com_speeds 0",
              "r_lightSceneInfo", "r_lightSceneGridProfile 0", "r_lightSceneGridAudit 0",
              "r_lightSceneGridTrace 0", "r_cameraDebug 0", "r_lightSceneMeter 0", "r_lightSceneMotionTrace 0",
              "wait 20", "echo RC30_COMPLETE", "quit"]
    return lines


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--renderer", required=True, type=Path)
    p.add_argument("--revision", required=True)
    p.add_argument("--cases", nargs="+", choices=("pilot", *VISUAL_CASES, "perf", "perfvis", "perfabba"),
                   default=["auto", "fixed"])
    p.add_argument("--routes", nargs="+", choices=ROUTES, default=[r for r in ROUTES if r != "kor2-full"])
    p.add_argument("--waypoints", type=Path)
    p.add_argument("--repeats", type=int, default=2)
    p.add_argument("--first-repeat", type=int, default=1)
    p.add_argument("--min-free-mib", type=int, default=512)
    args = p.parse_args()
    if min(args.repeats, args.first_repeat, args.min_free_mib) < 1:
        p.error("Repeat numbers and minimum free space must be positive")
    if "kor2-full" in args.routes:
        if args.waypoints is None:
            p.error("kor2-full requires an offline waypoint list")
        from rc30_nav import initialize, play
        waypoints = json.loads(args.waypoints.read_text())
        if len(waypoints) < 2 or waypoints[0][:2] != [3240, 3032]:
            p.error("kor2-full waypoint list must start at the known entrance")
    if os.name != "nt" or not hasattr(subprocess, "CREATE_NO_WINDOW") or not hasattr(subprocess, "SW_HIDE"):
        raise SystemExit("Windows hidden single player is required")
    repo, root = args.repo.resolve(), args.out.resolve()
    root.parent.mkdir(parents=True, exist_ok=True)
    minimum_free = args.min_free_mib * 1024**2
    if shutil.disk_usage(root.parent).free < minimum_free:
        raise SystemExit(f"Free space below {args.min_free_mib} MiB")
    source = repo / "build/campaign19/sp"
    rc = repo / "build/lighting-rc"
    exe = source / "main/openjk_sp.x86_64.exe"
    game = source / "main/home/base/jagamex86_64.dll"
    renderer = args.renderer.resolve()
    binary = renderer.read_bytes()
    if b"r_hiddenWindow" not in exe.read_bytes() or not all(k.encode() in binary for k in HIDDEN):
        raise SystemExit("Hidden/offscreen support absent from SP binaries")
    if any(case in VISUAL_CASES for case in args.cases) and b"r_lightSceneMotionTrace" not in binary:
        raise SystemExit("Renderer lacks RC30 motion telemetry")

    packages = [source / "install/base" / name for name in ASSETS] + [rc / "improv_20_lightscene.pk3"]
    for package in packages:
        with zipfile.ZipFile(package) as archive:
            for entry in archive.namelist():
                name = entry.lower()
                if name.endswith(".cfg") and (name.startswith("mapcfg/") or name in ("improv.cfg", "autoexec_sp.cfg")):
                    if SAFE_SETTINGS.search(archive.read(entry)):
                        raise RuntimeError(f"Unsafe launch override in {package.name}/{entry}")

    root.mkdir()
    base = root / "data/base"
    base.mkdir(parents=True)
    for package in packages:
        os.link(package, base / package.name)
    binaries = (exe, source / "main/SDL2.dll", source / "main/rend2_glslc.exe")
    for dependency in binaries:
        os.link(dependency, root / dependency.name)
    shutil.copyfile(renderer, root / "rdsp-rend2_x86_64.dll")
    settings = json.loads((rc / "campaign/profile.json").read_text())
    settings.update(HIDDEN, r_fxLights=1, r_lightSceneFxGrid=0, r_lightSceneFogOwner=0,
                    cl_anglespeedkey=1, cl_yawspeed=125, r_jpegQuality=85)
    (root / "inputs.json").write_text(json.dumps({"revision": args.revision, "profile": settings,
        "sha256": {str(path): digest(path) for path in [*packages, *binaries, game, renderer]},
        "routes": {route: ROUTES[route] for route in args.routes}}, indent=2))

    for route in args.routes:
        for repeat in range(args.first_repeat, args.first_repeat + args.repeats):
            for case in args.cases:
                if shutil.disk_usage(root).free < minimum_free:
                    raise RuntimeError(f"Free space dropped below {args.min_free_mib} MiB")
                run = root / f"{route}-{case}-{repeat}"
                home = run / "base"
                home.mkdir(parents=True)
                os.link(game, home / game.name)
                cache = home / "glslcache"
                shutil.copytree(rc / "campaign/home/base/glslcache", cache)
                profile = settings.copy()
                if case in ("fixed", "shadow"):
                    profile.update(r_cameraMode=1, r_autoExposure=0, r_gameplayAutoExposure=0,
                                   r_cameraISO=100, r_cameraAperture=8, r_cameraShutterSeconds=.016)
                if case == "shadow":
                    profile.update(r_shadowDebug=8)
                if case == "lboff":
                    profile.update(r_lightSceneGridLowerBoundary=0)
                if case == "odoff":
                    profile.update(r_lightSceneObjectDirect=0)
                if case.startswith("perf"):
                    profile.update(com_maxfps=0, com_maxfpsMinimized=0, com_maxfpsUnfocused=0,
                                   r_lightSceneGridVisibilityFirst=int(case != "perf"),
                                   r_lightSceneGridRecoveryAudit=3 if case == "perfabba" else 0)
                (run / "profile.json").write_text(json.dumps(profile, indent=2))
                (home / "openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k, v in profile.items()))
                lines = commands(route, case)
                scripts = []
                for start in range(0, len(lines), 150):
                    script = f"rc30_{start:05}.cfg"
                    (home / script).write_text("\n".join(lines[start:start+150]) + "\n")
                    scripts.append("exec " + script)
                (home / "autoexec_sp.cfg").write_text("\n".join(scripts) + "\n")
                if route == "kor2-full":
                    initialize(home)
                command = [str(root / exe.name)]
                for name, value in dict(HIDDEN, fs_basepath=base.parent, fs_homepath=run, cl_renderer="rdsp-rend2",
                                        logfile=2, s_initsound=0, com_bootlogo=0, r_mode=-1,
                                        r_customwidth=profile["r_customwidth"], r_customheight=profile["r_customheight"],
                                        r_shaderCompileProcesses=0, r_shaderProgramLazy=1, r_shaderProgramCache=1).items():
                    command += ["+set", name, str(value)]
                (run / "command.json").write_text(json.dumps(command, indent=2))
                print("Starting", run.name, flush=True)
                startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
                with (run / "stdout.txt").open("w") as log:
                    with subprocess.Popen(command, cwd=root, stdout=log, stderr=subprocess.STDOUT,
                                          startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW) as game_process:
                        try:
                            if route == "kor2-full":
                                play(home, game_process, waypoints)
                            result = game_process.wait(timeout=1200)
                        finally:
                            if game_process.poll() is None:
                                game_process.kill()
                        if result:
                            raise subprocess.CalledProcessError(result, command)
                console = home / "qconsole.log"
                log = re.sub(r"\^[0-9]", "", console.read_text(errors="replace"))
                check_receipts(log, ROUTES[route][0], base)
                if cache.resolve().parent != home.resolve() or cache.is_symlink():
                    raise RuntimeError(f"Unexpected shader cache location: {cache}")
                shutil.rmtree(cache)
                with console.open("rb") as source_log:
                    with gzip.open(console.with_suffix(".log.gz"), "wb", compresslevel=3) as archive:
                        shutil.copyfileobj(source_log, archive)
                console.unlink()
                (run / "stdout.txt").unlink()
                print("Completed", run.name, flush=True)


if __name__ == "__main__":
    main()
