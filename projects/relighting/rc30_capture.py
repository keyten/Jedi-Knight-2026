"""Replay lighting routes in isolated hidden Windows single player."""

import argparse
from contextlib import contextmanager, nullcontext
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

from rc29_capture import ASSETS, HIDDEN, digest


VISUAL_CASES = ("auto", "fixed", "shadow", "lboff", "odoff", "fixedlboff", "fixedodoff")
PERF_CASES = ("perf", "perfvis", "perfabba", "perfray")
EFFECTIVE_CVARS = tuple(HIDDEN) + (
    "fs_homepath", "fs_basepath", "fixedtime", "r_lightScene", "r_lightSceneGrid",
    "r_lightSceneGridRefine", "r_lightSceneGridOcclusion", "r_lightSceneGridGuard",
    "r_lightSceneGridLowerBoundary", "r_lightSceneGridAuthoritative", "r_lightSceneObjectDirect",
    "r_lightSceneGridVisibilityFirst", "r_lightSceneGridSearchCache", "r_lightSceneGridRayCache",
    "r_lightSceneGridRecoveryAudit", "r_cameraMode", "r_autoExposure", "r_gameplayAutoExposure",
    "r_cameraISO", "r_cameraAperture", "r_cameraShutterSeconds", "r_exposureCompensation",
    "r_toneMapMode", "r_shadowDebug", "r_customwidth", "r_customheight",
)
NAV_ROUTES = {"kor2-full", "kor2-ledge", "kor2-gorge"}
KOR2_FIT_POINTS = {
    "kor2-ledge": ((5704, 1960, -3979.2), (5728, 1960, -3984), (5728, 1872, -4072)),
    "kor2-gorge": ((6312, 840, -4036.8), (6296, 856, -4054.4), (6308.31836, 860.930847, -4057.05615)),
}


# Coordinates here are lighting origins. setviewpos takes the eye position.
# Movement segments use held input and ordinary player collision.
ROUTES = {
    "hevil-upper": ("t3_hevil", (512, 432, 1802, 90), (("forward", 48), ("back", 96))),
    "hevil-lower": ("t3_hevil", (512, -704, -758, 270), (("moveright", 35), ("moveleft", 70))),
    "rail": ("t1_rail", (1059.28, -220.24, 336, 0), (("moveleft", 75), ("moveright", 100))),
    "hoth": ("hoth3", (9619.25, -620.75, -159.875, 0), (("moveright", 70), ("moveleft", 100))),
    "dpred": ("t2_dpred", (3603.25, -2412.75, -73.5625, 0), (("forward", 70), ("back", 140))),
    "kor2-entrance": ("kor2", (3240, 3032, -2527.875, 0), (("forward", 1250), ("back", 1250))),
    "kor2-portal": ("kor2", (10980, 2648, -2820, 0), (("forward", 950), ("back", 950))),
    "kor2-portal-seam": ("kor2", (11528, 2648, -3031.875, 0), (("forward", 58), ("back", 100))),
    "kor2-full": ("kor2", (3240, 3032, -2527.875, 0), ()),
    "kor2-ledge": ("kor2", (5728, 1984, -3960, 0), ()),
    "kor2-gorge": ("kor2", (6312, 744, -3945.6, 0), ()),
    "kor1": ("kor1", (-850, -32, -3024, 0), (("forward", 1050),)),
    "taspir": ("taspir1", (-1456, 1960, 1304, 270), (("forward", 650), ("back", 650))),
}
SAFE_SETTINGS = re.compile(
    rb"(?im)^\s*(?!//)[^\r\n]*\b(?:r_hiddenWindow|r_offscreenPresent|r_fullscreen|fs_homepath|fs_basepath|vid_restart)\b"
)


def check_receipts(log, map_name, base, home, expected):
    snapshot = re.search(r"RC30_EFFECTIVE_BEGIN\n(.*?)RC30_EFFECTIVE_END", log, re.S)
    if not snapshot:
        raise RuntimeError("Missing cvar snapshot after map load")
    if re.search(r"\blatched =", snapshot[1]):
        raise RuntimeError("A post-map setting has a pending latched value")
    effective = {}
    for name, value, suffix in re.findall(r'Cvar (\w+) = "([^"]*)"([^\n]*)', snapshot[1]):
        if name in effective or "latched =" in suffix:
            raise RuntimeError(f"Ambiguous post-map setting for {name}")
        effective[name] = value
    for name, value in dict(HIDDEN, r_lightSceneGridGuard=0, **expected).items():
        if name not in effective or float(effective[name]) != float(value):
            raise RuntimeError(f"Unexpected {name} after map load")
    for name, path in (("fs_homepath", home), ("fs_basepath", base.parent)):
        if not effective.get(name) or Path(effective[name]).resolve() != path.resolve():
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
    return effective


def case_settings(case):
    if case in ("fixed", "shadow", "fixedlboff", "fixedodoff"):
        settings = dict(r_cameraMode=1, r_autoExposure=0, r_gameplayAutoExposure=0,
                        r_cameraISO=100, r_cameraAperture=8, r_cameraShutterSeconds=.016)
        if case == "shadow":
            settings["r_shadowDebug"] = 8
        if case == "fixedlboff":
            settings["r_lightSceneGridLowerBoundary"] = 0
        if case == "fixedodoff":
            settings["r_lightSceneObjectDirect"] = 0
        return settings
    if case == "lboff":
        return {"r_lightSceneGridLowerBoundary": 0}
    if case == "odoff":
        return {"r_lightSceneObjectDirect": 0}
    if case.startswith("perf"):
        ray_cache = int(case == "perfray")
        return dict(r_lightSceneGridVisibilityFirst=int(case != "perf"),
                    r_lightSceneGridSearchCache=ray_cache, r_lightSceneGridRayCache=ray_cache,
                    r_lightSceneGridRecoveryAudit={"perfabba": 3, "perfray": 5}.get(case, 0))
    return {}


@contextmanager
def gpu_samples(run, startup):
    executable = shutil.which("nvidia-smi")
    if not executable:
        yield
        return
    fields = "timestamp,name,driver_version,pstate,clocks.gr,temperature.gpu,utilization.gpu"
    with (run / "gpu.csv").open("w") as output:
        sampler = subprocess.Popen([executable, "--query-gpu=" + fields, "--format=csv", "--loop-ms=500"],
                                   stdout=output, stderr=subprocess.STDOUT, startupinfo=startup,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            yield
        finally:
            if sampler.poll() is None:
                sampler.terminate()
            sampler.wait(timeout=10)


def commands(route, case, shot_stride=1, hdr_shots=(), lock_walk_camera=False):
    map_name, (x, y, z, yaw), segments = ROUTES[route]
    lines = ["set helpUsObi 1", "fixedtime 16", "wait 10", f"devmap {map_name}",
             "wait 270", "set helpUsObi 1", "fixedtime 16", "r_lightSceneGridGuard 0",
             "echo RC30_EFFECTIVE_BEGIN", *EFFECTIVE_CVARS, "echo RC30_EFFECTIVE_END",
             *(f"which maps/{map_name}{path}" for path in (".bsp", ".ent", ".lightscene.json", "/lighting/grid.bin")),
             f"which mapcfg/{map_name}.cfg", "r_lightSceneInfo",
             "cam_disable", "lock_disable", "exitview", "god", "notarget", "cg_draw2D 0",
             "cg_thirdPerson 1", "cg_thirdPersonRange 90", "cg_thirdPersonVertOffset -12",
             "cg_thirdPersonCameraDamp 1", "cg_thirdPersonTargetDamp 1", "cg_thirdPersonAngle 0",
             "d_npcfreeze 1", "cl_run 0", "noclip", f"setviewpos {x} {y} {z + 58} {yaw} 0",
             "wait 4", "noclip", "wait 90", "viewpos"]

    if route in KOR2_FIT_POINTS:
        lines.append("r_lightSceneGridTrace 1")
        for point in KOR2_FIT_POINTS[route]:
            position = " ".join(map(str, point))
            lines += [f"echo RC30_FIT {position}", f"r_lightSceneInfo {position}"]
        lines += ["echo RC30_FIT_END", "r_lightSceneGridTrace 0"]

    shot_number = 0

    def capture(duration, interval=1):
        nonlocal shot_number
        # SP runs the command buffer twice per frame. Leave one screenshot slot
        # per frame and keep the original wait budget and player input timing.
        jpeg = set(range(1 - shot_number % 2, duration, max(2, interval + interval % 2)))
        hdr = {number - shot_number for number in hdr_shots if shot_number <= number < shot_number + duration}
        offsets = sorted({0} | jpeg | hdr)
        for offset, end in zip(offsets, offsets[1:] + [duration]):
            number = shot_number + offset
            if offset in hdr:
                lines.append(f"r_cameraCaptureHDR {number + 1}")
            if offset in jpeg or offset in hdr:
                name = f"motion-{number:04d}"
                lines.extend((f"echo RC30_SHOT {name}", f"screenshot {name}"))
            lines.append(f"wait {end - offset}")
        shot_number += duration

    if case == "pilot":
        lines += ["echo RC30_BEGIN walk", "r_lightSceneGridTrace 1"]
    elif case.startswith("perf"):
        lines += ["com_maxfps", "com_maxfpsMinimized", "com_maxfpsUnfocused", "r_swapInterval",
                  "r_speeds 100", "wait 60", "com_speeds 1",
                  f"r_lightSceneGridProfile {2 if case in ('perfabba', 'perfray') else 1}", "echo RC30_BEGIN walk"]
    else:
        lines += ["echo RC30_BEGIN still", "r_lightSceneMotionTrace 1", "r_lightSceneGridTrace 1",
                  "r_lightSceneGridAudit 1", "r_cameraDebug 2", "r_lightSceneMeter 39", "r_lightSceneIsolate 16"]
        capture(32)
        lines.append("echo RC30_BEGIN orbit")
        for angle in [*range(2, 73, 2), *range(70, -1, -2)]:
            lines.append(f"cg_thirdPersonAngle {angle}")
            capture(1)
        capture(20)
        if lock_walk_camera:
            lines += ["cg_thirdPersonCameraDamp 0", "cg_thirdPersonTargetDamp 0"]
        lines.append("echo RC30_BEGIN walk")

    if route in NAV_ROUTES:
        lines += ['set rc30_nav_turnshot "exec rc30_nav_turn.cfg"', 'echo RC30_NAV_READY',
                  'set rc30_nav_continue "exec rc30_nav_tick.cfg"', 'vstr rc30_nav_continue']

    for index, segment in enumerate(segments):
        action, duration, *turn = segment
        if turn:
            # Change aim through mouse-equivalent keyboard input. The angle is
            # reached while the player is still grounded at the junction.
            direction, frames = turn
            lines += [f"+{direction}", f"wait {frames}", f"-{direction}"]
        lines += [f"+{action}", f"echo RC30_MOVE {index} {action} {duration}"]
        if case == "pilot" or case in VISUAL_CASES:
            interval = shot_stride if duration > 300 else 1
            capture(duration, 25 if case == "pilot" else interval)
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
              "r_lightSceneIsolate 0",
              "wait 20", "echo RC30_COMPLETE", "quit"]
    return lines


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--rc-package", type=Path, help="Use an isolated RC candidate archive")
    p.add_argument("--renderer", required=True, type=Path)
    p.add_argument("--revision", required=True)
    p.add_argument("--cases", nargs="+", choices=("pilot", *VISUAL_CASES, *PERF_CASES),
                   default=["auto", "fixed"])
    p.add_argument("--routes", nargs="+", choices=ROUTES,
                   default=[r for r in ROUTES if r not in NAV_ROUTES and r != "kor2-portal-seam"])
    p.add_argument("--waypoints", type=Path)
    p.add_argument("--shot-stride", type=int, default=1, help="JPEG interval for walking legs longer than 300 frames")
    p.add_argument("--hdr-shots", nargs="+", type=int, default=[], help="Zero-based motion shot numbers to save as linear PFM")
    p.add_argument("--lock-walk-camera", action="store_true", help="Hold the third-person camera after the orbit, retaining collision")
    p.add_argument("--compact-log", action="store_true", help="Keep the engine console log without its duplicate stdout")
    p.add_argument("--cache-seed", type=Path, help="Read-only program cache from the same renderer and driver")
    p.add_argument("--learn-cache", action="store_true", help="Reuse programs compiled by earlier visual runs in this output")
    p.add_argument("--repeats", type=int, default=2)
    p.add_argument("--first-repeat", type=int, default=1)
    p.add_argument("--min-free-mib", type=int, default=512)
    args = p.parse_args()
    if min(args.repeats, args.first_repeat, args.min_free_mib, args.shot_stride) < 1:
        p.error("Repeat numbers, capture stride and minimum free space must be positive")
    navigation = NAV_ROUTES.intersection(args.routes)
    if navigation and any(case.startswith("perf") for case in args.cases):
        p.error("The waypoint controller needs a trace. Use fixed-input routes for profiling.")
    if args.learn_cache and any(case.startswith("perf") for case in args.cases):
        p.error("Performance runs require the same cache seed for every case.")
    if args.hdr_shots and (min(args.hdr_shots) < 1 or any(i % 2 != 1 for i in args.hdr_shots)):
        p.error("Use odd shot numbers to schedule at most one HDR capture per rendered frame")
    if (args.hdr_shots or args.lock_walk_camera) and any(case not in VISUAL_CASES for case in args.cases):
        p.error("HDR captures and a locked camera require a visual case")
    waypoint_files = {}
    if "kor2-full" in args.routes:
        if args.waypoints is None:
            p.error("kor2-full requires an offline waypoint list")
        waypoint_files["kor2-full"] = args.waypoints
    for route in navigation - {"kor2-full"}:
        waypoint_files[route] = Path(__file__).with_name("rc30_" + route.replace("-", "_") + ".json")
    routes = {}
    if navigation:
        from rc30_nav import initialize, play
        for route, file in waypoint_files.items():
            waypoints = json.loads(file.read_text())
            if len(waypoints) < 2 or waypoints[0][:2] != list(ROUTES[route][1][:2]):
                p.error(f"{route} waypoint list must start at its declared anchor")
            routes[route] = waypoints
    if os.name != "nt" or not hasattr(subprocess, "CREATE_NO_WINDOW") or not hasattr(subprocess, "SW_HIDE"):
        raise SystemExit("Windows hidden single player is required")
    repo, root = args.repo.resolve(), args.out.resolve()
    root.parent.mkdir(parents=True, exist_ok=True)
    minimum_free = args.min_free_mib * 1024**2
    if shutil.disk_usage(root.parent).free < minimum_free:
        raise SystemExit(f"Free space below {args.min_free_mib} MiB")
    source = repo / "build/campaign19/sp"
    rc = repo / "build/lighting-rc"
    cache_seed = (args.cache_seed or rc / "campaign/home/base/glslcache/rend2_sp.bin").resolve()
    exe = source / "main/openjk_sp.x86_64.exe"
    game = source / "main/home/base/jagamex86_64.dll"
    renderer = args.renderer.resolve()
    binary = renderer.read_bytes()
    if b"r_hiddenWindow" not in exe.read_bytes() or not all(k.encode() in binary for k in HIDDEN):
        raise SystemExit("Hidden/offscreen support absent from SP binaries")
    if any(case in VISUAL_CASES for case in args.cases):
        if not all(name in binary for name in (b"r_lightSceneMotionTrace", b"r_lightSceneIsolate")):
            raise SystemExit("Renderer lacks RC30 motion or camera telemetry")
    if args.hdr_shots and b"r_cameraCaptureHDR" not in binary:
        raise SystemExit("Renderer lacks linear HDR capture")

    rc_package = (args.rc_package or rc / "improv_20_lightscene.pk3").resolve()
    if rc_package.name != "improv_20_lightscene.pk3":
        p.error("The RC candidate must retain the package name improv_20_lightscene.pk3")
    packages = [source / "install/base" / name for name in ASSETS] + [rc_package]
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
                    r_lightSceneGridGuard=0, cl_anglespeedkey=1, cl_yawspeed=125, r_jpegQuality=85)
    inputs = [*packages, *binaries, game, renderer, rc / "campaign/profile.json", cache_seed, *waypoint_files.values(),
              Path(__file__).resolve(), Path(__file__).with_name("rc30_nav.py").resolve()]
    (root / "inputs.json").write_text(json.dumps({"revision": args.revision, "profile": settings,
        "sha256": {str(path): digest(path) for path in inputs}, "hdr_shots": args.hdr_shots,
        "shot_stride": args.shot_stride, "lock_walk_camera": args.lock_walk_camera,
        "routes": {route: ROUTES[route] for route in args.routes}}, indent=2))

    learned_cache = root / "warm.bin"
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
                cache.mkdir()
                local_cache = cache / "rend2_sp.bin"
                previous_cache = learned_cache if args.learn_cache and learned_cache.is_file() else cache_seed
                shutil.copyfile(previous_cache, local_cache)
                (run / "cache-seed-sha256.txt").write_text(digest(local_cache) + "\n")
                profile = settings.copy()
                overrides = case_settings(case)
                profile.update(overrides)
                if case.startswith("perf"):
                    profile.update(com_maxfps=0, com_maxfpsMinimized=0, com_maxfpsUnfocused=0)
                (run / "profile.json").write_text(json.dumps(profile, indent=2))
                (home / "openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k, v in profile.items()))
                lines = commands(route, case, args.shot_stride, args.hdr_shots, args.lock_walk_camera)
                missing_shots = {i for i in args.hdr_shots if f"r_cameraCaptureHDR {i + 1}" not in lines}
                if missing_shots:
                    p.error(f"Shot numbers outside {route}: {sorted(missing_shots)}")
                scripts = []
                for start in range(0, len(lines), 150):
                    script = f"rc30_{start:05}.cfg"
                    (home / script).write_text("\n".join(lines[start:start+150]) + "\n")
                    scripts.append("exec " + script)
                (home / "autoexec_sp.cfg").write_text("\n".join(scripts) + "\n")
                if route in navigation:
                    initialize(home)
                command = [str(root / exe.name)]
                for name, value in dict(HIDDEN, fs_basepath=base.parent, fs_homepath=run, cl_renderer="rdsp-rend2",
                                        fs_cdpath="", fs_game="", fs_basegame="",
                                        logfile=2 if route in navigation else 1, s_initsound=0, com_bootlogo=0, r_mode=-1,
                                        r_customwidth=profile["r_customwidth"], r_customheight=profile["r_customheight"],
                                        r_shaderCompileProcesses=0, r_shaderProgramLazy=1, r_shaderProgramCache=1).items():
                    command += ["+set", name, str(value)]
                (run / "command.json").write_text(json.dumps(command, indent=2))
                print("Starting", run.name, flush=True)
                startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
                monitoring = gpu_samples(run, startup) if case.startswith("perf") else nullcontext()
                with monitoring, (Path(os.devnull) if args.compact_log else run / "stdout.txt").open("w") as log:
                    with subprocess.Popen(command, cwd=root, stdout=log, stderr=subprocess.STDOUT,
                                          startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW) as game_process:
                        try:
                            if route in navigation:
                                play(home, game_process, routes[route])
                            result = game_process.wait(timeout=1200)
                        finally:
                            if game_process.poll() is None:
                                game_process.kill()
                        if result:
                            raise subprocess.CalledProcessError(result, command)
                console = home / "qconsole.log"
                log = re.sub(r"\^[0-9]", "", console.read_text(errors="replace"))
                effective = check_receipts(log, ROUTES[route][0], base, run, overrides)
                hdr_ids = [int(i) for i in re.findall(r"ExposureCapture id=(\d+) frame=", log)]
                if sorted(hdr_ids) != sorted({i + 1 for i in args.hdr_shots}):
                    raise RuntimeError(f"Unexpected HDR receipts for {run.name}: {hdr_ids}")
                (run / "effective.json").write_text(json.dumps(effective, indent=2))
                if cache.resolve().parent != home.resolve() or cache.is_symlink():
                    raise RuntimeError(f"Unexpected shader cache location: {cache}")
                if args.learn_cache and local_cache.is_file():
                    shutil.copyfile(local_cache, learned_cache)
                shutil.rmtree(cache)
                with console.open("rb") as source_log:
                    with gzip.open(console.with_suffix(".log.gz"), "wb", compresslevel=3) as archive:
                        shutil.copyfileobj(source_log, archive)
                console.unlink()
                if not args.compact_log:
                    (run / "stdout.txt").unlink()
                print("Completed", run.name, flush=True)


if __name__ == "__main__":
    main()
