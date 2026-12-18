"""Hidden SP only. Run from the project root with the existing pass2 review scenes."""
import argparse
from pathlib import Path
import subprocess
import zipfile
import shutil

ROOT = Path("build/relighting/motion").resolve()
GAME = Path("C:/Program Files (x86)/Steam/steamapps/common/Jedi Academy/GameData")
BIN = Path("build/msvc/Release")
POSES = {"t3_hevil": [(512,-704,-758,270), (512,448,1802,90)],
         "t3_stamp": [(-7628,-48,136,180), (-4836,1088,560,0)]}


def bake():
    from projects.relighting import bake_grid as bg
    bg.ROOT = ROOT.parent/"pass2/review/maps"
    files = bg.bsp.archive_view()
    for m, poses in POSES.items():
        points = [[x+i,y+j,z+k] for x,y,z,_ in poses for i in range(-128,129,64)
                  for j in range(-128,129,64) for k in (-100,0,80)]
        bg.generate(m, files, True, pilot_points=points, output=ROOT/"maps")


def run(renderer, label, mode, auto, isolate=None, snapshots=False, matte=False):
    home = ROOT/"home/base"
    home.mkdir(parents=True, exist_ok=True)
    for f in ("openjk_sp.x86_64.exe","rend2_glslc.exe","jagamex86_64.dll","SDL2.dll","rdsp-rend2_x86_64.dll"):
        source = renderer if f.startswith("rdsp") else Path("lib/SDL2/bin/x64") if f.startswith("SDL") else BIN
        shutil.copy2(source/f,home if f.startswith("jagame") else ROOT)
    with zipfile.ZipFile(home/"zz_motion.pk3","w") as z:
        for p in (ROOT/"maps").rglob("*"):
            if p.is_file():
                z.write(p,p.relative_to(ROOT))
    cfg = dict(r_mode=-1,r_customwidth=416,r_customheight=234,r_swapInterval=0,
               com_maxfps=90,com_maxfpsMinimized=90,com_maxfpsUnfocused=90,in_mouse=0,in_nograb=1,
               r_hdr=1,r_toneMap=1,r_linearLighting=1,r_overBrightBits=0,r_pbrPhysical=1,
               r_cameraMode=1+auto,r_cameraAperture=8,r_cameraISO=100,r_cameraShutterSeconds=.016,
               r_autoExposure=auto,r_gameplayAutoExposure=auto,r_lightScene=2,r_lightSceneGrid=int(mode>0),
               r_lightSceneGridGuard=int(mode==2),r_entityLightGrid=2,r_entityLightProbes=1,
               r_ltcAreaLights=0,r_characterLighting=0,r_emitterLightProbes=0,r_sunlightMode=0,
               r_forceSun=0,r_motionBlur=0,r_picmip=2,r_shaderProgramLazy=1,r_shaderProgramCache=1,
               r_shaderCompileProcesses=0,con_notifytime=-1,cg_fov=80)
    if matte:
        cfg.update(r_specularMapping=0, r_cubeMapping=0, r_dynamiclight=0,
                   r_ssao=0, r_diffuseIBL=0, r_ssgi=0, cg_shadows=0)
    if label.startswith("shadowoff"):
        cfg["cg_shadows"] = 0
    (home/"openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k,v in cfg.items()))
    intro = ["wait 10"]
    for m,poses in POSES.items():
        c = ["set helpUsObi 1","fixedtime 16","devmap "+m,"wait 240","set helpUsObi 1",
             "fixedtime 16","cam_disable","lock_disable","exitview","god","notarget",
             "cg_draw2D 0","cg_thirdPerson 1","cg_thirdPersonRange 80","cg_thirdPersonVertOffset -12",
             "cg_thirdPersonCameraDamp 1","cg_thirdPersonTargetDamp 1","cg_thirdPersonHorzOffset 0","fx_freeze 2",
             "r_captureShaderTime 1000","wait 12"]
        if isolate is not None and label.startswith("match"):
            # Distance measured at the last clipped frame on the lower walk.
            c.append("cg_thirdPersonRange 59.875")
        if isolate is not None and label.startswith("near"):
            c.append("cg_thirdPersonRange 40")
        for i,(x,y,z,yaw) in enumerate(poses):
            tag = f"{m}{i}"
            c += ["echo PROBE_"+tag, "r_lightSceneGridTrace 1", f"r_lightSceneInfo {x} {y} {z}",
                  "r_lightSceneGridTrace 0","noclip",f"setviewpos {x} {y} {z+58} {yaw} 0",
                  "wait 4","noclip","wait 90","viewpos","echo WALK_"+tag,
                  "r_lightSceneGridTrace 1","r_lightSceneMeter 35","r_speeds 100",
                  "wait 4","+moveright","wait 32","-moveright","wait 36","+moveleft","wait 64",
                  "-moveleft","wait 36","+moveright","wait 54","-moveright","wait 75","viewpos",
                  "echo STOP_"+tag,"r_speeds 0",f"screenshot_tga {label}{tag}","wait 4",
                  "r_lightSceneInfo","r_lightSceneReload","wait 6","r_lightSceneInfo",
                  "r_lightSceneGridTrace 0","r_lightSceneMeter 0"]
            if isolate is not None:
                j = c.index("echo WALK_"+tag)
                c.insert(j+1, f"r_lightSceneIsolate {isolate}")
                c.append("r_lightSceneIsolate 0")
            if snapshots:
                # Keep exactly the original command durations. Two game ticks
                # per rendered frame on the fixedtime test installation.
                for offset,wait in enumerate((32,64)):
                    j = c.index(f"wait {wait}",c.index("echo WALK_"+tag))
                    shots = []
                    for k in range(5):
                        stem = f"{label}{tag}p{offset}{k}"
                        shots.extend(["echo SNAP_"+stem,"screenshot_tga "+stem,"wait 2"])
                    c[j:j+1] = (["wait 22"]+shots if offset==0 else shots+["wait 54"])
        if label.startswith("perf"):
            c = ["r_lightSceneGridTrace 0" if v.startswith("r_lightSceneGridTrace") else
                 "r_lightSceneMeter 0" if v.startswith("r_lightSceneMeter") else v for v in c]
        if label.startswith("shadowoff"):
            for i in range(len(poses)):
                j = c.index("wait 64",c.index("echo WALK_"+m+str(i)))
                c[j:j+1] = ["wait 32","screenshot_tga mid"+m+str(i),"wait 32"]
        (home/(m+".cfg")).write_text("\n".join(c+["fx_freeze 0"])+"\n")
        intro += ["exec "+m+".cfg","wait 5"]
    (home/"autoexec_sp.cfg").write_text("\n".join(intro+["echo MOTION_DONE","quit"])+"\n")
    cmd = [str(ROOT/"openjk_sp.x86_64.exe")]
    for k,v in dict(r_hiddenWindow=1,r_offscreenPresent=1,r_fullscreen=0,cl_renderer="rdsp-rend2",
                    fs_basepath=GAME,fs_homepath=home.parent,s_initsound=0,com_bootlogo=0,logfile=2).items():
        cmd += ["+set", k, str(v)]
    si = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,wShowWindow=subprocess.SW_HIDE)
    with (ROOT/"stdout.txt").open("w") as f:
        subprocess.run(cmd,cwd=ROOT,startupinfo=si,stdout=f,stderr=subprocess.STDOUT,timeout=900,check=True)
    log = ROOT/(label+".log")
    shutil.copy2(home/"qconsole.log",log)
    assert "MOTION_DONE" in log.read_text(errors="replace")
    print(label,flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--renderer",type=Path,default=BIN)
    p.add_argument("--bake",action="store_true")
    p.add_argument("--controls",action="store_true",help="isolate motion in a separate test home")
    p.add_argument("cases",nargs="*")
    a = p.parse_args()
    original = ROOT
    if a.bake:
        bake()
    for case in a.cases:
        assert case.isalnum() and case[-2] in "012" and case[-1] in "01"
        opts = {}
        if a.controls:
            prefix = case[:-2]
            folder = ("matchedView" if prefix.startswith("match") else
                      "viewtest" if prefix.startswith(("eye", "near")) else "isolate")
            ROOT = original/folder
            shutil.copytree(original/"maps", ROOT/"maps", dirs_exist_ok=True)
            flags = dict(base=0, skin=1, axes=2, pose=3, field=4, both=7, flat=8,
                         flatPose=11, cloth=8, clothPose=11, stills=0, eye=16, eyeBoth=23,
                         near=16, nearBoth=23, eyeFlat=27, eyePose=19,
                         match=16, matchPose=19, matchBoth=23, matchField=20)
            opts.update(isolate=flags[prefix],
                        snapshots=prefix in ("stills", "eye", "eyeBoth", "eyeFlat"),
                        matte=prefix.startswith("cloth"))
        run(a.renderer,case,int(case[-2]),int(case[-1]),**opts)
