"""08B hidden SP regression. Run as python -m tools.rend2.grid_runtime."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

import numpy as np

from projects.relighting import adaptive_grid as ag
from projects.relighting import adaptive_reader as cpu


def route(scene, folder):
    meta = json.loads((folder/"build.json").read_bytes())
    path = folder/"grid.sh1"
    if cpu.sha(path.read_bytes()) != meta["sidecar"]:
        raise ValueError("unexpected grid.sh1")
    layer = cpu.load(path, scene.identity, scene.layout, scene.coarse, meta["settings"])
    if layer is None:
        raise ValueError("bad pilot")
    reader = scene.reader(layer)
    points = []
    for zone in json.loads((folder/"routes.json").read_bytes()):
        points += [("control", p) for p in zone["points"]]
    for h, lookup in reader.levels:
        edges = []
        for lo in sorted(lookup):
            q = np.array(lo)
            for axis in ag.bg.AXES:
                if tuple(q+h*axis) not in lookup:
                    p = q+.5*h*(1+axis)
                    if scene.valid(p):
                        edges.append((p, axis))
        for p, axis in edges[::max(1, len(edges)//8)][:8]:
            for sign in (-1, 1):
                points.append(("seam", p+sign*.01*axis))
    result = []
    for kind, p in points:
        xyz = np.asarray(p, "f").astype(float)
        v = reader.sample(xyz)
        result.append([kind, xyz.tolist(), None if v is None else v[:27].tolist()])
    return result


def prepare(root, pilots, out):
    files = ag.bg.bsp.archive_view()
    manifest = ag.verify(root, files)
    records = {}
    for name in ag.PILOTS:
        folder = pilots/name/"lighting"
        scene = ag.Scene(name, root, pilots, files, None, manifest)
        records[name] = route(scene, folder)
    (out/"oracle.json").write_bytes(cpu.encode(records))


def package(pilots, home, maps, case):
    with zipfile.ZipFile(home/"zz_sh08b.pk3", "x") as archive:
        for m in maps:
            archive.write(pilots/(m+".lightscene.json"), "maps/"+m+".lightscene.json")
            folder = pilots/m/"lighting"
            for ext in ("json", "rho", "pos", "bin", "sh1"):
                src = folder/("grid."+ext)
                data = src.read_bytes()
                if ext == "sh1" and case == "bad":
                    if m == "t3_hevil":
                        continue
                    if m == "t3_stamp":
                        data = data[:-1]
                    else:
                        obj = json.loads(data)
                        del obj["sha256"]
                        if m == "vjun2":
                            obj["inputs"]["base"] = "0"*64
                        else:
                            obj["nodes"][0][6] = 1e20
                        data = ag.pack(obj)
                archive.writestr("maps/"+m+"/lighting/"+src.name, data)


def commands(name, case, records):
    c = ["set helpUsObi 1", "fixedtime 16", "devmap "+name, "wait 200", "set helpUsObi 1",
         "fixedtime 16", "cam_disable", "lock_disable", "exitview", "god", "notarget",
         "cg_draw2D 0", "cg_thirdPerson 1", "cg_thirdPersonRange 40", "cg_thirdPersonVertOffset -12",
         "cg_thirdPersonCameraDamp 1", "cg_thirdPersonTargetDamp 1", "cg_thirdPersonHorzOffset 0",
         "fx_freeze 2", "r_captureShaderTime 1000", "wait 12", "echo BEGIN_"+name, "r_lightSceneInfo"]
    if case in ("cross", "cross-edge", "cross-area"):
        # The original strafe follows the shadow. Cross it along Y instead.
        c += ["noclip", "setviewpos 512 439 1860 90 0", "wait 4", "noclip", "wait 90",
              "g_speed 50", "r_lightSceneIsolate 3", "r_lightSceneMeter 35", "wait 12",
              "screenshot_tga before", "wait 4", "echo CROSS_BEGIN", "r_lightSceneGridTrace 1",
              "wait 16", "+forward", "wait 180", "-forward", "wait 24", "screenshot_tga after",
              "+back", "wait 240", "-back", "wait 24", "r_lightSceneGridTrace 0",
              "echo CROSS_END", "r_lightSceneMeter 0", "r_lightSceneIsolate 0"]
    elif case in ("bad", "routes", "smoke"):
        c += ["r_lightSceneGridTrace 1"]
        if case == "routes":
            points = [p for _, p, _ in records[name]]
        else:
            points = ag.PILOTS[name]
        for seq in (points, points[::-1]):
            for p in seq:
                c.append("r_lightSceneInfo "+" ".join(map(str, p)))
        c += ["r_lightSceneGridTrace 0", "r_lightSceneReload", "wait 6", "r_lightSceneInfo"]
    else:
        for i, (x, y, z) in enumerate(ag.PILOTS[name]):
            yaw = 90 if i else 270
            tag = name+str(i)
            c += ["noclip", f"setviewpos {x} {y} {z+58} {yaw} 0", "wait 4", "noclip", "wait 90",
                  "viewpos", "r_lightSceneIsolate 3", "r_lightSceneMeter 35", "wait 12",
                  "echo CLOTH_"+tag, "wait 24", "+moveright", "wait 12", "-moveright", "wait 16",
                  "+moveleft", "wait 12", "-moveleft", "wait 24", "echo END_CLOTH",
                  "r_lightSceneMeter 0", "r_lightSceneIsolate 0", "wait 8", "screenshot_tga "+tag, "wait 4"]
        c += ["npc spawn stormtrooper", "wait 24", "d_npcfreeze 1", "wait 120",
              "r_lightSceneGridTrace 1", "wait 6", "r_lightSceneGridTrace 0",
              "wait 32", "echo PERF_BEGIN", "r_particleProfile 2", "developer 1", "r_particleTest profile-reset", "developer 0",
              "r_speeds 100", "r_lightSceneGridProfile 1", "wait 480", "r_speeds 0",
              "r_lightSceneInfo", "r_lightSceneGridProfile 0", "developer 1", "r_particleTest profile-dump", "developer 0",
              "r_particleProfile 0", "echo PERF_END"]
    return c+["echo END_"+name, "fx_freeze 0"]


def run(pilots, out, case, *, map_names=None, executable_dir=Path("build/msvc/Release"),
        make_commands=commands, install=package, overrides=None, basepath=None):
    folder = out/case
    home = folder/"home/base"
    home.mkdir(parents=True, exist_ok=False)
    maps = map_names or (list(ag.PILOTS) if case in ("routes", "bad") else ["t3_hevil"])
    records = json.loads((out/"oracle.json").read_bytes()) if case == "routes" else {}
    install(pilots, home, maps, case)
    for f in ("openjk_sp.x86_64.exe", "rend2_glslc.exe", "jagamex86_64.dll", "SDL2.dll",
              "rdsp-rend2_x86_64.dll"):
        src = Path("lib/SDL2/bin/x64") if f == "SDL2.dll" else executable_dir
        shutil.copy2(src/f, home if f.startswith("jagame") else folder)
    cfg = dict(r_mode=-1, r_customwidth=416, r_customheight=234, r_swapInterval=0,
               com_maxfps=90, com_maxfpsMinimized=90, com_maxfpsUnfocused=90, in_mouse=0, in_nograb=1,
               r_hdr=1, r_toneMap=1, r_linearLighting=1, r_overBrightBits=0, r_pbrPhysical=1,
               r_cameraMode=1, r_cameraAperture=8, r_cameraISO=100, r_cameraShutterSeconds=.016,
               r_autoExposure=0, r_gameplayAutoExposure=0, r_lightScene=2, r_lightSceneGrid=int(case!="off"),
               r_lightSceneGridGuard=0, r_lightSceneGridSunEdge=int(case in ("routes", "edge", "cross-edge", "area", "cross-area")),
               r_lightSceneGridSunArea=int(case in ("area", "cross-area")),
               r_lightSceneGridRefine=int(case not in ("off", "base")),
               r_entityLightGrid=2, r_entityLightProbes=1, r_ltcAreaLights=0, r_characterLighting=0,
               r_emitterLightProbes=0, r_sunlightMode=0, r_forceSun=0, r_motionBlur=0, r_picmip=2,
               r_shaderProgramLazy=1, r_shaderProgramCache=1, r_shaderCompileProcesses=0,
               con_notifytime=-1, cg_fov=80, developer=0)
    cfg.update(overrides or {})
    (home/"openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k,v in cfg.items()))
    intro = ["wait 10"]
    for m in maps:
        (home/(m+".cfg")).write_text("\n".join(make_commands(m, case, records))+"\n")
        intro += ["exec "+m+".cfg", "wait 5"]
    (home/"autoexec_sp.cfg").write_text("\n".join(intro+["echo SH_DONE", "quit"])+"\n")
    cmd = [str(folder/"openjk_sp.x86_64.exe")]
    for k,v in dict(r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0, cl_renderer="rdsp-rend2",
                    fs_basepath=basepath or ag.bg.bsp.BASE.parent, fs_homepath=home.parent, s_initsound=0,
                    com_bootlogo=0, logfile=2).items():
        cmd += ["+set", k, str(v)]
    si = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    with (folder/"stdout.txt").open("w") as f:
        subprocess.run(cmd, cwd=folder, startupinfo=si, stdout=f, stderr=subprocess.STDOUT,
                       timeout=600, check=True)
    log = (home/"qconsole.log").read_text(errors="replace")
    if "SH_DONE" not in log:
        raise RuntimeError("incomplete "+case)
    print(case, set(re.findall("GridRefine (.*)", log)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pilots", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--root", type=Path, default=Path("build/relighting/rooms4"))
    parser.add_argument("--cases", nargs="+", choices=["smoke", "bad", "routes", "off", "base", "fine", "edge", "cross", "cross-edge", "area", "cross-area"],
                        default=["routes", "bad", "off", "base", "fine"])
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    if "routes" in args.cases:
        prepare(args.root, args.pilots, out)
    for case in args.cases:
        run(args.pilots, out, case)
