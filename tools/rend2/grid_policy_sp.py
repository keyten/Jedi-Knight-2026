"""Compare LightScene policy modes in hidden SP using the exact rooms17 archive."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from zipfile import ZipFile

from sh8_styles_sp import route, xyz

ROOMS17 = "c114f5909be58048c4ae813ade121f686b6935a726ca5f778428a8d79e8d4e40"
POINTS = {
    "kor1": (0, 1), "kor2": (0, 1), "t2_dpred": (0,), "t3_bounty": (3, 4),
}
HALL = (211.25, -2348.75, 4536)
CONTROL = (-1280, -4528, 4568)


def position(point, yaw):
    x, y, z = point
    return f"setviewpos {xyz((x, y, z+24))} {yaw} 0"


def snapshot(label, point=None, yaw=0, shot=True):
    result = [f"echo GRID24_{label}_BEGIN"]
    if point is not None:
        result += [position(point, yaw), "wait 32", position(point, yaw), "wait 16"]
    result += ["r_lightSceneGridTrace 1"]
    if point is not None:
        result += ["r_lightSceneInfo " + xyz(point)]
    result += ["wait 8", "r_lightSceneGridTrace 0"]
    if shot:
        result += ["screenshot_tga " + label, "wait 2"]
    return result + [f"echo GRID24_{label}_END"]


def commands(name, layout, points, route_enabled):
    cmds = [f"devmap {name}", "wait 100", "set helpUsObi 1", "fixedtime 16", "cg_draw2D 0",
            "cg_thirdPerson 1", "cg_thirdPersonRange 74", "cg_thirdPersonVertOffset -8",
            "cg_thirdPersonCameraDamp 1", "cg_thirdPersonTargetDamp 1", "d_npcfreeze 1",
            "god", "notarget", "cam_disable", "lock_disable", "exitview"]
    if name == "kor2":
        cmds += snapshot("kor2_spawn")
    cmds += ["noclip"]
    for i, point in enumerate(points):
        cmds += snapshot(f"{name}_{i}", point)
    if route_enabled and name == "kor2":
        for i, p in enumerate(route(points[0], layout, 0)):
            cmds += snapshot(f"kor2_route_{i}", p)
        cmds += snapshot("kor2_turn", points[0], yaw=180)
        cmds += ["echo GRID24_PERF_BEGIN", "r_lightSceneGridProfile 2", "wait 100",
                 "r_lightSceneInfo", "r_lightSceneGridProfile 0", "echo GRID24_PERF_END"]
    if name == "t1_fatal":
        cmds += [position(HALL, 90), "wait 20"]
        cmds += snapshot("hall_before", HALL, yaw=90)
        cmds += ["r_lightSceneGridTrace 1", "r_lightSceneInfo " + xyz(CONTROL),
                 "r_lightSceneGridTrace 0", position((192, -1824, 4536), 90), "wait 10",
                 "noclip", "wait 160", "noclip"]
        cmds += snapshot("hall_after", HALL, yaw=90)
        cmds += ["r_lightSceneGridTrace 1", "r_lightSceneInfo " + xyz(CONTROL), "r_lightSceneGridTrace 0"]
    return cmds + [f"echo GRID24_MAP_COMPLETE_{name}"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path, help="SP19 directory containing install/base and settle")
    parser.add_argument("binaries", type=Path, help="SP19 binary directory")
    parser.add_argument("renderer", type=Path, help="Policy SP renderer DLL")
    parser.add_argument("game", type=Path, help="SP game DLL")
    parser.add_argument("out", type=Path)
    parser.add_argument("--policy", type=int, choices=(0, 1), required=True)
    parser.add_argument("--no-fx", action="store_true")
    parser.add_argument("--no-audit", action="store_true")
    parser.add_argument("--guard", action="store_true")
    parser.add_argument("--overlay", type=Path, help="Alternate grid layers in a private PK3")
    parser.add_argument("--maps", nargs="+", choices=(*POINTS, "t1_fatal"), default=(*POINTS, "t1_fatal"))
    args = parser.parse_args()
    base = args.campaign.resolve()/"install"
    pack = base/"base/zz_rooms17.pk3"
    with pack.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != ROOMS17:
            raise ValueError("rooms17 digest mismatch")
    out = args.out.resolve()
    home = out/"home/base"
    home.mkdir(parents=True, exist_ok=False)
    for name in ("openjk_sp.x86_64.exe", "SDL2.dll", "rend2_glslc.exe"):
        shutil.copy2(args.binaries/name, out)
    shutil.copy2(args.renderer, out/"rdsp-rend2_x86_64.dll")
    shutil.copy2(args.game, home/"jagamex86_64.dll")
    # Cache is copied into the private profile before use.
    warm = args.campaign/"settle/home/base/glslcache"
    if warm.is_dir():
        shutil.copytree(warm, home/"glslcache")
    if args.overlay:
        shutil.copy2(args.overlay, home/"zzzz_grid_policy24.pk3")
    cvars = dict(r_mode=-1, r_customwidth=640, r_customheight=360, r_swapInterval=0,
                 in_mouse=0, in_nograb=1, r_hdr=1, r_toneMap=1, r_linearLighting=1,
                 r_overBrightBits=0, r_pbrPhysical=1, r_specularMapping=1,
                 r_lightScene=2, r_lightSceneLocal=1, r_lightSceneCookies=1,
                 r_lightSceneGrid=1, r_lightSceneGridRefine=1, r_lightSceneGridSparseLevels=1,
                 r_lightSceneGridRecovery=1, r_lightSceneGridSunEdge=1, r_lightSceneGridSunArea=1,
                 r_lightSceneGridOcclusion=1, r_lightSceneGridDetail=1, r_lightSceneGridHalf=1,
                 r_lightSceneGridLowerBoundary=1, r_lightSceneGridEmptyStyles=1,
                 r_lightSceneGridRect=1, r_lightSceneObjectDirect=1, r_lightSceneObjectDirectAdaptive=1,
                 r_lightSceneObjectDirectCampaign=1, r_lightSceneObjectShadowStabilize=1,
                 r_lightSceneObjectSunDisk=1, r_lightSceneObjectSpotPCSS=1, r_lightSceneFogOwner=0,
                 r_lightSceneFog=1, r_lightSceneFogScaleEnable=1, r_lightSceneShadows=1,
                 r_ltcStaticShadows=2, r_entityLightGrid=2, r_entityLightProbes=1,
                 r_ltcAreaLights=1, r_ltcMaxLights=64, r_forwardPlus=1, r_dynamiclight=1,
                 r_dlightMode=2, r_spotLights=1, r_motionBlur=0, r_picmip=2,
                 r_shaderProgramLazy=1, r_shaderProgramCache=1, r_shaderCompileProcesses=0,
                 con_notifytime=-1, cg_fov=80, r_depthPrepass=1, r_volumetricFog=2,
                 r_volumetricAreaLights=1,
                 r_lightSceneGridAuthoritative=args.policy, r_lightSceneGridAudit=int(not args.no_audit),
                 r_lightSceneGridGuard=int(args.guard), r_lightSceneGridTrace=0, r_fxLights=int(not args.no_fx),
                 fx_freeze=2 if args.no_fx else 0, r_autoExposure=0, r_gameplayAutoExposure=0,
                 r_cameraMode=1, r_cameraAperture=8, r_cameraISO=100, r_cameraShutterSeconds=.016,
                 com_maxfps=120, com_maxfpsUnfocused=120,
                 com_maxfpsMinimized=120)
    (home/"openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k,v in cvars.items()))
    chain = ["wait 12", "set helpUsObi 1"]
    with ZipFile(pack) as archive:
        for name in args.maps:
            layout = json.loads(archive.read(f"maps/{name}/lighting/grid.json"))
            receipt = json.loads(archive.read(f"receipts/{name}.json"))
            points = [receipt["queries"][i] for i in POINTS.get(name, ())]
            (home/f"case_{name}.cfg").write_text("\n".join(commands(name, layout, points, not args.overlay))+"\n")
            chain += [f"exec case_{name}.cfg", "wait 6"]
    (home/"autoexec_sp.cfg").write_text("\n".join(chain+["echo GRID24_COMPLETE", "quit"])+"\n")
    cmd = [str(out/"openjk_sp.x86_64.exe")]
    for k,v in dict(r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0, cl_renderer="rdsp-rend2",
                    fs_basepath=base, fs_homepath=home.parent, s_initsound=0, com_bootlogo=0, logfile=2).items():
        cmd += ["+set", k, str(v)]
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    with (out/"stdout.txt").open("w") as log:
        subprocess.run(cmd, cwd=out, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW,
                       stdout=log, stderr=subprocess.STDOUT, timeout=900, check=True)
    log = (home/"qconsole.log").read_text(errors="replace")
    if ("GRID24_COMPLETE" not in log or "GridResult grid-disabled" in log
            or any(f"GRID24_MAP_COMPLETE_{m}" not in log for m in args.maps)):
        raise ValueError("incomplete hidden SP run")
    print(out)


if __name__ == "__main__":
    main()
