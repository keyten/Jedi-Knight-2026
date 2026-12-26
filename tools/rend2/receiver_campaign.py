"""Rooms5 receiver regression. Pin the reference before launching isolated SP."""
import argparse
import csv
from functools import partial
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from projects.relighting import rect_integral as ri
from projects.relighting.campaign_points import ag, bg, cpu
from projects.relighting.motion_repair import peaks
from . import grid_runtime as rt
from .grid_09b_sp import settings
from .grid_peaks_report import extract
from .occlusion_campaign import verify, read

DOC = Path("docs/grid-motion")
FOCUS = {"t1_fatal":[[-2912.5,-992.5,4904]], "hoth2":[[1132,-7997,840]],
         "t1_inter":[[-192,-696,97]], "t3_hevil":[[-1066.609,1746.871,537.861],*ag.PILOTS["t3_hevil"]],
         "t2_dpred":[[3615.5,-2400.5,-64.375],[3615.5,-3040.5,-64.375]],
         "t3_rift":[[38.2454,-1630.1415,-2757.967]]}


def verify_map(a,name,row):
    folder = a.release/"maps"/name/"lighting"
    meta = json.loads((folder/"grid.json").read_bytes())
    raw = (a.release/"maps"/(name+".lightscene.json")).read_bytes()
    cpu.require(bg.sha(raw)==meta["sceneSha256"]==a.manifest[name]["sha256"])
    for ext,k in (("bin","array"),("pos","placement"),("rho","material")):
        verify(folder/("grid."+ext),meta[k+"Sha256"])
    for ext,k in (("sh1","layer"),("od2","sha256"),("oc1","occlusion")):
        verify(folder/("grid."+ext),row[k])
    return bg.load_scene(raw)


def sky_mask(g,oc):
    # Bind the packed sky bits to this exact OC01 order, before BVH sorting.
    cpu.require(oc[:4]==b"OC01" and oc[132:]==g.tri.tobytes()
                and bg.sha(oc[68:]).encode()==oc[4:68])
    tags = g.material_ids | (g.sky[:-1].astype(np.uint8)<<5)
    payload = oc[4:68]+tags.tobytes()
    return b"SK02"+bg.sha(payload).encode()+payload


def publish_sky(a,names,records):
    """Write only the new files into a separate, installable overlay."""
    files = bg.bsp.archive_view()
    for name in names:
        rel = Path("maps")/name/"lighting"
        oc = a.release/rel/"grid.oc1"
        verify(oc,records[name]["occlusion"])
        raw = oc.read_bytes()
        cpu.require(raw[68:132].decode()==bg.sha(bg.bsp.read_member(files,"maps/"+name+".bsp")))
        g = bg.Geometry(bg.bsp.Bsp(name,files),np.ones((32,3)))
        flags = sky_mask(g,raw)
        (a.output/rel).mkdir(parents=True,exist_ok=True)
        (a.output/rel/"grid.sky").write_bytes(flags)
        print(name,len(flags),bg.sha(flags),flush=True)


def near_walks(a,name,sources):
    # Additional diagnostic only. Start from published, relocated base
    # nodes which can see a large solid angle, independent of measured errors.
    folder = a.release/"maps"/name/"lighting"
    meta = json.loads((folder/"grid.json").read_bytes())
    index = np.fromfile(folder/"grid.bin",[("id","<u4"),("sh","V108")])["id"]
    delta = np.fromfile(folder/"grid.pos",[("move","<f4",3),("why","<u4")])["move"]
    grid = np.array(np.unravel_index(index,meta["dimensions"][::-1]))[::-1].T
    points = grid*meta["step"]+meta["origin"]+delta
    tree = bg.cKDTree(points)
    candidates = []
    for s in sources:
        e = s["emitter"]
        ids = tree.query_ball_point(e["center"],1.5*max(e["size"]))
        if not ids:
            continue
        n,r = np.array(e["direction"]),np.array(e["right"])
        v = points[ids]-e["center"]
        z = v@n
        w,h = np.asarray(e["size"])/2
        score = ri.omega(v@r,v@np.cross(n,r),w,h,np.maximum(z,0))*e["luminanceNits"]
        score[z<2] = 0
        if score.max()>0:
            candidates.append((score.max(),ids[score.argmax()]))
    cpu.require(bool(candidates))
    return [points[i] for _,i in sorted(candidates,reverse=True)[:3]]


def reference(a,name,row):
    doc = verify_map(a,name,row)
    old = np.load(a.history/name/"probes.npz")
    labels = old["labels"]
    route = np.flatnonzero(labels[:,0]==5)
    # Add independent spatial controls and a walk crossing the nearest bright rectangle.
    sources = [s for s in doc["sources"] if s["emitter"]["kind"]=="rect"
               and s["channels"]["objects"] and s["channels"]["direct"]]
    rng = np.random.default_rng(681947)
    controls = rng.choice(np.flatnonzero(labels[:,0]!=5),128,replace=False)
    ids = np.r_[route,controls]
    p = old["p"][ids].astype("f").astype(float)
    starts = near_walks(a,name,sources) if a.near else FOCUS.get(name,[])
    if not starts:
        tree = bg.cKDTree(old["p"])
        choices = []
        for s in sources:
            e = s["emitter"]
            center = np.asarray(e["center"])+np.asarray(e["direction"])*min(e["size"])*.4
            d,i = tree.query(center)
            choices.append((e["luminanceNits"]/(1+d/max(e["size"]))**2,i))
        starts = [old["p"][max(choices)[1]]]
    extra = np.vstack([np.asarray(q)+np.arange(-16,17)[:,None]*[1.,0,0] for q in starts])
    extra = extra.astype("f").astype(float)
    files = bg.bsp.archive_view()
    rho = np.fromfile(a.release/"maps"/name/"lighting/grid.rho","<f4").reshape(32,3).astype(float)
    g = bg.Geometry(bg.bsp.Bsp(name,files),rho)
    oc = (a.release/"maps"/name/"lighting/grid.oc1").read_bytes()
    (a.output/(name+".sky")).write_bytes(sky_mask(g,oc))
    cookies = {}
    for s in doc["sources"]:
        cookie = s["emitter"].get("cookie")
        if cookie:
            import io
            from PIL import Image
            path = cookie["path"]
            cookies[path] = np.asarray(Image.open(io.BytesIO(bg.bsp.read_member(files,path.lower()))).convert("RGB"))/255
    # Recompute every reference in the exact float positions sent to SP.
    p = np.vstack((p,extra))
    trace = bg.bake(g,doc,cookies,p)[:,0]@ag.Y*.2820947918e-4
    target = trace.copy()
    adaptive = trace.copy()
    for s in sources:
        w = ri.blend(s,p)
        active = np.flatnonzero(w>0)
        for k in range(0,len(active),24):
            j = active[k:k+24]
            def dc(method):
                return ri.integrate(g,s,p[j],method)[:,0]@ag.Y*.2820947918e-4
            legacy = dc(2)
            target[j] += w[j]*(dc(64)-legacy)
            adaptive[j] += w[j]*(dc("adaptive")-legacy)
    np.savez(a.output/(name+".npz"),p=p,route=len(route),labels=labels[route],
             trace=trace,target=target,adaptive=adaptive,focus=len(ids))
    print(name,len(p),len(route),flush=True)


def install(maps,home,names,case,*,a):
    for name in names:
        rel = Path("maps")/name/"lighting"
        (home/rel).mkdir(parents=True)
        scene = Path("maps")/(name+".lightscene.json")
        os.link(a.release/scene,home/scene)
        os.link(a.output/(name+".sky"),home/rel/"grid.sky")
        for ext in ("json","bin","rho","pos","sh1","od2","oc1"):
            path = rel/("grid."+ext)
            src = a.release/path
            if name=="t1_fatal" and ext in ("od2","sh1"):
                src = a.split/name/"grid.od2" if ext=="od2" else a.contrast/path
            os.link(src,home/path)


def commands(name,case,records,*,queries,starts):
    setup = rt.commands(name,"routes",{name:[]})
    lines = ["r_lightSceneInfo "+" ".join("%.9g"%x for x in p) for p in queries[name]]
    x,y,z = starts[name]
    # setviewpos takes eye height. Noclip acceleration and view smoothing
    # otherwise move the actor only a couple of units on some maps.
    walk = ["noclip",f"setviewpos {x-16} {y} {z+24} 0 0","wait 8",
            "echo PERF_BEGIN","r_speeds 100","r_lightSceneGridProfile 1"]
    for i in range(2):
        for j in range(8):
            offset = ((7-j if i else j)-3.5)*4
            walk.extend([f"setviewpos {x+offset} {y} {z+24} 0 0","wait 8","viewpos"])
            if name=="t2_dpred":
                walk.append(f"r_cameraCaptureHDR {1+i*8+j}")
            walk.append(f"screenshot_tga {name}_{i*8+j:02d}")
            if name=="t2_dpred":
                walk.extend(["r_cameraHighlightRolloff 0","wait 3",f"screenshot_tga filmic_{i*8+j:02d}",
                             "r_cameraHighlightRolloff 1","wait 3"])
        walk.append("wait 4")
    return setup[:setup.index("r_lightSceneGridTrace 1")]+[
        "echo START_PROBES","r_lightSceneGridTrace 1",*lines,
        "r_lightSceneGridTrace 0","echo STOP_PROBES",*walk,"r_speeds 0","r_lightSceneInfo",
        "r_lightSceneGridProfile 0","echo PERF_END","echo END_"+name]


def analyze(a,name,log,q):
    data = np.load(a.output/(name+".npz"))
    n = len(data["p"])
    startup,body = log.split("BEGIN_"+name+"\n",1)
    startup = startup.rsplit("Server Initialization",1)[-1]
    cpu.require("GridReceiver ready" in startup and "ObjectDirect split loaded" in startup)
    cpu.require("GridReceiver sky=" in startup)
    dc,levels = extract(log,name,dict(p=q),np.arange(len(q)))
    np.testing.assert_allclose(dc[:n],dc[n:][::-1],atol=1e-6,rtol=0,equal_nan=True)
    np.testing.assert_equal(levels[:n],levels[n:][::-1])
    dc = dc[:n]
    old = np.full(n,np.nan)
    active = np.zeros(n,int)
    for j,row in enumerate(body.split("STOP_PROBES")[0].split("GridStart ")[1:n+1]):
        m = re.search(r"GridReceiver active=(\d+) before=(\S+)",row)
        if m:
            active[j],old[j] = int(m[1]),float(m[2])*1e-4
    np.testing.assert_equal(np.isfinite(dc),np.isfinite(old))
    performance = body.split("PERF_BEGIN",1)[1].split("PERF_END",1)[0]
    frames = {}
    receiver = {}
    for frame,us,part in re.findall(r"GridCpu (\d+) ([\d.]+) \d+ receiver=([\d.]+)",performance):
        frames[frame] = frames.get(frame,0.)+float(us)
        receiver[frame] = receiver.get(frame,0.)+float(part)
    cpu.require(len(frames)>0 and all(receiver[k]<=v+.01 for k,v in frames.items()))
    elapsed = list(frames.values())
    gpu = [float(v) for v in re.findall(r"Main View \d+: ([\d.]+)ms",performance)]
    cpu.require(len(gpu)>0)
    np.savez(a.output/(name+".sp.npz"),before=old,after=dc,active=active,level=levels[:n],
             cpuUs=elapsed,receiverUs=list(receiver.values()),gpuMs=gpu)
    print(name,n,np.isfinite(dc).sum(),(active>0).sum(),flush=True)


def run(a,names):
    capture = a.control or a.output
    if a.control:
        cpu.require(names==["t2_dpred"] and Path("build").resolve() in capture.resolve().parents
                    and capture.resolve()!=a.output.resolve())
        capture.mkdir(parents=True,exist_ok=True)
    for i in range(0,len(names),a.batch):
        group = names[i:i+a.batch]
        queries,starts = {},{}
        for name in group:
            data = np.load(a.output/(name+".npz"))
            p = data["p"]
            starts[name] = p[int(data["focus"])+16]
            queries[name] = np.vstack((p,p[::-1]))
        with TemporaryDirectory(dir=capture.resolve()) as tmp:
            root = Path(tmp)
            cfg = settings("od2")
            cfg.update(r_toneMapMode=0,r_cameraHighlightRolloff=1,
                       r_lightSceneGridReceiver=1,r_lightSceneGridGuard=0,r_lightSceneGridOcclusion=1,
                       r_lightSceneGridRecovery=1,r_lightSceneGridVisibilityFirst=1,
                       r_lightSceneGridHalf=1,r_lightSceneGridDetail=1,r_lightSceneObjectDirectCampaign=1)
            try:
                rt.run(None,root,"paired",map_names=group,executable_dir=a.bin,basepath=a.assets.resolve(),
                       install=partial(install,a=a),make_commands=partial(commands,queries=queries,starts=starts),overrides=cfg)
            except (subprocess.SubprocessError,RuntimeError):
                path = root/"paired/home/base/qconsole.log"
                if path.exists():
                    (capture/(group[0]+".failure.txt")).write_bytes(path.read_bytes()[-12000:])
                raise
            log = read(root,"paired")
            from PIL import Image
            from gzip import open as compressed
            with compressed(capture/(group[0]+".log.gz"),"wt",encoding="utf8") as stream:
                stream.write(log)
            for name in group:
                if not a.control:
                    analyze(a,name,log,queries[name])
                for j in range(16):
                    frame = f"{name}_{j:02d}"
                    path = root/"paired/home/base/screenshots"/(frame+".tga")
                    cpu.require(path.is_file())
                    with Image.open(path) as im:
                        if name=="t2_dpred":
                            hdr = path.with_name(f"exposure-{j+1:06d}.pfm")
                            (capture/hdr.name).write_bytes(hdr.read_bytes())
                            im.convert("RGB").save(capture/(frame+".png"))
                            with Image.open(path.with_name(f"filmic_{j:02d}.tga")) as filmic:
                                filmic.convert("RGB").save(capture/f"filmic_{j:02d}.png")
                        im.convert("RGB").save(capture/(frame+".jpg"),quality=91)


def report(a,names):
    rows = []
    failures = []
    for name in names:
        data = np.load(a.output/(name+".npz"))
        sp = np.load(a.output/(name+".sp.npz"))
        n = int(data["route"])
        row = dict(map=name,queries=len(data["p"]),valid=int(np.isfinite(sp["after"]).sum()),
                   active=int((sp["active"]>0).sum()),route=n)
        for k in ("cpuUs","receiverUs","gpuMs"):
            row[k+"50"],row[k+"95"] = np.percentile(sp[k],[50,95]) if len(sp[k]) else (None,None)
        focus = int(data["focus"])
        sections = {"route":slice(0,n),"controls":slice(n,focus),"walk":slice(focus,None)}
        for key,section in sections.items():
            row[key+"Valid"] = int(np.isfinite(sp["after"][section]).sum())
        for k in ("before","after"):
            err = sp[k]-data["target"]
            row[k+"Sum"] = np.nansum(abs(err))
            row[k+"Max"] = np.nanmax(abs(err))
            row[k+"Peaks"] = int(peaks(data["labels"],err[:n]).sum())
            for key,section in sections.items():
                row[k+key.title()+"Sum"] = np.nansum(abs(err[section]))
            walk = err[focus:].reshape(-1,33)
            jumps = np.diff(walk,axis=1)
            row[k+"WalkPeaks"] = int(((jumps[:,:-1]*jumps[:,1:]<0)
                    & (abs(jumps[:,:-1])>.025) & (abs(jumps[:,1:])>.025)).sum())
        delta = abs(sp["after"]-data["target"])-abs(sp["before"]-data["target"])
        row.update(better=int((delta<-.025).sum()),worse=int((delta>.025).sum()))
        row["newPeaks"] = int((peaks(data["labels"],sp["after"][:n]-data["target"][:n])
                              & ~peaks(data["labels"],sp["before"][:n]-data["target"][:n])).sum())
        for i in np.flatnonzero(delta>.025):
            failures.append([name,i,*data["p"][i],sp["before"][i],sp["after"][i],
                             data["target"][i],data["adaptive"][i],delta[i],sp["active"][i]])
        rows.append(row)
    with (a.output/"regression.csv").open("w",newline="") as stream:
        writer = csv.DictWriter(stream,fieldnames=rows[0],lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    with (a.output/"outliers.csv").open("w",newline="") as stream:
        out = csv.writer(stream,lineterminator="\n")
        out.writerow("map index x y z before after reference originalAdaptive errorIncrease lamps".split())
        out.writerows(sorted(failures,key=lambda r:-r[-2]))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["reference","sky","run","report"])
    for key in ("release","history","output","assets","bin","contrast","split"):
        parser.add_argument("--"+key,type=Path,required=key in ("release","output"))
    parser.add_argument("--names",nargs="+")
    parser.add_argument("--control",type=Path,help="capture the same t2_dpred walk with the previous DLL, without the new timer")
    parser.add_argument("--near",action="store_true",help="additional walks from high solid-angle v2 nodes")
    parser.add_argument("--batch",type=int,default=3)
    a = parser.parse_args()
    cpu.require(Path("build").resolve() in a.output.resolve().parents and 1<=a.batch<=5)
    a.output.mkdir(parents=True,exist_ok=True)
    with (DOC/"interior-layers.csv").open() as stream:
        records = {r["map"]:r for r in csv.DictReader(stream)}
    names = a.names or sorted(records)
    cpu.require(len(records)==34 and set(names)<=records.keys())
    if a.action=="sky":
        cpu.require(a.output.resolve()!=a.release.resolve())
        publish_sky(a,names,records)
    elif a.action=="reference":
        root = Path("build/relighting/rooms5")
        verify(root/"manifest.json","23b01c72eb4de7364e1b95a83b4127cfaca6d6f304cd47ece5efad6509c12599")
        a.manifest = ag.verify(root,bg.bsp.archive_view())
        for name in names:
            reference(a,name,records[name])
    elif a.action=="run":
        run(a,names)
    else:
        report(a,names)
