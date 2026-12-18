"""Hidden SP-only grid regression. Use a separate seeded test game DLL."""
import argparse
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import zipfile

POSES = {"t3_bounty": ["-664 264 540 0 12", "-7328 -200 -224 225 -12", "-664 264 540 0 12"],
         "t3_stamp": ["-7628 -48 160 180 -12", "-4836 1088 584 315 -12"]}


def capture(a, mode, grid, physical, missing=0, unguarded=False):
    run = a.out/f"scene{mode}-grid{grid}-pbr{physical}-missing{int(missing)}"
    if unguarded:
        run = run.with_name(run.name+"-unguarded")
    home = run/"home/base"
    home.mkdir(parents=True)
    for name, src in [("openjk_sp.x86_64.exe", a.engine), ("rdsp-rend2_x86_64.dll", a.bin),
                      ("jagamex86_64.dll", a.bin), ("SDL2.dll", Path("lib/SDL2/bin/x64")),
                      ("rend2_glslc.exe", a.bin)]:
        shutil.copy2(src/name, home if name.startswith("jagame") else run)
    cfg = ["wait 10"]
    root = a.grid_root
    with zipfile.ZipFile(home/"zz_grid_test.pk3", "x", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for name, poses in POSES.items():
            scene = root/f"maps/{name}.lightscene.json"
            if missing == 3:
                data = re.sub(rb'("specular"\s*:\s*)true', rb'\g<1>false', scene.read_bytes(), count=1)
                assert data != scene.read_bytes()
                z.writestr(scene.relative_to(root).as_posix(), data)
            else:
                z.write(scene, scene.relative_to(root))
            if missing != 1:
                leaves = ["grid.bin", "grid.rho", "grid.json"]
                if json.loads((root/f"maps/{name}/lighting/grid.json").read_bytes())["version"] == 2:
                    leaves.append("grid.pos")
                for leaf in leaves:
                    p = root/f"maps/{name}/lighting"/leaf
                    if (missing == 4 and leaf == "grid.pos") or (
                            missing == 2 and leaf == ("grid.rho" if name == "t3_bounty" else "grid.bin")):
                        data = bytearray(p.read_bytes())
                        if missing == 4:
                            # A well-formed replacement must still fail the digest.
                            data[:16] = bytes(16) if any(data[:16]) else struct.pack("<3fI", 1, 0, 0, 1)
                        else:
                            data[-1] ^= 1
                        z.writestr(p.relative_to(root).as_posix(), data)
                    else:
                        z.write(p, p.relative_to(root))
            cfg += ["set helpUsObi 1", "fixedtime 16", f"devmap {name}", "wait 240",
                    "set helpUsObi 1", "fixedtime 16", "r_captureShaderTime 1000", "cam_disable",
                    "lock_disable", "exitview", "god", "notarget", "noclip", "cg_draw2D 0",
                    "cg_thirdPerson 1", "cg_thirdPersonRange 90", "con_notifytime -1", "fx_freeze 2",
                    "wait 10", "r_lightSceneInfo"]
            for j, pose in enumerate(poses):
                cfg += ["cam_disable", f"setviewpos {pose}", "wait 45", f"setviewpos {pose}", "wait 12",
                        "r_lightSceneInfo", f"screenshot_tga {name}-{j}", "wait 8"]
                if j < 2:
                    cfg += ["r_lightSceneReload", "wait 8"]
            if a.guard and name == "t3_stamp" and not missing:
                cfg += ["r_speeds 100"]
                for i in range(65):
                    xyz = [-7628+2792*i/64, -48+1136*i/64, 136+424*i/64]
                    cfg += [f"setviewpos {xyz[0]} {xyz[1]} {xyz[2]+24} 22 0",
                            "r_lightSceneInfo "+" ".join(map(str, xyz)), "wait 1"]
                cfg += ["r_speeds 0"]
    (home/"autoexec_sp.cfg").write_text("\n".join(cfg+["echo GRID_DONE", "quit"])+"\n")
    settings = dict(in_mouse=0, in_nograb=1, r_swapInterval=0, com_maxfps=90, com_maxfpsUnfocused=90,
                    com_maxfpsMinimized=90, r_mode=-1, r_customwidth=512, r_customheight=288,
                    r_hdr=1, r_toneMap=1, r_linearLighting=1, r_pbrPhysical=physical,
                    r_cameraMode=1, r_cameraAperture=8, r_cameraISO=100, r_cameraShutterSeconds=.016,
                    r_cameraExposure=0, r_autoExposure=0, r_gameplayAutoExposure=0,
                    r_sunlightMode=0, r_forceSun=0, r_atmosphere=0, r_diffuseIBL=0, r_ssgi=0,
                    r_ltcAreaLights=0, r_lightScene=mode, r_lightSceneGrid=grid, r_shaderProgramLazy=1,
                    r_shaderProgramCache=1, r_motionBlur=0, r_picmip=2, r_entityLightGrid=2,
                    r_entityLightProbes=1, r_characterLighting=0, r_emitterLightProbes=0)
    if a.guard:
        settings["r_lightSceneGridGuard"] = int(not unguarded)
    (home/"openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k, v in settings.items()))
    cmd = [str(run/"openjk_sp.x86_64.exe")]
    for k, v in dict(fs_basepath=a.base.parent, fs_homepath=home.parent, cl_renderer="rdsp-rend2",
                     r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0, s_initsound=0,
                     com_bootlogo=0, logfile=2).items():
        cmd += ["+set", k, str(v)]
    with (run/"process.log").open("w") as log:
        subprocess.run(cmd, cwd=run, stdout=log, stderr=subprocess.STDOUT, timeout=900, check=True,
                       startupinfo=subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0))
    log = (home/"qconsole.log").read_text(errors="replace")
    if "GRID_DONE" not in log or len(list((home/"screenshots").glob("*.tga"))) != 5:
        raise RuntimeError(home)
    if mode == 2 and grid:
        if set(re.findall(r"generation=(\d+) bsp=", log)) != set("123456"):
            raise RuntimeError("two reloads required per map")
        if missing:
            reason = "hash mismatch" if missing >= 2 else "VFS open/length error"
            if reason not in log or "L2-or-legacy" in log:
                raise RuntimeError(home)
        elif a.guard and not unguarded:
            probes = re.findall(r"Grid probe .*?weight=(\d)", log)
            if len(probes) != 65 or probes[0] != "1" or probes[-1] != "0":
                raise RuntimeError(("unexpected entrance/workshop decision", probes))
        elif not all(re.search(k+r"=[1-9]", log) for k in ("characters", "models", "brushFallback", "blocked", "styles")):
            raise RuntimeError(home)
    elif "LightScene grid world=" in log:
        raise RuntimeError("grid active without opt-in")
    print(run, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("out", "engine", "bin"):
        parser.add_argument("--"+key, type=lambda p: Path(p).resolve(), required=True)
    parser.add_argument("--base", type=Path, default=Path(r"C:\Program Files (x86)\Steam\steamapps\common\Jedi Academy\GameData\base"))
    parser.add_argument("--rooms", action="store_true", help="alternate bounty interior views")
    parser.add_argument("--guard", action="store_true", help="test calibrated receiver selection and SHA")
    parser.add_argument("--grid-root", type=Path, default=Path("build/relighting/lightscene"))
    args = parser.parse_args()
    if args.guard:
        capture(args, 2, 1, 0)
        if json.loads((args.grid_root/"maps/t3_stamp/lighting/grid.json").read_bytes())["version"] == 2:
            capture(args, 2, 1, 0, 4)
        else:
            capture(args, 2, 0, 0)
            capture(args, 2, 1, 0, unguarded=True)
            capture(args, 2, 1, 0, 3)
        raise SystemExit(0)
    if args.rooms:
        POSES["t3_bounty"][1:] = ["-6956 300 64 0 -12", "-8392 56 -296 135 -12"]
        capture(args, 2, 1, 0)
        capture(args, 0, 0, 0)
        raise SystemExit(0)
    for variant in [(2, 1, 0), (0, 1, 0), (2, 1, 0, 1), (2, 1, 1), (2, 0, 1), (1, 1, 0), (0, 0, 0), (2, 1, 0, 2)]:
        capture(args, *variant)
    for physical, legacy in [(0, "scene0-grid0-pbr0-missing0"), (1, "scene2-grid0-pbr1-missing0")]:
        for name in POSES:
            shot = Path("home/base/screenshots")/f"{name}-0.tga"
            if (args.out/legacy/shot).read_bytes()[18:] == (args.out/f"scene2-grid1-pbr{physical}-missing0"/shot).read_bytes()[18:]:
                raise RuntimeError(("no visible change", name, physical))
    for ref in (args.out/"scene0-grid0-pbr0-missing0/home/base/screenshots").glob("*.tga"):
        for case in ("scene0-grid1-pbr0-missing0", "scene1-grid1-pbr0-missing0",
                     "scene2-grid1-pbr0-missing1", "scene2-grid1-pbr0-missing2"):
            if ref.read_bytes()[18:] != (args.out/case/"home/base/screenshots"/ref.name).read_bytes()[18:]:
                raise RuntimeError((case, ref))
