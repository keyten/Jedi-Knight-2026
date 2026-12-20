"""Hidden SP, using loose OD01/OD02 pilots and a private stock VFS."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess

import numpy as np

from projects.relighting.campaign_points import bg, cpu, digest
from . import grid_runtime


CASES = {
    "base": (0,0,0,1), "od1": (0,1,0,1), "refine": (1,0,0,1), "od2": (1,1,1,1),
    "disabled": (1,1,0,1), "missing": (1,1,1,1), "bad": (1,1,1,1), "quality": (1,1,1,2),
    "old-data": (1,1,1,1), "rt-refine": (1,0,0,1), "rt-od2": (1,1,1,1),
}
PROBES = {
    "t3_hevil": [(512,-704,-758),(512,432,1802),(512,440,1802),(512,448,1802),
                 (512,452,1802),(512,456,1802),(512,464,1802),(512,472,1802)],
    "t3_stamp": [(-4836,1064,560),(-4836,1072,560),(-4836,1080,560),(-4836,1088,560),
                 (-4836,1096,560),(-4836,1104,560),(-4836,1112,560),(-4836,1120,560)],
}


def cmd_xyz(xyz):
    return " ".join(map(str,xyz))


def settings(case,shadow_far=480):
    refine,direct,adaptive,soft = CASES[case]
    return dict(r_lightSceneLocal=1,r_lightSceneCookies=1,r_lightSceneDirectional=1,r_lightSceneFogScaleEnable=1,
                r_ltcAreaLights=1,r_ltcAutoAreaLights=1,r_forwardPlus=1,r_forwardPlusMaxShadowLights=8,
                r_dynamiclight=1,r_dlightMode=2,r_depthPrepass=1,r_sunlightMode=2,r_sunShadowMode=2 if case.startswith("rt-") else 1,
                r_forceSun=1,r_shadows=2,r_spotLights=1,r_spotLightShadows=1,r_spotLightCookies=2,
                r_specularMapping=1,r_lightSceneGridRefine=refine,r_lightSceneGridSunEdge=1,
                r_lightSceneGridSunArea=1,r_lightSceneGridSparseLevels=1,r_lightSceneObjectDirect=direct,
                r_lightSceneObjectDirectAdaptive=adaptive,r_lightSceneObjectSpotPCSS=soft,
                r_lightSceneObjectSunDisk=1,r_lightSceneObjectShadowStabilize=1,
                r_shadowCascadeZFar=shadow_far,r_shadowCascadeZBias=-2,r_shadowCascadeBlend=.25,
                r_lightReconUse=0,r_lightSceneGridGuard=0,r_lightSceneGridTrace=0,
                com_maxfps=60,com_maxfpsMinimized=60,com_maxfpsUnfocused=60)


def initial(name):
    return ["set helpUsObi 1","fixedtime 16","devmap "+name,"wait 180","set helpUsObi 1",
            "fixedtime 16","cam_disable","lock_disable","exitview","god","notarget",
            "cg_draw2D 0","cg_thirdPerson 1","cg_thirdPersonRange 74","cg_thirdPersonVertOffset -8",
            "cg_thirdPersonCameraDamp 1","cg_thirdPersonTargetDamp 1","cg_thirdPersonHorzOffset 0",
            "noclip","fx_freeze 2","r_captureShaderTime 1000"]


def rollout(name,case,records,*,receivers_only=False):
    p = PROBES[name]
    x,y,z = p[3]
    yaw = 90 if name=="t3_hevil" else 0
    place = lambda x,y,z: f"setviewpos {x} {y} {z+24} {yaw} 0"
    lines = initial(name)+[place(x,y,z),"wait 82","echo BEGIN_"+name,"r_lightSceneInfo",
                           "echo PROBE_BEGIN","r_lightSceneGridTrace 1"]
    lines += ["r_lightSceneInfo "+cmd_xyz(q) for q in p+p[::-1]]
    lines += ["r_lightSceneGridTrace 0","echo PROBE_END"]
    if not receivers_only and case in ("base","od1","refine","od2","quality"):
        lines += [place(x,y,z),"wait 24","echo PROFILE_BEGIN","r_speeds 100",
                  "r_lightSceneGridProfile 1","wait 160","r_speeds 0","r_lightSceneInfo",
                  "r_lightSceneGridProfile 0","echo PROFILE_END"]
    if case in ("refine","od2","quality","rt-refine","rt-od2"):
        for label,meter in (("HEAD",54),("LEGS",11)):
            lines += [place(x,y,z),"wait 28","r_lightSceneIsolate 3",
                      "r_lightSceneMeter "+str(meter),"wait 10","echo "+label+"_BEGIN"]
            for j,q in enumerate(p[1:]+p[-2:0:-1]):
                lines += [place(*q),"wait 10",f"echo FRAME_{j}","wait 4"]
            lines += ["echo "+label+"_END","screenshot_tga "+name+"_"+label.lower(),"wait 3"]
            lines += ["r_lightSceneMeter 0","r_lightSceneIsolate 0"]
        if name=="t3_stamp":
            lines += [place(x,y,z),"wait 20","r_lightSceneIsolate 3","r_lightSceneMeter 45","wait 12",
                      "echo SLOT_BEGIN","r_lightSceneGridTrace 1","wait 20",
                      "r_forwardPlusMaxShadowLights 0","wait 50","echo SLOT_REMOVED",
                      "wait 20","r_forwardPlusMaxShadowLights 8","wait 50","echo SLOT_RESTORED",
                      "wait 20","r_lightSceneGridTrace 0","echo SLOT_END",
                      "r_lightSceneMeter 0","r_lightSceneIsolate 0"]
        if name=="t3_hevil":
            lines += [place(x,y,z),"wait 18","r_lightSceneIsolate 3","r_lightSceneMeter 45","wait 12",
                      "echo CASCADE_BEGIN"]
            for radius in (58,68,78,86,94,104,114,128,114,104,94,86,78,68,58):
                lines += [f"cg_thirdPersonRange {radius}","wait 14",f"echo RANGE_{radius}","wait 4"]
            lines += ["echo CASCADE_END","r_lightSceneMeter 0","r_lightSceneIsolate 0"]
        if name=="t3_hevil" and receivers_only and not case.startswith("rt-"):
            # BSP *130 opens upwards at 70 units/s. Keep the camera on the
            # player's side and unpause collision once both pose and view settle.
            for label,meter in (("DOOR_HEAD",54),("DOOR_LEGS",11)):
                if label == "DOOR_LEGS":
                    lines += initial(name)
                lines += ["d_npcfreeze 1","cg_thirdPersonRange 74","setviewpos 488 -768 -718 270 0","wait 28",
                          "r_lightSceneIsolate 3","r_lightSceneMeter "+str(meter),"wait 12",
                          "screenshot_tga "+label.lower()+"_closed","wait 4","echo "+label+"_BEGIN",
                          "wait 20","echo DOOR_TOUCH","noclip","wait 4","noclip","wait 35",
                          "screenshot_tga "+label.lower()+"_half","wait 4","echo "+label+"_END",
                          "r_lightSceneMeter 0","r_lightSceneIsolate 0","wait 36",
                          "screenshot_tga "+label.lower()+"_open","wait 4"]
    return lines+["echo END_"+name,"fx_freeze 0"]


def quant(x):
    return np.percentile(x,[50,95,99,100]).round(7).tolist() if len(x) else None


def samples_in(text,begin,end):
    if begin not in text or end not in text:
        return ""
    return text.split(begin,1)[1].split(end,1)[0]


def meter_timeline(text):
    return [[int(frame),int(y),float(value)] for frame,y,value in
            re.findall(r"SceneMeter (\d+) (\d+) (\S+)",text)]


def markers_by_label(text):
    for label in ("HEAD","LEGS"):
        region = samples_in(text,label+"_BEGIN",label+"_END")
        parts = re.split(r"FRAME_(\d+)",region)
        if len(parts) > 1:
            yield label, [
                meter_timeline(part)[0] for part in parts[2::2] if meter_timeline(part)]


def report(log,case,maps):
    result = {}
    for name in maps:
        text = samples_in(log,"BEGIN_"+name,"END_"+name)
        expected = "OD02" if case in ("od2","quality","rt-od2") else "OD01" if case in ("od1","old-data") else None
        loaded = re.search(r"ObjectDirect split loaded: source .* (OD0[12]), (\d+) bytes",text)
        # Publication at devmap can be above BEGIN. Resolve its last receipt on this map.
        startup = log.split("BEGIN_"+name,1)[0]
        since = startup.rsplit("Server Initialization",1)[-1]
        loaded = loaded or re.search(r"ObjectDirect split loaded: source .* (OD0[12]), (\d+) bytes",since)
        if (loaded[1] if loaded else None) != expected:
            raise ValueError(f"{name}: expected {expected}, got {loaded[1] if loaded else None}")
        probe = samples_in(text,"PROBE_BEGIN","PROBE_END")
        blocks = probe.split("GridStart ")[1:]
        rows = []
        for entry in blocks:
            xyz = [float(x) for x in entry.splitlines()[0].split()[-3:]]
            full = re.findall(r"(?<!Residual)GridSH \d (.*)",entry)
            residual = re.findall(r"GridResidualSH \d (.*)",entry)
            level = re.search(r"RefineSelected (-?\d+)",entry)
            if xyz not in [list(q) for q in PROBES[name]]:
                continue
            rows.append(dict(xyz=xyz,step=int(level[1]) if level else None,
                             full=[list(map(float,v.split())) for v in full],
                             residual=[list(map(float,v.split())) for v in residual]))
        if len(rows) != 2*len(PROBES[name]) or rows != rows[::-1]:
            raise ValueError(f"{name}: unmatched coordinate replay ({len(rows)})")
        if not any(r["full"] for r in rows) or any(bool(r["residual"]) != (expected is not None)
                                                  for r in rows if r["full"]):
            raise ValueError(name+" rejected or missing coefficient replay")
        perf = samples_in(text,"PROFILE_BEGIN","PROFILE_END")
        elapsed = {}
        for frame,us,_ in re.findall(r"GridCpu (\d+) ([\d.]+) (\d+)",perf):
            elapsed[frame] = elapsed.get(frame,0)+float(us)
        gpu = [float(v) for v in re.findall(r"Main View \d+: ([\d.]+)ms",perf)]
        masks = {label:meter_timeline(samples_in(text,label+"_BEGIN",label+"_END"))
                 for label in ("HEAD","LEGS","SLOT","CASCADE","DOOR_HEAD","DOOR_LEGS")}
        markers = dict(markers_by_label(text))
        for label, series in masks.items():
            if label in ("HEAD","LEGS") and label in markers:
                masks[label] = dict(frames=series, points=markers[label])
            if label.startswith("DOOR_") and series:
                chunk = samples_in(text,label+"_BEGIN",label+"_END")
                split = chunk.split("DOOR_TOUCH",1)
                masks[label] = dict(frames=series, touch=len(meter_timeline(split[0])))
        slots = [int(slot) for slot in re.findall(r"ObjectDirect receiver \d+ source 150 slot (-?\d+)",text)]
        result[name] = dict(probes=rows,format=expected,memory=int(loaded[2]) if loaded else 0,
                            cpu=quant(list(elapsed.values())),cpuFrames=len(elapsed),gpu=quant(gpu),
                            gpuFrames=len(gpu),masks=masks,slots=sorted(set(slots)))
        if name=="t3_stamp" and case in ("od2","quality") and not (set(slots)&set(range(64)) and -1 in slots):
            raise ValueError(name+" missing real spot slot eviction/restoration")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("maps","binaries","output"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--cases",nargs="+",choices=CASES,default=list(CASES))
    parser.add_argument("--map-names",nargs="+",choices=PROBES,default=list(PROBES))
    parser.add_argument("--warm", type=Path)
    parser.add_argument("--receivers-only",action="store_true")
    parser.add_argument("--shadow-far",type=int,default=480)
    parser.add_argument("--reuse-stock",type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True,exist_ok=False)
    stock = args.reuse_stock.resolve()/"base" if args.reuse_stock else out/"stock/base"
    if not args.reuse_stock:
        stock.mkdir(parents=True)
        for src in bg.bsp.BASE.glob("assets[0-3].pk3"):
            shutil.copyfile(src,stock/src.name)
    if not all((stock/f"assets{i}.pk3").is_file() for i in range(4)):
        raise ValueError("private stock VFS requires assets0 through assets3")
    warm = args.warm

    def install(maps,home,names,case):
        for name in names:
            src = maps/name/"lighting"
            dest = home/"maps"/name/"lighting"
            dest.mkdir(parents=True)
            shutil.copyfile(maps/(name+".lightscene.json"),home/"maps"/(name+".lightscene.json"))
            for ext in ("json","bin","pos","rho","sh1","od1","od2"):
                if ((case == "missing" and ext == "od2") or
                        (case == "old-data" and ext in ("sh1","od2"))):
                    continue
                shutil.copyfile(src/("grid."+ext),dest/("grid."+ext))
            if case == "bad":
                with (dest/"grid.od2").open("r+b") as f:
                    f.seek(132)
                    f.write(b"!")
        if warm and warm.is_dir():
            shutil.copytree(warm,home/"glslcache")

    result = {}
    with (out/"clocks.csv").open("w") as clocks:
        command = ["nvidia-smi","--query-gpu=timestamp,clocks.gr,clocks.mem,temperature.gpu,power.draw",
                   "--format=csv,noheader,nounits","--loop-ms=500"]
        with subprocess.Popen(command,stdout=clocks,creationflags=subprocess.CREATE_NO_WINDOW) as gpu:
            try:
                for case in args.cases:
                    grid_runtime.run(args.maps,out,case,map_names=args.map_names,executable_dir=args.binaries,
                                     make_commands=lambda *x: rollout(*x,receivers_only=args.receivers_only),
                                     install=install,overrides=settings(case,args.shadow_far),basepath=stock.parent)
                    base = out/case/"home/base"
                    log = base/"qconsole.log"
                    result[case] = report(log.read_text(errors="replace"),case,args.map_names)
                    result[case]["logSHA"] = digest(log)
                    warm = base/"glslcache"
                    (out/"results.json").write_bytes(cpu.encode(result))
            finally:
                gpu.terminate()
    for reference, cases in (("base",("od1","old-data")),
                              ("refine",("od2","quality","disabled","missing","bad")),
                              ("rt-refine",("rt-od2",))):
        if reference not in result:
            continue
        for case in cases:
            if case not in result:
                continue
            for name in args.map_names:
                probes = lambda c: [(r["xyz"],r["step"],r["full"]) for r in result[c][name]["probes"]]
                if probes(case) != probes(reference):
                    raise ValueError(f"{name}: full SH differs between {case} and {reference}")


if __name__ == "__main__":
    main()
