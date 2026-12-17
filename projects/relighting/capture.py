"""Run SP in an isolated profile and collect real LTC candidates and reference views."""
import argparse
import hashlib
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw
from tools.rend2.relight_probe.bspdata import ROOT, BASE, archive_view, read_member
from tools.rend2.stock_lights.extract import bsp_lumps

PILOT = {
    "t3_bounty": [[-3483,-733,96,45,0]],
    "t3_byss": [[736,112,48,225,0]],
    "t3_hevil": [[296,-2304,-720,75,0]],
    "t3_stamp": [[1193,576,112,135,0]],
    "t2_dpred": [[-2112,-3888,-104,270,0]],
    "t2_rancor": [[-896,1348,1764,90,0]],
    "t2_rogue": [[1872,-1984,-528,90,0]],
    "t2_trip": [[-5568,-22304,1808,90,0]],
    "t2_wedge": [[6336,638,-88,135,0]],
    "t1_danger": [[-3712,-2664,1136,45,0]],
    "t1_fatal": [[-1280,-4528,4592,135,0]],
    "t1_inter": [[-192,-696,112,90,0]],
    "t1_sour": [[9080,-4896,72,225,0]],
    "t1_surprise": [[2088,-5960,264,180,0]],
    **{f"academy{i}": [[-1408,272,752,270,0]] for i in range(1,7)},
    "yavin2": [[2516,-5520,112,180,0]],
    "yavin1": [[296,-4848,480,100,0]],
    "yavin1b": [[296,-4848,480,100,0]],
    "kor2": [[3240,3032,-2488,0,0]],
    "kor1": [[384,656,-944,225,0]],
    "taspir2": [[112,-2872,376,90,0]],
    "vjun3": [[-8218,-494,1276,180,0]],
    "taspir1": [[-1448,-1760,680,100,0]],
    "vjun2": [[-960,428,256,45,0]],
    "vjun1": [[-7002,7044,888,270,0]],
    "hoth2": [[-2312,9856,1073,315,0]],
    "hoth3": [[3464,700,64,90,0],[3584,700,72,90,0],[3808,-400,84,270,0]],
    "t1_rail": [[-1200,0,277,129,22],[-1500,0,552,180,12]],
    "t3_rift": [[1144,6140,2394,270,3],[2400,2456,-1986,74,-5]],
}
WORK = ROOT/"build/relighting"


def masked_bsp(data, remove):
    copy = bytearray(data)
    lumps = bsp_lumps(copy)
    if "lightmap" in remove:
        lumps[14][:] = bytes(len(lumps[14]))
    if "grid" in remove:
        # Keep the index array, styles and directions so no missing-grid fallback is invoked.
        for offset in range(0,len(lumps[15]),30):
            lumps[15][offset:offset+24] = bytes(24)
    if "vertex" in remove:
        for offset in range(0,len(lumps[10]),80):
            for slot in range(64,80,4):
                lumps[10][offset+slot:offset+slot+3] = bytes(3)
    return copy


def compare(name,labels):
    folder = WORK/name
    sheet = Image.new("RGB",(384*len(labels),240*len(PILOT[name])))
    for col,label in enumerate(labels):
        for i in range(len(PILOT[name])):
            with Image.open(folder/f"{label}-{i}.tga") as frame:
                x,y = col*384,i*240
                sheet.paste(frame.convert("RGB").resize((384,216)),(x,y+24))
                ImageDraw.Draw(sheet).text((x+6,y+4),f"{name} / {i} / {label}",fill="white")
    sheet.save(folder/"compare.jpg",quality=91)


def sky_profile(doc,name,original,masked):
    if (doc["map"]!=name or doc["bspHash"]!=hashlib.sha256(original).hexdigest()
            or doc["colorSpace"]!="linearRGB" or doc["sky"]["state"] not in ("overcast","sunny")):
        raise ValueError("Invalid sky source for "+name)
    return dict(map=name,bspHash=doc["bspHash"],sky=doc["sky"],
                loadedBspHash=hashlib.sha256(masked).hexdigest(),unbakedPreview=True)


def capture(names, label, preview=False, remove=(), *, exposure=None, settle=40, ltc_limit=None, dome=None, small=False, sun=False):
    modern = dome is not None
    if modern and (not preview or not {"lightmap","vertex","grid"}.issubset(remove)):
        raise ValueError("Sky comparison requires a fully masked preview")
    binary = ROOT/("build/gameplay-exposure/Release" if modern else "build/msvc/Release")
    run = WORK/"runs"/label
    home = run/"home/base"
    home.mkdir(parents=True,exist_ok=False)
    (home/"maps").mkdir()
    for file in ("openjk_sp.x86_64.exe","rdsp-rend2_x86_64.dll","jagamex86_64.dll","SDL2.dll","rend2_glslc.exe"):
        src = binary/file
        shutil.copy2(src if src.exists() else ROOT/"lib/SDL2/bin/x64"/file,
                     (home if file.startswith("jagame") else run)/file)
    for cache in sorted((WORK/"runs").glob("*/home/base/glslcache")):
        if cache.parent!=home:
            shutil.copytree(cache,home/"glslcache")
            break
    cfg = ["wait 20"]
    if set(remove)&{"lightmap","vertex","grid"}:
        files = archive_view()
        with zipfile.ZipFile(home/"zz_relight_diagnostic.pk3","w") as pack:
            for name in names:
                key = f"maps/{name}.bsp"
                original = read_member(files,key)
                masked = masked_bsp(original,remove)
                pack.writestr(key,masked)
                if modern:
                    source = json.loads((WORK/name/f"{name}.lighting.json").read_text(encoding="utf8"))
                    pack.writestr(f"maps/{name}.skydiffuse.json",json.dumps(sky_profile(source,name,original,masked)))
    for name in names:
        if preview:
            folder = WORK/name
            doc = json.loads((folder/f"{name}.lighting.json").read_text(encoding="utf8"))
            sources = {l["id"]:l["source"] for l in doc["lights"]}
            file = f"{name}.arealights.json"
            area = json.loads((folder/file).read_text())
            area["lights"] = [l for l in area["lights"] if sources[l["name"]] not in remove]
            (home/"maps"/file).write_text(json.dumps(area))
        cfg += [f"devmap {name}","wait 180","fixedtime 16","cam_disable","lock_disable","exitview",
                "god","notarget","noclip","cg_draw2D 0","cg_drawGun 0","cg_thirdPerson 0",
                "con_notifytime -1","wait 20","r_ltcExtractLights","r_ltcReloadLights","r_ltcList"]
        if modern:
            cfg += ["developer 1",f"r_skyDiffuseMode {int(dome)}","r_skyDiffuseInfo","wait 10"]
        if exposure=="extended":
            cfg += ["r_forceAutoExposureMin -3","r_forceAutoExposureMax 3","r_forceAutoExposure 1",
                    "r_forceAutoExposure","r_forceAutoExposureMax"]
        for i,cam in enumerate(PILOT[name]):
            pose = " ".join(map(str,cam))
            cfg += ["cam_disable",f"setviewpos {pose}","wait 12"]
            if modern:
                for frame in range(0,settle,16):
                    cfg += [f"fxcam {pose}",f"wait {2*min(16,settle-frame)}"]
                cfg += [f"fxcam {pose}",f"echo METER_{name}_{i}","r_cameraDebug 2","wait 6","r_cameraDebug 0"]
            else:
                cfg += [f"fxcam {pose}",f"wait {settle}"]
            cfg += [f"screenshot_tga {name}-{i}","wait 6"]
    cfg += ["echo RELIGHT_DONE","quit"]
    (home/"autoexec_sp.cfg").write_text("\n".join(cfg)+"\n",encoding="ascii")
    settings = dict(fs_basepath=BASE.parent,fs_homepath=home.parent,cl_renderer="rdsp-rend2",
        r_hiddenWindow=1,r_offscreenPresent=1,r_fullscreen=0,in_mouse=0,in_nograb=1,
        s_initsound=0,com_bootlogo=0,r_swapInterval=0,logfile=2,developer=1,com_maxfps=100,
        com_maxfpsUnfocused=100,com_maxfpsMinimized=100,r_mode=-1,r_customwidth=960,r_customheight=540,
        cg_fov=80,cg_fovAspectAdjust=0,r_forwardPlus=1,r_ltcAreaLights=1,r_ltcAutoAreaLights=1,
        r_dynamiclight=int("fx" not in remove))
    if small:
        settings.update(r_customwidth=480,r_customheight=270)
    if ltc_limit is not None:
        if type(ltc_limit)!=int or not 0<=ltc_limit<=256:
            raise ValueError("Invalid LTC limit")
        settings["r_ltcMaxLights"] = ltc_limit
    if exposure is not None:
        settings.update(r_hdr=1,r_toneMap=1,r_forceAutoExposure=0,r_exposureCompensation=0,
                        r_cameraMode=2 if exposure=="physical" else 0,
                        r_autoExposure=int(exposure!="fixed"))
    args = [str(run/"openjk_sp.x86_64.exe")]
    if modern:
        settings.update(r_skyDiffuse=1,r_skyDiffuseSamples=24,r_skyDiffuseSun=int(sun),
                        r_linearLighting=1,r_pbrPhysical=0,r_diffuseIBL=0,r_ssgi=0,
                        r_lightReconUse=0,r_ltcAutoAreaLights=0,r_sunlightMode=0,
                        r_forceSun=0,r_atmosphere=0,r_gameplayAutoExposure=int(exposure=="gameplay"),
                        r_shaderProgramLazy=1,r_shaderProgramCache=1,developer=0)
        startup = {"fs_basepath","fs_homepath","cl_renderer","r_hiddenWindow","r_offscreenPresent",
                   "r_fullscreen","s_initsound","com_bootlogo","logfile"}
        (home/"openjk_sp.cfg").write_text("".join(f'seta {k} "{v}"\n' for k,v in settings.items() if k not in startup))
        settings = {k:v for k,v in settings.items() if k in startup}
    for k,v in settings.items():
        args += ["+set",k,str(v)]
    with (run/"process.log").open("w") as log:
        subprocess.run(args,cwd=run,stdout=log,stderr=subprocess.STDOUT,timeout=300,check=True,
                       startupinfo=subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,wShowWindow=0))
    log = (home/"qconsole.log").read_text(encoding="utf8",errors="replace")
    if modern:
        for name in names:
            sky=json.loads((WORK/name/f"{name}.lighting.json").read_text(encoding="utf8"))["sky"]
            status="ready"
            if sky["dome"]==[0,0,0] and sky["sun"] is None:
                status="BSP has no drawable SURF_SKY triangles"
            if f"sky diffuse: {status}; {sky['state']}; source maps/{name}.skydiffuse.json;" not in log:
                raise RuntimeError(f"Unverified sky for {name} in {home}/qconsole.log")
    if "DROPPED" in log or "RELIGHT_DONE" not in log or log.count("FX_CAMERA|")<sum(len(PILOT[n]) for n in names):
        raise RuntimeError(f"Capture failed, see {home}/qconsole.log")
    for name in names:
        folder = WORK/name
        folder.mkdir(exist_ok=True)
        src = home/"maps"/f"{name}.arealights.generated.json"
        print(name,len(json.loads(src.read_text())["lights"]))
        if not preview:
            shutil.copyfile(src,folder/"ltc.json")
            (folder/"baseline.txt").write_text(label)
        for i,cam in enumerate(PILOT[name]):
            stem = f"{name}-{i}"
            dst = folder/f"{label}-{i}.tga"
            shutil.copyfile(home/"screenshots"/(stem+".tga"),dst)
            meter = None
            if modern:
                section = log.partition(f"METER_{name}_{i}\n")[2].split("METER_")[0]
                readings = [s.split("EXPOSURE|")[1] for s in section.splitlines() if "EXPOSURE|" in s]
                expected = "gameplay" if exposure=="gameplay" else "old"
                if not readings or "meter="+expected not in readings[-1]:
                    raise RuntimeError(f"Unverified exposure at {stem} in {home}")
                meter = dict(t.split("=",1) for t in readings[-1].split() if "=" in t)
                if [float(x) for x in meter["origin"].split(",")]!=cam[:3]:
                    raise RuntimeError(f"Camera drift at {stem} in {home}")
            dst.with_suffix(".json").write_text(json.dumps(dict(camera=cam,fov_x=80,map=name,run=label,
                remove=remove,exposure=exposure,settle=settle,ltcLimit=ltc_limit,dome=dome,meter=meter)))
        if preview:
            base = (folder/"baseline.txt").read_text() if (folder/"baseline.txt").exists() else "stock"
            if base.isalnum() and (folder/f"{base}-0.tga").exists() and all(
                json.loads((folder/f"{base}-{i}.json").read_text())["camera"]==cam
                for i,cam in enumerate(PILOT[name])):
                compare(name,[base,label])
                (folder/"caption.txt").write_text(f"{base} · {label}",encoding="utf8")


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("label")
    p.add_argument("maps",nargs="+",choices=list(PILOT))
    p.add_argument("--preview",action="store_true")
    p.add_argument("--remove",action="append",default=[],choices=["lightmap","grid","vertex","fx","model","shader","manual"])
    a = p.parse_args()
    if not a.label.isalnum():
        p.error("Use a fresh alphanumeric run label")
    if a.remove and not a.preview:
        p.error("--remove requires --preview")
    capture(a.maps,a.label,a.preview,a.remove)
