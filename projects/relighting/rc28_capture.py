"""Replay RC task 28 on an isolated copy of the campaign19 SP inputs."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from zipfile import ZipFile

from rc29_capture import ASSETS, HIDDEN, digest


POINTS = {
    "kor1": [("kor1-0", -2016, 2848, -2728, 0), ("kor1-1", -3052.75, 2451.25, -2760, 0)],
    "kor2": [("kor2-0", 14035.25, 1363.25, -3128, 0), ("kor2-1", 14483.25, -492.75, -3108.75, 0)],
    "t2_dpred": [("t2-dpred", -1728, -2880, 312, 0)],
    "t3_bounty": [("bounty-intro", -2720, -680, 96, 0), ("bounty-bomb2", 512, 888, 416, 0)],
    "hoth3": [("hoth3-low", 9619.25, -620.75, -160, 0),
              ("hoth3-edge-low", 9619.25, -620.75, -128.5, 0),
              ("hoth3-edge-high", 9619.25, -620.75, -127.5, 0)],
    "t1_inter": [("t1-inter-low", -192, -696, 120, 0),
                 ("t1-inter-edge-low", -192, -696, 127.5, 0),
                 ("t1-inter-edge-high", -192, -696, 128.5, 0)],
}
CVARS = (*HIDDEN, "r_lightSceneGrid", "r_lightSceneGridAuthoritative", "r_lightSceneGridGuard",
         "r_lightSceneGridRefine", "r_lightSceneGridAudit", "r_lightSceneGridLowerBoundary",
         "r_lightSceneObjectSpotPair", "r_lightSceneDirectLayers", "r_lightSceneObjectSunProjection",
         "r_lightSceneObjectDirect", "r_lightSceneObjectDirectCampaign", "r_removeLightsFromFx",
         "r_fxLights", "r_cameraMode", "r_autoExposure", "r_gameplayAutoExposure")
RC_PACK = "improv_20_lightscene.pk3"
UNSAFE_CFG = re.compile(
    rb"(?im)^\s*(?!//)[^\r\n]*\b(?:r_hiddenWindow|r_offscreenPresent|r_fullscreen|"
    rb"fs_homepath|fs_basepath|vid_restart)\b"
)


def check_inputs(exe, renderer, packages):
    if os.name != "nt":
        raise ValueError("Hidden Windows SP is required")
    dll = renderer.read_bytes()
    if b"r_hiddenWindow" not in exe.read_bytes() or not all(k.encode() in dll for k in HIDDEN):
        raise ValueError("Missing hidden-window or offscreen support")
    if b"r_lightSceneGridAuthoritative" not in dll:
        raise ValueError("Renderer lacks the policy under test")
    for package in packages:
        with ZipFile(package) as archive:
            for name in archive.namelist():
                path = name.lower()
                if path in ("improv.cfg", "autoexec_sp.cfg", "openjk_sp.cfg") or (
                    path.startswith("mapcfg/") and path.endswith(".cfg")
                ):
                    if UNSAFE_CFG.search(archive.read(name)):
                        raise ValueError(f"Unsafe runtime setting in {package.name}/{name}")


def write_cfg(path, commands):
    path.write_text("\n".join(commands) + "\n", encoding="ascii")


def position(point):
    _, x, y, z, yaw = point
    # Cmd_SetViewpos subtracts the eye height; TeleportPlayer then adds one unit.
    return f"setviewpos {x} {y} {z+24} {yaw} 0"


def commands(name, suite, shots):
    lines = [f"echo RC28_MAP {name}", f"devmap {name}", "wait 180", "set helpUsObi 1",
             "fixedtime 16", "cam_disable", "lock_disable", "exitview", "god", "notarget",
             "noclip", "cg_draw2D 0", "cg_drawGun 0", "cg_thirdPerson 1", "cg_thirdPersonRange 74",
             "cg_thirdPersonVertOffset -8", "cg_thirdPersonCameraDamp 1", "cg_thirdPersonTargetDamp 1",
             "r_captureShaderTime 1000", "wait 12"]
    lines += [f"which {resource}" for resource in (
        f"maps/{name}.bsp", f"maps/{name}.ent", f"maps/{name}.lightscene.json",
        f"maps/{name}/lighting/grid.bin", f"maps/{name}/lighting/grid.sh1",
        f"maps/{name}/lighting/grid.od2", f"maps/{name}/lighting/grid.od3",
        f"maps/{name}/lighting/grid.lb1", f"mapcfg/{name}.cfg",
    )]
    lines += [*CVARS, "r_lightSceneInfo"]

    def snapshot(point, suffix=""):
        tag, x, y, z, _ = point
        label = tag + suffix
        index = len(shots) + 1
        shots.append(dict(id=index, label=label, xyz=[x, y, z]))
        lines.extend((position(point), "wait 24", position(point), "wait 8",
                      f"echo RC28_SHOT {index} {label}", "r_lightSceneGridTrace 1",
                      f"r_lightSceneInfo {x} {y} {z}", "wait 2", "r_lightSceneGridTrace 0",
                      "r_cameraDebug 2", f"r_cameraCaptureHDR {index}", f"screenshot_png {label}",
                      "wait 5", "r_cameraDebug 0"))
        if name in ("t3_bounty", "kor2"):
            lines.append("configstrings")

    if suite == "perf":
        # SP processes two wait ticks per rendered frame in this sequence.
        for point in POINTS[name][:2]:
            label = point[0]
            lines.extend((position(point), "wait 44", position(point), "wait 64",
                          f"echo RC28_PERF {label}-frame", "viewpos", "r_lightSceneGridTrace 1", "wait 2",
                          "r_lightSceneGridTrace 0", "r_speeds 100", "com_speeds 1", "wait 612",
                          "r_speeds 0", "com_speeds 0", "viewpos", "echo RC28_PERF_END",
                          f"echo RC28_PERF {label}-grid", "viewpos", "r_lightSceneGridRecoveryAudit 5",
                          "r_lightSceneGridProfile 2", "wait 612", "r_lightSceneInfo",
                          "r_lightSceneGridProfile 0", "r_lightSceneGridRecoveryAudit 0",
                          "viewpos", "echo RC28_PERF_END"))
            if label == POINTS[name][0][0]:
                # Existing audit alternates the exact same static-blocker cache A/B/B/A per frame.
                lines.extend(("r_lightSceneGridVisibilityFirst 1", "r_lightSceneGridSearchCache 1",
                              "r_lightSceneGridRayCache 1", "wait 64", "r_lightSceneGridTrace 1",
                              "wait 4", "r_lightSceneGridTrace 0", f"echo RC28_PERF {label}-cache",
                              "viewpos", "r_lightSceneGridRecoveryAudit 5", "r_lightSceneGridProfile 2",
                              "wait 612", "r_lightSceneInfo", "r_lightSceneGridProfile 0",
                              "r_lightSceneGridRecoveryAudit 0", "viewpos", "echo RC28_PERF_END",
                              "r_lightSceneGridRayCache 0", "r_lightSceneGridSearchCache 0",
                              "r_lightSceneGridVisibilityFirst 0"))
    else:
        for point in POINTS[name]:
            snapshot(point)
            if point[0] == "bounty-intro":
                # Invoke the shipped intro targets through the same entity Use callbacks as ICARUS.
                lines.extend(("use first_light", "use intro_light", "use upper_bluelights", "wait 32"))
                snapshot(point, "-switch")
            if point[0] == "bounty-bomb2":
                # Let the shipped placebomb scene finish, including its camera shake.
                lines.extend(("use bomb2", "wait 1250"))
                snapshot(point, "-switch")
        if suite == "visual" and name in ("kor1", "kor2", "t2_dpred"):
            point = POINTS[name][0 if name != "kor1" else 1]
            _, x, y, z, yaw = point
            for dx in (-16, -8, -2, 2, 8, 16):
                snapshot((f"{point[0]}-dx{dx:+d}", x + dx, y, z, yaw))
        if name in ("hoth3", "t1_inter"):
            edge = POINTS[name][2]
            _, x, y, z, _ = edge
            lines += ["echo RC28_BOUNDARY", "r_lightSceneGridTrace 1"]
            lines += [f"r_lightSceneInfo {x} {y} {z + delta / 2}" for delta in range(-13, 12)]
            lines += ["r_lightSceneGridTrace 0"]
    return lines + ["wait 12", f"echo RC28_MAP_END {name}"]


def verify(log, maps, profile):
    if "RC28_COMPLETE" not in log:
        raise ValueError("SP did not finish the command sequence")
    for name in maps:
        part = log.split(f"RC28_MAP {name}\n", 1)[1].split(f"RC28_MAP_END {name}", 1)[0]
        for key in (*HIDDEN, "r_lightSceneGrid", "r_lightSceneGridAuthoritative", "r_lightSceneGridGuard",
                    "r_lightSceneObjectSpotPair", "r_lightSceneGridLowerBoundary"):
            want = str(profile[key])
            actual = re.findall(
                rf'Cvar {key} = "([^"]+)"[^\n]*(?:\n[^\n]*?\blatched = "([^"]+)")?', part
            )
            if not actual or any(value != want or pending for value, pending in actual):
                raise ValueError(f"{name}: unexpected {key}: {actual}; expected {want}")
        for file in (f"maps/{name}.lightscene.json", f"maps/{name}/lighting/grid.bin"):
            result = re.search(rf'File "{re.escape(file)}" found in "([^"]+)"', part)
            if not result or Path(result[1]).name != RC_PACK:
                raise ValueError(f"{name}: wrong VFS provider for {file}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="Checkout with the original RC and SP19 inputs")
    parser.add_argument("renderer", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--policy", type=int, choices=(0, 1), required=True)
    parser.add_argument("--suite", choices=("visual", "boundary", "perf"), default="visual")
    parser.add_argument("--maps", nargs="+", choices=tuple(POINTS))
    parser.add_argument("--pair", type=int, choices=(0, 1), default=0)
    parser.add_argument("--lb", type=int, choices=(0, 1, 2), default=1)
    parser.add_argument("--cache-from", type=Path)
    parser.add_argument("--direct-layers", type=int, choices=(0, 1, 4, 5), default=0)
    parser.add_argument("--sun-projection", type=int, choices=(0, 1), default=0)
    parser.add_argument("--no-digests", action="store_true", help="Reuse a receipt made with the same inputs")
    args = parser.parse_args()
    repo, out = args.repo.resolve(), args.out.resolve()
    rc = repo / "build/lighting-rc"
    source = repo / "build/campaign19/sp"
    exe = source / "main/openjk_sp.x86_64.exe"
    packages = [source / "install/base" / n for n in ASSETS] + [rc / RC_PACK]
    check_inputs(exe, args.renderer, packages)
    maps = args.maps or (("hoth3", "t1_inter") if args.suite == "boundary" else tuple(POINTS)[:4])
    # Hard-linked PK3s use no second copy. Budget for the new shader cache,
    # binary copies, PFM images and logs based on the number of maps.
    required_mib = max(192, 80 + 72 * len(maps))
    if args.suite == "perf":
        required_mib = 96 + 32 * len(maps)  # Timing runs omit PNG and PFM captures.
    out.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(out.parent).free < required_mib * 1024**2:
        raise ValueError(f"Free space is below {required_mib} MiB")
    data, home = out / "data/base", out / "home/base"
    data.mkdir(parents=True, exist_ok=False)
    home.mkdir(parents=True, exist_ok=False)
    for package in packages:
        os.link(package, data / package.name)
    files = {exe: out / exe.name, source / "main/SDL2.dll": out / "SDL2.dll",
             source / "main/rend2_glslc.exe": out / "rend2_glslc.exe",
             source / "main/home/base/jagamex86_64.dll": home / "jagamex86_64.dll",
             args.renderer: out / "rdsp-rend2_x86_64.dll"}
    for path, target in files.items():
        shutil.copy2(path, target)
    cache = args.cache_from or rc / "campaign/home/base/glslcache"
    shutil.copytree(cache, home / "glslcache")

    profile = json.loads((rc / "campaign/profile.json").read_text())
    profile.update(HIDDEN, r_lightSceneGrid=1, r_lightSceneGridAudit=1, r_lightSceneGridGuard=0,
                   r_lightSceneGridAuthoritative=args.policy, r_lightSceneGridLowerBoundary=args.lb,
                   r_lightSceneObjectSpotPair=args.pair, r_lightSceneDirectLayers=args.direct_layers,
                   r_lightSceneObjectSunProjection=args.sun_projection, r_lightSceneGridTrace=0,
                   r_lightSceneGridProfile=0, r_lightSceneModelDebug=0, r_fxLights=1,
                   r_lightSceneGridVisibilityFirst=0, r_lightSceneGridSearchCache=0,
                   r_lightSceneGridRayCache=0,
                   r_autoExposure=0, r_gameplayAutoExposure=0, r_cameraMode=1,
                   r_cameraISO=100, r_cameraAperture=8, r_cameraShutterSeconds=.016)
    if args.suite == "perf":
        profile.update(r_lightSceneGridAudit=0, com_maxfps=0, com_maxfpsUnfocused=0,
                       com_maxfpsMinimized=0)
    write_cfg(home / "openjk_sp.cfg", (f'set {key} "{value}"' for key, value in profile.items()))
    sequence = ["wait 10", "set helpUsObi 1", "fixedtime 16"]
    shots = []
    for name in maps:
        config = commands(name, args.suite, shots)
        for index in range(0, len(config), 110):
            filename = f"rc28_{name}_{index}.cfg"
            write_cfg(home / filename, config[index:index + 110])
            sequence.append("exec " + filename)
    write_cfg(home / "autoexec_sp.cfg", [*sequence, "echo RC28_COMPLETE", "quit"])
    command = [str(out / exe.name)]
    options = dict(HIDDEN, fs_basepath=data.parent, fs_homepath=home.parent, cl_renderer="rdsp-rend2",
                   s_initsound=0, com_bootlogo=0, logfile=2, r_mode=-1,
                   r_customwidth=profile["r_customwidth"], r_customheight=profile["r_customheight"],
                   r_shaderCompileProcesses=0, r_shaderProgramLazy=1, r_shaderProgramCache=1)
    for key, value in options.items():
        command.extend(("+set", key, str(value)))
    hash_paths = list(files)
    if not args.no_digests:
        hash_paths.extend(packages)
    (out / "manifest.json").write_text(json.dumps(dict(
        args=vars(args), profile=profile, command=command, maps=maps, shots=shots,
        cache=str(cache), sha256={str(path): digest(path) for path in hash_paths},
    ), default=str, indent=2))
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    with (out / "stdout.txt").open("w") as log:
        subprocess.run(command, cwd=out, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW,
                       stdout=log, stderr=subprocess.STDOUT, timeout=1800, check=True)
    log = re.sub(r"\^[0-9]", "", (home / "qconsole.log").read_text(errors="replace"))
    verify(log, maps, profile)
    for shot in shots:
        screens = home / "screenshots"
        for name in (shot["label"] + ".png", f"exposure-{shot['id']:06d}.pfm"):
            if not (screens / name).is_file():
                raise ValueError(f"Missing expected screenshot: {name}")
    print(f"Verified {out}", flush=True)


if __name__ == "__main__":
    main()
