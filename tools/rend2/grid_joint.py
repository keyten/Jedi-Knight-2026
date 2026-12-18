"""Stock-world integration. Use only disposable hidden SP, never install generated files."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import zipfile

from grid_walk import BIN, GAME, ROOT

OUT = ROOT/"joint"
STOCK = ROOT.parent/"stage07/pass2/maps"
MAPS = "t3_stamp t3_byss yavin1 t2_rogue t3_bounty hoth3 taspir1 vjun2 vjun3 kor1".split()
FLAGS = "Local Cookies Reflections Fog Shadows Background Dome Directional Grid GridGuard BackgroundEV GridTrace Meter Isolate".split()


def pairs():
    rows = []
    for m in MAPS:
        scene = ROOT.parent/"pass2/review/maps"/(m+".lightscene.json")
        doc = json.loads(scene.read_bytes())
        folder = STOCK/m/"lighting"
        sha = hashlib.sha256(scene.read_bytes()).hexdigest()
        row = dict(map=m,scene=sha,bsp=doc["bspSha256"],sources=len(doc["sources"]))
        if (folder/"grid.json").exists():
            grid = json.loads((folder/"grid.json").read_bytes())
            assert grid["sceneSha256"]==sha and grid["bspSha256"]==row["bsp"]
            for kind,ext in zip(("array","material","placement"),("bin","rho","pos")):
                row[kind] = hashlib.sha256((folder/("grid."+ext)).read_bytes()).hexdigest()
                assert row[kind]==grid[kind+"Sha256"]
            row["manifest"] = hashlib.sha256((folder/"grid.json").read_bytes()).hexdigest()
        else:
            assert any("fxEntity" in s["origin"] and s["channels"]["objects"] for s in doc["sources"])
        rows.append(row)
    with (OUT/"pairs.csv").open("w",newline="") as f:
        w = csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)


def capture(case,renderer,game):
    assert case.isalnum()
    home = OUT/"home/base"
    home.mkdir(parents=True,exist_ok=True)
    room = case in ("room","noSSR","noRoom","noCube","wet","wetOff")
    maps = ["hoth3"] if room else ["t2_rogue"] if case=="direct" else MAPS if case=="all" else ["t3_stamp","hoth3"] if case in ("lit","nofog","noshadow","nogrid","regular") else ["t3_stamp"]
    for f in ("openjk_sp.x86_64.exe","rend2_glslc.exe","jagamex86_64.dll","SDL2.dll","rdsp-rend2_x86_64.dll"):
        src = (renderer if case not in ("reference","beforeMissing") else BIN) if f.startswith("rdsp") else (
            Path("lib/SDL2/bin/x64") if f.startswith("SDL") else game if f.startswith("jagame") else BIN)
        shutil.copy2(src/f,home if f.startswith("jagame") else OUT)
    with zipfile.ZipFile(home/"zz_joint.pk3","w") as z:
        for m in maps:
            if case=="direct":
                # Read-only, pre-existing two-light test fixture. Never mask stock files here.
                source = Path("build/ls-local-masked/home/OpenJK")
                for member in ("maps/t2_rogue.bsp","maps/t2_rogue.lightscene.json","textures/ls_test.tga"):
                    z.write(source/member,member)
                continue
            if case in ("missing","beforeMissing","missingRoom","missingLocal","missingGrid"):
                continue
            scene = m+".lightscene.json"
            data = (ROOT.parent/"pass2/review/maps"/scene).read_bytes()
            if case=="empty":
                data = json.dumps(dict(json.loads(data),sources=[])).encode()
            z.writestr("maps/"+scene,data)
            for f in (STOCK/m/"lighting").glob("grid.*"):
                data = f.read_bytes()
                if case=="bad" and f.name=="grid.pos":
                    data = bytes(16)+data[16:] if any(data[:16]) else b"\0\0\x80?"+bytes(8)+b"\1\0\0\0"+data[16:]
                z.writestr(f.relative_to(STOCK.parent).as_posix(),data)
    mode = 0 if case in FLAGS+["reference","zero","off"] else 1 if case=="read" else 2
    cfg = dict(r_mode=-1,r_customwidth=416,r_customheight=234,r_swapInterval=0,
               com_maxfps=90,com_maxfpsMinimized=90,com_maxfpsUnfocused=90,in_mouse=0,in_nograb=1,
               r_hdr=1,r_toneMap=1,r_linearLighting=1,r_overBrightBits=0,r_pbrPhysical=int(case!="regular"),
               r_cameraMode=1,r_cameraISO=100,r_cameraShutterSeconds=.016,r_cameraAperture=8,
               r_autoExposure=0,r_gameplayAutoExposure=0,r_specularMapping=1,r_cubeMapping=1,r_ssr=1,
               r_entityLightGrid=2,r_entityLightProbes=1,r_ltcAreaLights=1,r_ltcAutoAreaLights=1,
               r_ltcMaxLights=64,r_ltcStaticShadows=2,r_forwardPlus=1,r_dynamiclight=1,r_dlightMode=2,
               r_depthPrepass=1,r_drawfog=1,r_volumetricFog=2,r_volumetricAreaLights=1,
               r_volumetricFogDlightShadows=1,r_volumetricFogDlightScale=1,r_volumetricFogStaticScale=0,
               r_spotLights=1,r_spotLightCookies=2,r_motionBlur=0,r_picmip=2,r_shaderProgramLazy=1,
               r_shaderProgramCache=1,r_shaderCompileProcesses=0,con_notifytime=-1,cg_fov=80,r_lightScene=mode)
    for flag in FLAGS:
        cfg["r_lightScene"+flag] = int(case==flag or (case not in FLAGS+["reference","zero","legacy"] and
                                      flag not in ("BackgroundEV","Meter","GridTrace","Isolate")))
    for key,value in {"nofog":"Fog","noshadow":"Shadows","nogrid":"Grid"}.items():
        if case==key:
            cfg["r_lightScene"+value] = 0
    if case in ("missingRoom","missingLocal","missingGrid"):
        for flag in FLAGS:
            cfg["r_lightScene"+flag] = int(flag=={"missingRoom":"Reflections","missingLocal":"Local","missingGrid":"Grid"}[case])
    if case=="direct":
        cfg.update(r_ltcAutoAreaLights=0,r_lightSceneGrid=0,r_sunlightMode=0,r_forceSun=0,
                   r_lightSceneDome=0,r_lightSceneDirectional=0,r_diffuseIBL=0,r_ssgi=0,
                   r_atmosphere=0,r_volumetricFog=0,r_lightSceneFog=0,r_lightSceneReflections=0)
    if room:
        cfg.update(r_ssr=int(case!="noSSR"),r_cubeMapping=int(case!="noCube"),
                   r_lightSceneReflections=int(case!="noRoom"))
    if case in ("wet","wetOff"):
        cfg.update(r_weatherWetness=1,r_weatherWetnessFilm=1,r_ssrMaxRoughness=1,
                   r_ssrReceiverCull=0,r_ssr=int(case=="wet"))
    settings = "".join(f'set {k} "{v}"\n' for k,v in cfg.items())
    (OUT/(case+".cfg")).write_text(settings)
    (home/"openjk_sp.cfg").write_text(settings)
    cmds = ["wait 10"]
    for m in maps:
        pose = [-7628,-48,160,180,-12] if m=="t3_stamp" else json.loads(
            (ROOT.parent/m/"survey/index.json").read_bytes())["views"][0]["pose"][:5]
        if case=="direct":
            pose = [1872,-2064,-499,90,0]
        pos = "setviewpos "+" ".join(map(str,pose))
        c = ["set helpUsObi 1","fixedtime 16","devmap "+m,"wait 160","set helpUsObi 1","fixedtime 16",
             "cam_disable","lock_disable","exitview","god","notarget","noclip","cg_draw2D 0","cg_drawGun 0",
             "fx_freeze 2","r_captureShaderTime 1000","cg_thirdPerson "+str(int(m=="t3_stamp")),
             "cg_thirdPersonRange 90","wait 10",pos,"wait 40",pos,"wait 8","echo MEASURE_"+m,
             "r_lightSceneMeter "+str(35 if mode or case=="Meter" else 0),
             "r_lightSceneGridTrace "+str(int(case=="GridTrace")),"r_speeds 100","wait 36",
             "r_speeds 0","r_lightSceneInfo","screenshot_tga "+case+"-"+m,"wait 6",
             "r_lightSceneReload","wait 10","r_lightSceneInfo","fx_freeze 0","r_lightSceneMeter 0"]
        if case=="Isolate":
            # Exercise the actual hold and logging bits with the parent off.
            c.insert(c.index("r_speeds 100"), "r_lightSceneIsolate 31")
            c.insert(c.index("r_speeds 100"), "r_lightSceneMeter 35")
        if case=="direct":
            c.insert(c.index("wait 40"),"r_drawentities 0")
            c += ["echo SPOT_OFF","r_spotLights 0","r_lightSceneMeter 35","wait 24",
                  "r_lightSceneInfo","screenshot_tga spotOff","wait 6"]
        if room:
            c = [("fxcam 7752 -1076 308 0 47" if v==pos else v) for v in c]
            c.insert(c.index("wait 10"),"developer 1")
        (home/(m+".cfg")).write_text("\n".join(c)+"\n")
        cmds += ["exec "+m+".cfg","wait 6"]
    (home/"autoexec_sp.cfg").write_text("\n".join(cmds+["echo JOINT_DONE","quit"])+"\n")
    cmd = [str(OUT/"openjk_sp.x86_64.exe")]
    for k,v in dict(r_hiddenWindow=1,r_offscreenPresent=1,r_fullscreen=0,cl_renderer="rdsp-rend2",
                    fs_basepath=GAME,fs_homepath=home.parent,s_initsound=0,com_bootlogo=0,logfile=2).items():
        cmd += ["+set",k,str(v)]
    si = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,wShowWindow=subprocess.SW_HIDE)
    with (OUT/"stdout.txt").open("w") as f:
        subprocess.run(cmd,cwd=OUT,startupinfo=si,stdout=f,stderr=subprocess.STDOUT,timeout=1200,check=True)
    log = OUT/(case+".log")
    shutil.copy2(home/"qconsole.log",log)
    text = log.read_text(errors="replace")
    assert "JOINT_DONE" in text and all((home/"screenshots"/(case+"-"+m+".tga")).exists() for m in maps)
    if mode<2:
        assert "SceneMeter " not in text and "GridLegacy " not in text and "Isolate view " not in text
    print(case,flush=True)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--renderer",type=Path,default=BIN)
    p.add_argument("--game",type=Path,default=BIN)
    p.add_argument("cases",nargs="*")
    a = p.parse_args()
    if a.cases==["direct"]:
        OUT = ROOT/"fixture"
    if a.cases and all("missing" in c.lower() and c!="missing" for c in a.cases):
        OUT = ROOT/"fallback"
    if a.cases and a.cases[0]=="room":
        OUT = ROOT/"rooms"
    if a.cases and a.cases[0]=="wet":
        OUT = ROOT/"wet"
    OUT.mkdir(exist_ok=True,parents=True)
    pairs()
    for case in a.cases:
        for name in FLAGS if case=="single" else [case]:
            capture(name,a.renderer,a.game)
