"""Build isolated test fixtures and capture stock characters in hidden SP."""
import argparse
import hashlib
import json
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

ROOT = Path("build/relighting/character-exposure").resolve()
SCENES = ROOT.parent / "rooms4/maps"
GAME = Path("C:/Program Files (x86)/Steam/steamapps/common/Jedi Academy/GameData")
BIN = Path("build/msvc/Release")
POSES = {
    "t3_hevil": [("hevil", 512, 448, 1802, 90, 0)],
    "t3_stamp": [("entry", -7628, -48, 136, 180, -12),
                 ("shop", -4836, 1088, 560, 315, -12)],
    "t3_bounty": [("bounty", -664, 264, 516, 0, 12)],
    "yavin1": [("yavin", 304, -4400, 192, 180, -12)],
    "t3_rift": [("rift", -1160, 3500, 746, 315, -12)],
}


def bake(views):
    from projects.relighting import bake_grid

    bake_grid.ROOT = SCENES
    files = bake_grid.bsp.archive_view()
    for name, points in views.items():
        samples = [[x + dx, y + dy, z + dz] for _, x, y, z, _, _ in points
                   for dx in (-48, 0, 48) for dy in (-48, 0, 48)
                   for dz in (-64, -24, 0, 64)]
        bake_grid.generate(name, files, True, pilot_points=samples, output=ROOT / "pilot/maps")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def package(home, views, source, grid):
    if source == "missing":
        return
    with zipfile.ZipFile(home / "zz_exposure_test.pk3", "x", zipfile.ZIP_DEFLATED) as pak:
        for name in views:
            scene = SCENES / f"{name}.lightscene.json"
            asset = f"maps/{scene.name}"
            if source == "mixed" and name == "yavin1":
                continue
            if source == "broken" or (source == "mixed" and name == "t3_stamp"):
                pak.writestr(asset, b"{")
                continue
            pak.write(scene, asset)
            if grid:
                maps = ROOT / "pilot/maps"
                lighting = maps / name / "lighting"
                manifest = json.loads((lighting / "grid.json").read_bytes())
                if manifest["sceneSha256"] != digest(scene):
                    raise ValueError(f"Test grid does not match {name}")
                for filename, key in (("grid.json", None), ("grid.bin", "arraySha256"),
                                      ("grid.pos", "placementSha256"), ("grid.rho", "materialSha256")):
                    part = lighting / filename
                    if key and manifest[key] != digest(part):
                        raise ValueError(f"Test grid component failed verification: {part}")
                    if (source == "badgrid" or (source == "mixed" and name == "t3_bounty")) and part.name == "grid.bin":
                        data = part.read_bytes()
                        pak.writestr(f"maps/{part.relative_to(maps).as_posix()}", bytes([data[0] ^ 1]) + data[1:])
                    else:
                        pak.write(part, f"maps/{part.relative_to(maps).as_posix()}")


def config(args):
    return dict(
        r_mode=-1, r_customwidth=416, r_customheight=234, r_swapInterval=0,
        com_maxfps=125, com_maxfpsMinimized=125, com_maxfpsUnfocused=125,
        in_mouse=0, in_nograb=1, r_hdr=1, r_toneMap=1, r_linearLighting=1,
        r_overBrightBits=0, r_pbrPhysical=1, r_cameraMode=1 if args.camera == "manual" else 2,
        r_cameraAperture=8, r_cameraISO=100, r_cameraShutterSeconds=.016,
        r_autoExposure=int(args.camera != "manual"), r_gameplayAutoExposure=int(args.camera == "gameplay"),
        r_specularMapping=1, r_cubeMapping=1, r_ssr=1,
        r_lightScene=int(args.scene != "legacy") * 2, r_lightSceneLocal=1, r_lightSceneCookies=1,
        r_lightSceneReflections=1, r_lightSceneFog=1, r_lightSceneShadows=1,
        r_lightSceneBackground=1, r_lightSceneDome=1, r_lightSceneDirectional=1,
        r_lightSceneGrid=int(args.scene in ("sh", "guard")),
        r_lightSceneGridGuard=int(args.scene == "guard"), r_entityLightGrid=2, r_entityLightProbes=1,
        r_ltcAreaLights=1, r_ltcAutoAreaLights=1, r_ltcMaxLights=64, r_ltcStaticShadows=2,
        r_forwardPlus=1, r_dynamiclight=1, r_dlightMode=2, r_depthPrepass=1,
        r_drawfog=1, r_volumetricFog=2, r_volumetricAreaLights=1, r_volumetricFogStaticScale=0,
        r_spotLights=1, r_spotLightCookies=2, r_motionBlur=0, r_picmip=2,
        r_shaderProgramLazy=1, r_shaderProgramCache=1, r_shaderCompileProcesses=0,
        r_smaa=0, con_notifytime=-1, cg_fov=80,
    )


def script(home, views, args):
    commands = ["wait 15", "set helpUsObi 1", "fixedtime 16"]
    receipts = {}
    for name, points in views.items():
        commands += [f"echo OPEN_{name}", f"devmap {name}", "wait 110", "set helpUsObi 1",
                     "cam_disable", "lock_disable", "exitview", "god", "notarget", "noclip",
                     "cg_draw2D 0", "cg_drawGun 0", "fx_freeze 2",
                     "cg_thirdPerson 1", "cg_thirdPersonRange 90", "cg_thirdPersonAlpha 1",
                     "cg_thirdPersonCameraDamp 1", "cg_thirdPersonTargetDamp 1", "wait 8"]
        if args.debug:
            commands += ["r_cameraDebug 2"]
        for tag, x, y, z, yaw, pitch in points:
            teleport = f"setviewpos {x} {y} {z + 24} {yaw} {pitch}"
            commands += [f"echo ENTER_{tag}", teleport, "wait 18"]
            if args.perf:
                commands += ["wait 240"]
                for sample in range(3):
                    key = f"{tag}_{sample}"
                    commands += [f"echo PERF_BEGIN_{key}", "wait 720", f"echo PERF_END_{key}"]
                continue
            for phase, frames in (("early", 20), ("settled", 10), ("reload", 10)):
                if phase == "reload":
                    if not args.reload:
                        continue
                    commands += ["r_lightSceneReload", "wait 100"]
                elif phase == "settled":
                    commands += ["wait 96"]
                stem = f"{tag}-{phase}"
                if args.hdr:
                    capture = len(receipts) + 1
                    commands += [f"r_cameraCaptureHDR {capture}"]
                    receipts[stem] = capture
                commands += [f"screenshot_tga {stem}", f"wait {frames}"]
                if args.hdr:
                    commands += ["r_cameraCaptureHDR 0"]
            commands += ["r_lightSceneInfo", f"r_lightSceneInfo {x} {y} {z}"]
        if args.transition and name == "t3_stamp":
            commands += ["developer 1", "cg_thirdPerson 0", "echo TRANSITION_START",
                         "fxcam -7540 -48 169 90 -12", "wait 130", "echo TRANSITION_PAN"]
            for yaw in range(93, 181, 3):
                commands += [f"fxcam -7540 -48 169 {yaw} -12", "wait 2"]
            commands += ["echo TRANSITION_SETTLE", "wait 130", "echo TRANSITION_END", "developer 0"]
        commands += ["r_cameraDebug 0", "fx_freeze 0"]
    (home / "autoexec_sp.cfg").write_text("\n".join(commands + ["echo EXPOSURE_DONE", "quit"]) + "\n")
    return receipts


def timed_sp(cmd, run, home, startup, log):
    offsets = {}
    measurements = {}
    position = 0
    partial = b""
    deadline = time.monotonic() + 1800
    with subprocess.Popen(cmd, cwd=run, startupinfo=startup, stdout=log,
                          stderr=subprocess.STDOUT) as process:
        path = home / "qconsole.log"
        while True:
            if time.monotonic() > deadline:
                process.kill()
                raise TimeoutError("Hidden SP timing run exceeded 1800 seconds")
            if path.is_file():
                with path.open("rb") as stream:
                    stream.seek(position)
                    lines = (partial + stream.read()).split(b"\n")
                    position = stream.tell()
                partial = lines.pop()
                now = time.perf_counter()
                for line in lines:
                    for marker, samples in ((b"PERF_BEGIN_", offsets), (b"PERF_END_", measurements)):
                        if marker in line:
                            key = line.split(marker, 1)[1].strip().decode("ascii")
                            samples[key] = now
            if process.poll() is not None:
                break
            time.sleep(.02)
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, cmd)
    if len(offsets) != 3 or offsets.keys() != measurements.keys():
        raise RuntimeError(f"Missing timing markers in {run}")
    (run / "timings.json").write_text(json.dumps(
        {key: measurements[key] - start for key, start in offsets.items()}, indent=2))


def run(args, views):
    run = ROOT / args.label
    home = run / "home/OpenJK"
    home.mkdir(parents=True)
    for name in ("openjk_sp.x86_64.exe", "rdsp-rend2_x86_64.dll", "rend2_glslc.exe", "SDL2.dll", "jagamex86_64.dll"):
        path = (args.renderer if name.startswith("rdsp-") else
                Path("lib/SDL2/bin/x64") if name == "SDL2.dll" else BIN)
        shutil.copy2(path / name, run)
    shutil.copy2(run / "jagamex86_64.dll", home)
    package(home, views, args.input, args.scene in ("sh", "guard"))
    settings = config(args)
    for pair in args.set:
        key, value = pair.split("=", 1)
        settings[key] = value
    (home / "openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k, v in settings.items()))
    receipts = script(home, views, args)
    cmd = [str(run / "openjk_sp.x86_64.exe")]
    for key, value in dict(r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0,
                           cl_renderer="rdsp-rend2", fs_basepath=GAME, fs_homepath=home.parent,
                           fs_game="OpenJK", s_initsound=0, com_bootlogo=0, logfile=2).items():
        cmd += ["+set", key, str(value)]
    (run / "manifest.json").write_text(json.dumps(dict(
        argv=cmd, views=views, captures=receipts,
        binaries={f.name: digest(f) for f in run.iterdir() if f.suffix in (".dll", ".exe")},
        scenes={name: digest(SCENES / f"{name}.lightscene.json") for name in views},
    ), indent=2))
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,
                                     wShowWindow=subprocess.SW_HIDE)
    with (run / "stdout.log").open("w") as log:
        if args.perf:
            timed_sp(cmd, run, home, startup, log)
        else:
            subprocess.run(cmd, cwd=run, startupinfo=startup, stdout=log,
                           stderr=subprocess.STDOUT, timeout=1800, check=True)
    assert "EXPOSURE_DONE" in (home / "qconsole.log").read_text(errors="replace")
    for stem, capture in receipts.items():
        assert (home / "screenshots" / f"{stem}.tga").is_file(), stem
        assert (home / "screenshots" / f"exposure-{capture:06d}.pfm").is_file(), stem


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    parser.add_argument("--renderer", type=Path, default=BIN)
    parser.add_argument("--maps", nargs="+", default=list(POSES), choices=list(POSES))
    parser.add_argument("--camera", choices=("manual", "ordinary", "gameplay"), default="gameplay")
    parser.add_argument("--scene", choices=("legacy", "nogrid", "sh", "guard"), default="legacy")
    parser.add_argument("--input", choices=("valid", "missing", "broken", "badgrid", "mixed"), default="valid")
    parser.add_argument("--set", action="append", default=[])
    for switch in ("bake", "hdr", "debug", "reload", "perf", "transition"):
        parser.add_argument(f"--{switch}", action="store_true")
    args = parser.parse_args()
    if not args.label.isalnum():
        parser.error("Use an alphanumeric run label")
    if args.perf and (args.debug or args.hdr or sum(len(POSES[name]) for name in args.maps) != 1):
        parser.error("Use one pose for performance runs and disable readback")
    if args.transition and (not args.debug or "t3_stamp" not in args.maps):
        parser.error("The controlled camera pan requires t3_stamp and --debug")
    views = {name: POSES[name] for name in args.maps}
    if args.bake:
        bake(views)
    else:
        run(args, views)


if __name__ == "__main__":
    main()
