"""Replay the SH8 style audit in a private, hidden single-player VFS."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
from zipfile import ZipFile

from projects.relighting.sh8_styles import CONTROL, MAPS, digest, require


RECEIVERS = {
    "kor1": [CONTROL, (-3052.75, 2707.25, -2968), (-3052.75, 2451.25, -2760)],
    "kor2": [(14035.25, 1363.25, -3128), (14483.25, -492.75, -3108.75)],
    "t3_bounty": [(-7916.75, -364.75, -264)],
    "t3_stamp": [(-4140.75, 1107.25, 88), (-4012.75, 1107.25, 88)],
    "t1_fatal": [(211.25, -2348.75, 4536)],
}


def xyz(point):
    return " ".join(f"{x:.9g}" for x in point)


def queries(points):
    return ["r_lightSceneInfo " + xyz(p) for p in points]


def route(point, layout, axis):
    origin, step = layout["origin"][axis], layout["step"][axis]
    boundary = origin + round((point[axis]-origin)/step)*step
    points = []
    for d in (-8, -2, -.125, 0, .125, 2, 8):
        other = list(point)
        other[axis] = boundary + d
        points.append(other)
    return points


def receiver_commands(name, layout):
    config = ["r_captureShaderTime 1000", "r_lightSceneIsolate 3"]
    for i, point in enumerate(RECEIVERS[name]):
        x, y, z = point
        # The command subtracts 25 and TeleportPlayer raises the player by 1.
        config += [f"setviewpos {xyz((x,y,z+24))} 90 0", "wait 16"]
        for opt in (0, 1):
            config += [f"r_lightSceneGridEmptyStyles {opt}", "r_lightSceneGridTrace 1",
                       f"echo RECEIVER_{i}_{opt}_BEGIN", *queries([point]), "wait 2",
                       "r_lightSceneGridTrace 0"]
            if opt:
                config += ["r_lightSceneGridTrace 1", f"echo PATH_{i}_BEGIN",
                           *queries(route(point, layout, 0) + route(point, layout, 1)),
                           f"echo PATH_{i}_END", "r_lightSceneGridTrace 0"]
            for dynamic in (0, 1):
                config += [f"r_dynamiclight {dynamic}", "wait 8",
                           f"echo DYNAMIC_{i}_{opt}_{dynamic}_BEGIN", "r_lightSceneMeter 35",
                           "wait 16", f"screenshot_tga {name}_r{i}_{opt}_{dynamic}", "wait 12",
                           "r_lightSceneMeter 0", f"echo DYNAMIC_{i}_{opt}_{dynamic}_END"]
            if name == "kor1" and i == 1 and opt:
                config += ["echo MOTION_BEGIN", "r_lightSceneMeter 35"]
                for step, (px, py, pz) in enumerate(route(point, layout, 0)):
                    position = xyz((px, py, pz+24))
                    config += [f"setviewpos {position} 90 0", "wait 8",
                               f"echo MOTION_STEP_{step}", "wait 10"]
                config += ["r_lightSceneMeter 0", "echo MOTION_END"]
            config += [f"echo RECEIVER_{i}_{opt}_END"]
    return config + ["r_captureShaderTime -1", "r_lightSceneIsolate 0"]


def commands(name, item, layout, receivers=False):
    points = item["probes"]
    first_live = points[1 if name == "kor1" else 0]
    focus = points[-1]
    target = ""
    if item["switches"]:
        switch = {"t3_bounty": "bomb6_Lightson", "t3_stamp": "boom3", "t1_fatal": "Hall_Firelight"}[name]
        require(switch in {e["targetname"] for e in item["switches"].values()}, name + " switch")
        target = "use " + switch
    # A coordinate query and a rendered character have independent origins.
    place = f"setviewpos {xyz((focus[0], focus[1], focus[2]+24))} 90 0"
    paths = [p for axis in range(3) for p in route(focus, layout, axis)]
    if name == "kor1":
        paths += [[CONTROL[0], CONTROL[1], z] for z in (-2817, -2816, -2815, -2780, -2728,
                                                        -2700, -2689, -2688, -2687)]
    fields = [tuple(map(float, p.split(","))) for p,(live, _) in item["points"].items() if not live]
    config = ["set helpUsObi 1", "fixedtime 16", "devmap " + name, "wait 120", "set helpUsObi 1",
              "fixedtime 16", "cam_disable", "lock_disable", "exitview", "god", "notarget",
              "cg_draw2D 0", "cg_thirdPerson 1", "cg_thirdPersonRange 74",
              "cg_thirdPersonVertOffset -8", "cg_thirdPersonCameraDamp 1",
              "cg_thirdPersonTargetDamp 1", "d_npcfreeze 1", "noclip", place, "wait 24",
              "echo BEGIN_" + name]
    for opt in (0, 1):
        config += [f"r_lightSceneGridEmptyStyles {opt}", f"echo PROBES_{opt}_BEGIN",
                   "r_lightSceneGridTrace 1", *queries(points + paths),
                   f"echo FIELD_{opt}_BEGIN", *queries(fields), f"echo FIELD_{opt}_END",
                   "r_lightSceneGridTrace 0", f"echo PROBES_{opt}_END"]
        config += [f"echo PROFILE_{opt}_BEGIN", "r_lightSceneGridProfile 1", "wait 60",
                   "r_lightSceneInfo", "r_lightSceneGridProfile 0", f"echo PROFILE_{opt}_END",
                   f"echo METER_{opt}_BEGIN", "r_lightSceneIsolate 3", "r_lightSceneMeter 35",
                   "wait 25", f"screenshot_tga {name}_{opt}", "wait 8",
                   "r_lightSceneMeter 0", "r_lightSceneIsolate 0", f"echo METER_{opt}_END"]
    config += ["echo CURVE_BEGIN", "r_lightSceneGridTrace 1"]
    if target:
        config += queries([first_live]) + [target, "wait 15"] + queries([first_live])
        config += [target, "wait 15"] + queries([first_live])
    else:
        for _ in range(24):
            config += queries([first_live]) + ["wait 3"]
    config += ["r_lightSceneGridTrace 0", "echo CURVE_END"]
    if receivers:
        config += receiver_commands(name, layout)
    return config + ["echo END_" + name]


def run(work, binaries, case, names, receivers=False):
    package = work/"package"
    paths = {n: package/f"maps/{n}/lighting" for n in names}
    folder = "sp-stock" if case == "stock" else case
    out = work/(folder + "-receivers" if receivers else folder)
    out.mkdir()
    home = out/"home/base"
    home.mkdir(parents=True)
    warm = work/"sh/home/base/glslcache"
    if not warm.is_dir():
        warm = work/"before-minimum/sh/home/base/glslcache"
    if warm.is_dir() and warm != home/"glslcache":
        shutil.copytree(warm, home/"glslcache")
    items = json.loads((work/"probes.json").read_text(encoding="utf-8"))
    audit = json.loads((work/"audit.json").read_text(encoding="utf-8"))
    stock = work/"stock"
    with ZipFile(stock/"base/assets0.pk3") as bsp:
        for name in names:
            require(digest(bsp.read(f"maps/{name}.bsp")) == audit["maps"][name]["bsp"], name + " BSP")
    for name, path in paths.items():
        dest = home/f"maps/{name}/lighting"
        dest.mkdir(parents=True)
        if case != "stock":
            scene_name = Path(f"maps/{name}.lightscene.json")
            os.link(package/scene_name, home/scene_name)
            for member in path.iterdir():
                if member.suffix == ".od2" and case != "od2":
                    continue
                if member.suffix == ".sh1" and case == "base":
                    continue
                os.link(member, dest/member.name)
        layout = json.loads((path/"grid.json").read_bytes())
        (home/(name+".cfg")).write_text("\n".join(commands(name, items[name], layout, receivers)) + "\n")
    for f in ("openjk_sp.x86_64.exe", "rend2_glslc.exe", "jagamex86_64.dll", "SDL2.dll",
              "rdsp-rend2_x86_64.dll"):
        src = Path("lib/SDL2/bin/x64") if f == "SDL2.dll" else binaries
        shutil.copy2(src/f, home if f.startswith("jagame") else out)
    settings = dict(
        r_mode=-1, r_customwidth=416, r_customheight=234, r_swapInterval=0, in_mouse=0,
        in_nograb=1, r_hdr=1, r_toneMap=1, r_linearLighting=1, r_overBrightBits=0,
        r_pbrPhysical=1, r_cameraMode=1, r_cameraAperture=8, r_cameraISO=100,
        r_cameraShutterSeconds=.016, r_autoExposure=0, r_gameplayAutoExposure=0,
        r_lightScene=2, r_lightSceneGrid=int(case != "stock"),
        r_lightSceneGridGuard=0, r_lightSceneGridTrace=0, r_lightSceneGridRefine=1,
        r_lightSceneGridVisibilityFirst=1, r_lightSceneGridRecovery=1, r_lightSceneGridOcclusion=1,
        r_lightSceneGridDetail=1, r_lightSceneGridHalf=1, r_lightSceneGridRect=1,
        r_lightSceneGridSunEdge=1, r_lightSceneGridSunArea=1, r_lightSceneGridSparseLevels=1,
        r_lightSceneObjectDirect=int(case == "od2"), r_lightSceneObjectDirectAdaptive=1,
        r_lightSceneObjectDirectCampaign=1, r_lightSceneObjectSpotPCSS=1,
        r_lightSceneObjectSunDisk=1, r_lightSceneObjectShadowStabilize=1,
        r_lightSceneLocal=1, r_lightSceneDirectional=1, r_lightSceneCookies=1,
        r_lightSceneFogScaleEnable=1, r_ltcAreaLights=1, r_ltcAutoAreaLights=1,
        r_forwardPlus=1, r_forwardPlusMaxShadowLights=8, r_dynamiclight=1, r_dlightMode=2,
        r_depthPrepass=1, r_sunlightMode=2, r_sunShadowMode=1, r_forceSun=1, r_shadows=2,
        r_spotLights=1, r_spotLightShadows=1, r_spotLightCookies=2, r_specularMapping=1,
        r_shadowCascadeZFar=480, r_shadowCascadeZBias=-2, r_shadowCascadeBlend=.25,
        r_entityLightGrid=2, r_entityLightProbes=1, r_emitterLightProbes=0, r_characterLighting=0,
        r_lightReconUse=0, r_motionBlur=0, r_picmip=2, r_shaderProgramLazy=1,
        r_shaderProgramCache=1, r_shaderCompileProcesses=0, con_notifytime=-1,
        com_maxfps=60, com_maxfpsMinimized=60, com_maxfpsUnfocused=60,
    )
    (home/"openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k,v in settings.items()))
    preload = ["wait 10", *[f"exec {n}.cfg" for n in names], "wait 18", "echo STYLES_DONE", "quit"]
    (home/"autoexec_sp.cfg").write_text("\n".join(preload) + "\n")
    cmd = [str(out/"openjk_sp.x86_64.exe")]
    for key, val in dict(r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0,
                         cl_renderer="rdsp-rend2", fs_basepath=stock, fs_homepath=home.parent,
                         s_initsound=0, com_bootlogo=0, logfile=2).items():
        cmd += ["+set", key, str(val)]
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    with (out/"stdout.txt").open("w") as log:
        subprocess.run(cmd, cwd=out, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW,
                       stdout=log, stderr=subprocess.STDOUT, timeout=600, check=True)
    log = (home/"qconsole.log").read_text(errors="replace")
    require("STYLES_DONE" in log and all("END_" + n in log for n in names), case + " incomplete SP")
    print(case, "complete", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("binaries", type=Path)
    parser.add_argument("--case", choices=("stock", "sh", "od2", "base"), required=True)
    parser.add_argument("--maps", nargs="+", choices=MAPS, default=list(MAPS))
    parser.add_argument("--receivers", action="store_true")
    args = parser.parse_args()
    run(args.work.resolve(), args.binaries.resolve(), args.case, args.maps, args.receivers)


if __name__ == "__main__":
    main()
