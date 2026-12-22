"""Hidden SP integration replay for the rooms17 LB01/OD03 selection."""
import argparse
from collections import defaultdict
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from statistics import median
from zipfile import ZipFile, ZIP_STORED


def run(root, renderer, results, mode):
    campaign = root / "build/campaign19"
    output = results / mode
    home = output / "home/base"
    home.mkdir(parents=True)
    install = campaign / "sp/install"
    base = install / "base"
    if mode in ("missing", "corrupt"):
        install = output / "private"
        private = install / "base"
        private.mkdir(parents=True)
        for pack in base.glob("*.pk3"):
            if pack.name != "zz_rooms17.pk3":
                (private/pack.name).hardlink_to(pack)
        with ZipFile(base/"zz_rooms17.pk3") as src, ZipFile(private/"zz_rooms17.pk3","x",ZIP_STORED) as dst:
            for member in src.namelist():
                if member.startswith(("maps/hoth3/", "maps/hoth3.lightscene.json")):
                    data = src.read(member)
                    if member.endswith("grid.lb1"):
                        if mode == "missing":
                            continue
                        data = data[:-1]+bytes([data[-1]^1])
                    dst.writestr(member,data)
    binaries = campaign/"sp/main"
    for filename in ("openjk_sp.x86_64.exe","SDL2.dll","rend2_glslc.exe"):
        shutil.copyfile(binaries/filename,output/filename)
    shutil.copyfile(renderer,output/"rdsp-rend2_x86_64.dll")
    shutil.copyfile(binaries/"home/base/jagamex86_64.dll",home/"jagamex86_64.dll")
    if (binaries/"home/base/glslcache").is_dir():
        shutil.copytree(binaries/"home/base/glslcache",home/"glslcache")
    cfg = dict(r_mode=-1,r_customwidth=640,r_customheight=360,r_swapInterval=0,com_maxfps=90,com_maxfpsUnfocused=90,com_maxfpsMinimized=90,
         in_mouse=0,in_nograb=1,r_hdr=1,r_toneMap=1,r_linearLighting=1,r_overBrightBits=0,r_pbrPhysical=1,r_cameraMode=2,
         r_autoExposure=1,r_gameplayAutoExposure=1,r_specularMapping=1,r_lightScene=2,r_lightSceneLocal=1,r_lightSceneCookies=1,
         r_lightSceneGrid=1,r_lightSceneGridGuard=0,r_lightSceneGridRefine=1,r_lightSceneGridSparseLevels=1,
         r_lightSceneGridRecovery=1,r_lightSceneGridSunEdge=1,r_lightSceneGridSunArea=1,r_lightSceneGridOcclusion=1,
         r_lightSceneGridDetail=1,r_lightSceneGridHalf=1,r_lightSceneGridLowerBoundary=1,r_lightSceneGridEmptyStyles=1,
         r_lightSceneGridRect=1,r_lightSceneObjectDirect=1,r_lightSceneObjectDirectAdaptive=1,r_lightSceneObjectDirectCampaign=1,
         r_lightSceneObjectSpotPair=int(mode != "single"),r_lightSceneObjectShadowStabilize=1,r_lightSceneObjectSunDisk=1,r_lightSceneObjectSpotPCSS=1,
         r_lightSceneFogOwner=0,r_lightSceneFog=1,r_lightSceneFogScaleEnable=1,r_lightSceneShadows=1,r_ltcStaticShadows=2,
         r_entityLightGrid=2,r_entityLightProbes=1,r_ltcAreaLights=1,r_ltcMaxLights=64,r_forwardPlus=1,r_dynamiclight=1,r_dlightMode=2,
         r_spotLights=1,r_motionBlur=0,r_picmip=2,r_shaderProgramLazy=1,r_shaderProgramCache=1,r_shaderCompileProcesses=0,
         con_notifytime=-1,cg_fov=80,r_depthPrepass=1,r_volumetricFog=2,r_volumetricAreaLights=1)
    cfg["r_lightSceneGridLowerBoundary"] = 1 if mode in ("legacy", "single") else 2
    (home/"openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k,v in cfg.items()))
    maps=["hoth3","t1_inter","academy6","t3_stamp"] if mode=="prefer" else ["hoth3"]
    intro=["wait 12"]
    for m in maps:
        with ZipFile(base/"zz_rooms17.pk3") as archive:
            receipt=json.loads(archive.read(f"receipts/{m}.json"))
        commands=["set helpUsObi 1","fixedtime 16","devmap "+m,"wait 100","cam_disable","lock_disable","exitview","god","notarget","cg_thirdPerson 1"]
        if m=="hoth3":
            commands+=["noclip","setviewpos 9619.25 -620.75 -104 0 0","wait 4","noclip","wait 80"]
        commands+=["echo ACTOR_"+m,"r_lightSceneGridTrace 1","wait 6","r_lightSceneGridTrace 0","echo PROFILE_"+m,
                   "com_speeds 1","r_lightSceneGridProfile 2","wait 64","com_speeds 0","r_lightSceneInfo","r_lightSceneGridProfile 0","echo PROBES_"+m,"r_lightSceneGridTrace 1"]
        points=receipt["queries"]
        if m=="hoth3":
            route=[[9619.25,-620.75,i/2] for i in range(-320,-247)]
            points=points+route+route[::-1]
        commands+=["r_lightSceneInfo "+" ".join(map(str,p)) for p in points]
        commands+=["r_lightSceneGridTrace 0"]
        # Keep engine command buffer insertions small.
        for n in range(0,len(commands),26):
            script=f"lb21_{m}_{n}.cfg"
            (home/script).write_text("\n".join(commands[n:n+26])+"\n")
            intro+=["exec "+script,"wait 1"]
    (home/"autoexec_sp.cfg").write_text("\n".join(intro+["echo DONE21","quit"])+"\n")
    exe=output/"openjk_sp.x86_64.exe"
    argv=[str(exe)]
    for k,v in dict(r_hiddenWindow=1,r_offscreenPresent=1,r_fullscreen=0,cl_renderer="rdsp-rend2",fs_basepath=install,fs_homepath=home.parent,s_initsound=0,com_bootlogo=0,logfile=2).items():
        argv+=["+set",k,str(v)]
    startup=subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,wShowWindow=subprocess.SW_HIDE)
    with (output/"stdout.log").open("w") as log:
        subprocess.run(argv,cwd=output,startupinfo=startup,creationflags=subprocess.CREATE_NO_WINDOW,stdout=log,stderr=subprocess.STDOUT,timeout=900,check=True)
    require("DONE21" in (home/"qconsole.log").read_text(errors="replace"), str(home))

def require(value, message):
    if not value:
        raise ValueError(message)


def section(text, start, end):
    return text.split(start, 1)[1].split(end, 1)[0]


def check(root, modes):
    logs = {mode: (root / mode / "home/base/qconsole.log").read_text(errors="replace")
            for mode in modes}
    route = [i / 2 for i in range(-320, -247)]
    reference = {}
    for mode, log in logs.items():
        require("DONE21" in log, f"{mode}: incomplete replay")
        hoth = log.split("execing lb21_t1_inter_0.cfg")[0]
        selected = mode in ("prefer", "single")
        require("GridOcclusion ready" in hoth and "GridRefine ready" in hoth, mode)
        require(("GridLowerBoundary ready" in hoth) == selected, mode)
        require(("ObjectSpotPair loaded" in hoth) != selected, mode)
        probes = hoth.split("PROBES_hoth3", 1)[1]
        pattern = (r"Grid probe \(9619.25 -620.75 (\S+)\) legacy=\S+ L2=(\S+) "
                   r"ratio=\S+ support=(\S+) .*?status=(\S+)")
        rows = [(float(z), float(dc), float(s), status)
                for z, dc, s, status in re.findall(pattern, probes)]
        require([row[0] for row in rows] == [-160] + route + route[::-1], mode)
        require(rows[1:74] == rows[74:][::-1], f"{mode}: traversal direction")
        expected = (.113884, 1, "accepted") if selected else (0, 0, "support/bounds")
        require(rows[0][1:] == expected, f"{mode}: first probe {rows[0]}")
        coeffs = re.findall(r"GridSH [0-8] [^\r\n]+", probes)
        signature = rows, coeffs
        if selected in reference:
            require(signature == reference[selected], f"{mode}: different reported SH")
        reference[selected] = signature
        if selected:
            require(all(row[2:] == (1, "accepted") for row in rows), mode)
        actor = section(hoth, "ACTOR_hoth3", "PROFILE_hoth3")
        player = re.findall(r"GridStart (\d+) ([0-9A-Fa-f]+) \d+ 9619.25 -620.75 -159.875"
                            r"(?:(?!GridStart).)*?GridEnd \1 [^\n]*? (\d)\r?$", actor, re.S | re.M)
        require(player and all(int(key, 16) and int(ok) == selected for _, key, ok in player),
                f"{mode}: player")
        profile = section(hoth, "PROFILE_hoth3", "PROBES_hoth3")
        costs = defaultdict(float)
        for frame, us in re.findall(r"GridActor (\d+) (\S+)", profile):
            costs[int(frame)] += float(us)
        wall = [int(ms) for ms in re.findall(r"fr:\d+ all:\s*(\d+)", profile)]
        require(costs and wall, f"{mode}: frame samples")
        print(f"{mode}: {rows[0]}, player frames={len(player)}, grid us/frame "
              f"median={median(costs.values()):.1f} max={max(costs.values()):.1f} n={len(costs)}, "
              f"full frame ms median={median(wall):.1f} max={max(wall)} n={len(wall)}")
        if selected:
            print("runtime seam/max DC steps", rows[65][1] - rows[64][1],
                  max(abs(a[1]-b[1]) for a,b in zip(rows[1:73], rows[2:74])))
        if mode == "prefer":
            require("using OD02 map-wide" in hoth, mode)
            for name, next_map in (("t1_inter", "academy6"), ("academy6", "t3_stamp"), ("t3_stamp", None)):
                part = log.split(f"execing lb21_{name}_0.cfg", 1)[1]
                if next_map:
                    part = part.split(f"execing lb21_{next_map}_0.cfg", 1)[0]
                require(("GridLowerBoundary ready" in part) == (name == "t1_inter"), name)
                require(("ObjectSpotPair loaded" in part) == (name != "t1_inter"), name)
                rows = re.findall(r"Grid probe \([^)]*\).*?status=(\S+)", part)
                count = {"t1_inter": 11, "academy6": 5, "t3_stamp": 4}[name]
                require(rows == ["accepted"] * count, name)
        if mode == "corrupt":
            require("LB01 dependency hash mismatch" in hoth, mode)



def validate(root):
    package = root / "build/campaign19/sp/install/base/zz_rooms17.pk3"
    with package.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() ==
                "c114f5909be58048c4ae813ade121f686b6935a726ca5f778428a8d79e8d4e40", str(package))
    with ZipFile(package) as archive:
        for name in ("hoth3", "t1_inter", "academy6", "t3_stamp"):
            receipt = json.loads(archive.read(f"receipts/{name}.json"))
            for file, expected in receipt["files"].items():
                raw = archive.read(f"maps/{name}/lighting/{file}")
                require(hashlib.sha256(raw).hexdigest() == expected, f"{name}/{file}")
                if file == "grid.lb1":
                    dependencies = "".join(receipt["files"]["grid."+ext] for ext in ("json","sh1","oc1","od2"))
                    require(raw[:324] == b"LB01" + dependencies.encode() +
                            hashlib.sha256(raw[324:]).hexdigest().encode(), name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="checkout containing build/campaign19")
    parser.add_argument("results", type=Path, help="fresh private replay directory or existing logs")
    parser.add_argument("--renderer", type=Path, help="launch SP with this renderer before checking logs")
    args = parser.parse_args()
    modes = ("single", "legacy", "prefer", "missing", "corrupt")
    validate(args.root.resolve())
    if args.renderer:
        for mode in modes:
            run(args.root.resolve(), args.renderer.resolve(), args.results.resolve(), mode)
    check(args.results, modes)
