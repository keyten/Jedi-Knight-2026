
"""Hidden single-player comparison for the sparse t3_stamp character pilot."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import shutil
import subprocess

import numpy as np
from PIL import Image, ImageDraw

from . import grid_09b_sp, grid_runtime

MAP = "t3_stamp"
TAGS = ((-7200,-4120,112,45),(-7196,-4120,112,45),(-7206,-4120,112,38))
ORDER = (1,2,2,1,2,1,1,2)


def capture(tag, slot):
    return [f"r_forwardPlusMaxShadowLights {slot}", "wait 24", f"echo SHOT_{tag}_BEGIN",
            "r_lightSceneGridTrace 1", "wait 6", "r_lightSceneGridTrace 0",
            f"screenshot_tga {tag}", "wait 4", f"echo SHOT_{tag}_END"]


def commands(name, case, _):
    c = grid_09b_sp.initial(name)
    c += ["playermodel stormtrooper","d_npcfreeze 1", "cg_thirdPersonVertOffset -20",
          "cg_thirdPersonRange 105", "cg_thirdPersonAngle 180", "cg_thirdPersonPitchOffset 8",
          "weapon 1"]
    for i,(x,y,z,yaw) in enumerate(TAGS if case == "pair" else TAGS[:1]):
        c += ["r_lightSceneIsolate 0", f"setviewpos {x} {y} {z+24} {yaw} 0", "wait 45",
              "r_lightSceneIsolate 3", "r_lightSceneMeter 52", "wait 20"]
        if case == "pair":
            for label,slots in (("one",1),("two",2),("return",1),("zero",0)):
                c += capture(f"{label}_{i}",slots)
        else:
            c += capture(case,1)
        c += ["r_lightSceneMeter 0"]
        if i == 0 and case == "pair":
            c += ["wait 240"]
            for j,slots in enumerate(ORDER):
                tag=f"PERF_{j}_{slots}"
                c += [f"r_forwardPlusMaxShadowLights {slots}","wait 40",f"echo {tag}_BEGIN",
                      "r_lightSceneGridProfile 1","r_speeds 100","com_speeds 1","wait 160",
                      "r_speeds 0","com_speeds 0","r_lightSceneInfo","r_lightSceneGridProfile 0",
                      f"echo {tag}_END"]
    return c


def quant(x):
    return np.percentile(x,[50,95,99]).round(5).tolist() if len(x) else []


def parse_performance(text):
    groups=[]
    for i,slots in enumerate(ORDER):
        tag=f"PERF_{i}_{slots}"
        section=grid_09b_sp.samples_in(text,tag+"_BEGIN",tag+"_END")
        gpu=[]
        work=[]
        frame=[]
        grid=defaultdict(float)
        for line in section.splitlines():
            if re.search(r"\d+ms",line):
                frame += [(key,float(ms)) for key,ms in re.findall(r"([A-Za-z][A-Za-z0-9 +_<>/-]*?): ([\d.]+)ms",line)]
            if re.search(r"\bfr:\d+ all:",line) and frame:
                main=next((ms for key,ms in frame if key.strip().startswith("Main View")), None)
                point=[ms for key,ms in frame if key.strip().startswith("Pointlight Shadow")]
                if main is not None:
                    gpu.append((sum(ms for _,ms in frame),main,sum(point),len(point)))
                frame=[]
            m=re.search(r"\bfr:\d+ all:\s*(\d+)",line)
            if m: work.append(int(m[1]))
            m=re.search(r"GridCpu (\d+) ([\d.]+) (\d+)",line)
            if m: grid[int(m[1])] += float(m[2])
        # GL timestamps are delayed by the render queue. Exclude transition frames.
        stable=gpu[5:-5]
        if not stable or len(stable) < 30 or any(g[3]!=slots for g in stable):
            raise ValueError(f"{tag} missing GPU frames with exactly {slots} shadow passes")
        begin=re.search(rf"^(.{{19}}) {tag}_BEGIN",text,re.M)
        end=re.search(rf"^(.{{19}}) {tag}_END",text,re.M)
        groups.append(dict(name=tag,slots=slots,begin=begin[1],end=end[1],frames=len(stable),
                           gpuMs=[quant(data) for data in np.asarray(stable).T[:3]],
                           cpuFrameMs=quant(work[5:-5]),gridUs=quant(list(grid.values())[5:-5]),
                           gridFrames=len(grid)))
    return groups


def parse_capture(text, tag, wanted):
    segment=grid_09b_sp.samples_in(text,f"SHOT_{tag}_BEGIN",f"SHOT_{tag}_END")
    slots=[list(map(int,row)) for row in re.findall(r"ObjectSpotPair receiver \d+ slots (-?\d+) (-?\d+)",segment)]
    if wanted is not None and (not slots or wanted not in slots):
        raise ValueError(f"shot {tag} has no expected slots {wanted}: {slots[:8]}")
    return dict(slots=sorted({tuple(x) for x in slots}),hdr=grid_09b_sp.meter_timeline(segment))


def pictures(out):
    folder=out/"pair/home/base/screenshots"
    panel=Image.new("RGB",(960,3*300),(20,23,29))
    draw=ImageDraw.Draw(panel)
    comparison=[]
    crop = Image.new("RGB",(900,340),(20,23,29))
    crop_labels = ImageDraw.Draw(crop)
    for i in range(len(TAGS)):
        images=[Image.open(folder/f"{mode}_{i}.tga").convert("RGB")
                for mode in ("one","two","return","zero")]
        a,b,c,_=(np.asarray(x,dtype=np.int16) for x in images)
        # Region includes the central player; full-frame counts capture any change outside it.
        y,x=np.indices(a.shape[:2])
        h,w=y.shape
        center=(x>w*.35)&(x<w*.65)&(y>h*.3)
        delta=np.max(abs(a-b),axis=2)
        comparison.append(dict(position=TAGS[i],changed=int((delta>3).sum()),
                               changedCentral=int(((delta>3)&center).sum()),maximum=int(delta.max()),
                               repeatChanged=int(np.count_nonzero(np.max(abs(a-c),axis=2)>3))))
        if i == 0:
            yy,xx=np.nonzero((delta>3)&center)
            if len(xx):
                box=(max(0,int(xx.min())-22),max(0,int(yy.min())-25),
                     min(w,int(xx.max())+23),min(h,int(yy.max())+26))
                magnitude=np.uint8(np.clip(delta*3,0,255))
                heat=Image.fromarray(np.stack((magnitude,magnitude//2,np.zeros_like(magnitude)),axis=2))
                for j,(label,im) in enumerate(zip(("One spot","Two spots","Pixel difference x3"),(*images[:2],heat))):
                    region=im.crop(box)
                    region.thumbnail((295,307),Image.Resampling.LANCZOS)
                    crop.paste(region,(300*j+(300-region.width)//2,26))
                    crop_labels.text((300*j+10,7),label,fill=(255,255,255))
        for j,m in enumerate(("one","two")):
            take=images[j]
            take.save(out/f"{m}-{i+1}.png")
            panel.paste(take.resize((480,270),Image.Resampling.LANCZOS),(j*480,i*300+26))
            draw.text((j*480+10,i*300+6),f"{i+1} | {m} projected spot(s)",fill=(255,255,255))
    panel.save(out/"one-vs-two.png")
    crop.save(out/"close-up.png")
    return comparison


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for f in ("grids","od03","binaries","stock","output"):
        p.add_argument(f,type=Path)
    p.add_argument("--warm",type=Path)
    p.add_argument("--fps",type=int,default=120)
    p.add_argument("--cases",nargs="+",choices=["pair","disabled","missing","bad"],default=["pair","disabled","missing","bad"])
    args=p.parse_args()
    out=args.output.resolve()
    out.mkdir(parents=True,exist_ok=False)
    warm=args.warm

    packed=args.od03.suffix.lower()==".pk3"
    if packed and args.cases!=["pair"]:
        p.error("use --cases pair to check the packed pilot")
    def install(src,home,_,case):
        if packed:
            shutil.copyfile(args.od03,home/args.od03.name)
        else:
            shutil.copytree(src, home/"maps")
            if case!="missing":
                data=args.od03.read_bytes()
                if case=="bad": data=data[:132]+b"!"+data[133:]
                (home/"maps"/MAP/"lighting/grid.od3").write_bytes(data)
        if warm and warm.is_dir(): shutil.copytree(warm,home/"glslcache")

    result={}
    with (out/"clocks.csv").open("w") as log:
        proc=subprocess.Popen(["nvidia-smi","--query-gpu=timestamp,clocks.gr,clocks.mem,temperature.gpu,power.draw",
                               "--format=csv,noheader,nounits","--loop-ms=250"],stdout=log,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for case in args.cases:
                settings=grid_09b_sp.settings("od2")
                settings.update(r_lightSceneObjectSpotPair=int(case!="disabled"),r_shadowCache=0,
                                r_forceSun=0,r_sunlightMode=0,r_customwidth=960,r_customheight=540,
                                com_maxfps=args.fps,com_maxfpsMinimized=args.fps,com_maxfpsUnfocused=args.fps,
                                g_char_model="stormtrooper")
                grid_runtime.run(args.grids,out,case,map_names=[MAP],executable_dir=args.binaries,
                                 make_commands=commands,install=install,overrides=settings,basepath=args.stock)
                home=out/case/"home/base"
                warm=home/"glslcache"
                log_text=(home/"qconsole.log").read_text(errors="replace")
                if case=="pair":
                    loaded=re.search(r"ObjectSpotPair loaded: sources (\d+) (\d+), nodes (\d+) (\d+), (\d+) resident bytes, (\d+) file bytes",log_text)
                    if not loaded: raise ValueError("OD03 did not load")
                    captures={}
                    for i in range(len(TAGS)):
                        for label,slot in (("one",[0,-1]),("two",[0,1]),("return",[0,-1]),("zero",[-1,-1])):
                            tag=f"{label}_{i}"
                            captures[tag]=parse_capture(log_text,tag,slot)
                    result[case]=dict(layer=[int(v) for v in loaded.groups()],captures=captures,pixels=pictures(out))
                    (out/"results.json").write_text(json.dumps(result,indent=2))
                    result[case]["perf"]=parse_performance(log_text)
                else:
                    expected={"disabled":None,"missing":"missing OD03","bad":"OD03 dependency or checksum"}[case]
                    assert "ObjectSpotPair loaded:" not in log_text
                    assert "ObjectDirect split loaded: source 191" in log_text
                    if expected is not None: assert "ObjectSpotPair fallback: "+expected in log_text
                    result[case]=dict(capture=parse_capture(log_text,case,None),fallback=expected)
                (out/"results.json").write_text(json.dumps(result,indent=2))
        finally:
            proc.terminate()


if __name__ == "__main__":
    main()
