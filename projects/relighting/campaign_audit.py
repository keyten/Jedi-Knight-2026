"""Non-destructive campaign audit. Run after inventory generation, before baking."""
from collections import Counter, defaultdict
import argparse
import shutil
import csv
import json
import math
from pathlib import Path

import numpy as np

from tools.rend2.relight_probe.bspdata import archive_view, bsp_lumps
from .pipeline import WORK, SURF_SKY, area, center, compose, digest, load, read_member, save, to_ltc, validate

HERE=Path(__file__).parent
OUT=WORK/"campaign-audit"
Y=np.array([.2126,.7152,.0722])
UNITS_PER_M=33.333333
SCENE_PER_NIT=.0001
# Hand-reviewed pairs only. Never coalesce nearby fixtures by distance alone.
PAIRS={"vjun2":[(1067,1074),(1068,1073)],"taspir1":[(589,672)]}
EXCEPTIONS={
    ("t3_bounty","textures/impdetention/light_white_flare"):"flare position anchors a downlight",
    ("t3_stamp","textures/factory/pipe_current"):"mean spill only, keep animation separate",
    ("t2_wedge","textures/wedge/pillar_light"):"world faces only, exclude moving submodels",
}


def chroma(rgb):
    rgb=np.asarray(rgb,float)
    y=float(rgb@Y)
    return y,(rgb/y if y else np.zeros(3))


def photometry(light):
    """Match the linear preview before exposure, range attenuation and visibility."""
    g=light["geometry"]
    y,c=chroma(light["color"])
    row=dict(id=light["id"],colorY1=c)
    power=light["flux"]*512*y/SCENE_PER_NIT
    if g["type"] in ("rect","line"):
        nits=power/area(g)
        # A line represents the lateral surface of a cylinder. No end caps.
        row.update(luminanceNits=nits,nominalLumens=math.pi*nits*area(g)/UNITS_PER_M**2)
        ltc=to_ltc(light)
        if not np.allclose(c*nits*SCENE_PER_NIT,np.array(ltc["color"])*ltc.pop("intensity")):
            raise ValueError(light["id"])
        ltc.update(color=c,luminanceNits=nits)
        return row,ltc
    # CPU spot: preview E/pi = flux*512*Y/(pi*r_world^2) on axis in the far field.
    if g["type"]=="point":
        cd=power/UNITS_PER_M**2
        row.update(peakCandela=cd,nominalLumens=4*math.pi*cd)
        return row,None
    if g["type"]!="spot":
        raise ValueError(g["type"])
    cd=power/UNITS_PER_M**2
    outer=math.cos(math.radians(g["coneDegrees"]*.5))
    inner=outer+.3*(1-outer)
    omega=2*math.pi*(1-(inner+outer)/2)
    row.update(peakCandela=cd,nominalLumens=cd*omega,cosInner=inner,cosOuter=outer,
               falloff="linearCosine",geometry=g)
    return row,None


def environment(sky,policy):
    s=sky["sun"]
    if (s is None)!=(policy["beam"]=="none") or (sky["state"]=="absent")!=(policy["period"]=="interior"):
        raise ValueError(policy)
    if s and s["direction"][2]<=0:
        raise ValueError("Light below horizon")
    diffuse,c=chroma(sky["dome"])
    direct,dc=chroma(s["color"] if s else [0,0,0])
    z=s["direction"][2] if s else 0
    def levels(d,n):
        if min(d,n)<0 or bool(n)!=bool(s) or bool(d)!=bool(diffuse):
            raise ValueError("Invalid sky components")
        return dict(diffuseHorizontalLux=d,directNormalLux=n,globalHorizontalLux=d+n*z)
    return dict(period=policy["period"],setting=policy["setting"],beam=policy["beam"],
                domeProfile=sky["state"],domeColorY1=c,directColorY1=dc,
                toEmitter=s["direction"] if s else None,diameterDegrees=s["diameter"] if s else None,
                previewEquivalent=levels(math.pi*diffuse/SCENE_PER_NIT,math.pi*direct/SCENE_PER_NIT),
                studyOnly=levels(policy["studyDhiLux"],policy["studyDniLux"]))


def revised(doc):
    validate(doc)
    lights={l["id"]:l for l in doc["lights"]}
    patch=[]
    for keep,drop in PAIRS.get(doc["map"],[]):
        a,b=[lights[f"model-{i}-0"] for i in (keep,drop)]
        if a["owner"]["model"]!=b["owner"]["model"] or any(a[k]!=b[k] for k in ("flux","color","channels","group","mode")):
            raise ValueError("Pair changed")
        ga,gb=a["geometry"],b["geometry"]
        if (np.linalg.norm(center(ga)-center(gb))>1.001 or
                {k:v for k,v in ga.items() if k!="center"}!={k:v for k,v in gb.items() if k!="center"}):
            raise ValueError("Geometry changed")
        patch.append(dict(id=b["id"],active=False,reason="Duplicate model fixture of "+a["id"]))
        del lights[b["id"]]
    return dict(doc,lights=list(lights.values())),patch


def libraries():
    lib=load(HERE/"model-lights.json")
    with (HERE/"model-index.csv").open(encoding="utf-8-sig") as f:
        index=list(csv.DictReader(f))
    paths={r["path"]:r for r in index}
    if len(paths)!=len(index) or set(lib["models"])!={k for k,v in paths.items() if v["policy"] in ("key","fill","check","fx")}:
        raise ValueError("Model index mismatch")
    for k,r in lib["models"].items():
        if (paths[k]["policy"]!=r["role"] or int(paths[k]["templates"])!=len(r["lights"]) or
            r["tint"] not in lib["palette"] or r["strength"]<=0):
            raise ValueError(k)
        for g in r["lights"]:
            if g["type"]=="rect" and (min(g["size"])<=0 or abs(np.dot(g["direction"],g["right"]))>.001):
                raise ValueError(k)
            if g["type"]!="rect" and g["radius"]<=0:
                raise ValueError(k)
    roles=load(HERE/"glow_roles.json")
    panels=load(HERE/"panel_rules.json")
    if roles.keys() & panels.keys():
        raise ValueError("Overlapping glow rules")
    for k,r in panels.items():
        if not r.get("defer") and (r["flux"]<=0 or min(r["color"])<0):
            raise ValueError(k)
    return lib["models"],roles,panels,load(HERE/"materials.json"),Counter(r["policy"] for r in index)


def run():
    files=archive_view()
    OUT.mkdir(exist_ok=True)
    shutil.copyfile(HERE/"METHOD.md",OUT/"METHOD.md")
    model,roles,panels,materials,index=libraries()
    policy=load(HERE/"sky_review.json")
    names={p.name.split(".")[0] for p in (HERE/"maps").glob("*.lighting.json")}
    if names!=set(policy):
        raise ValueError("Incomplete sky review")
    rows={}
    exceptions=[]
    masks=defaultdict(list)
    unknown=defaultdict(dict)
    usage=defaultdict(lambda:defaultdict(list))
    for m in sorted(names):
        path=HERE/"maps"/(m+".lighting.json")
        original=load(path)
        data=read_member(files,"maps/"+m+".bsp")
        if original["map"]!=m or digest(data)!=original["bspHash"]:
            raise ValueError(m)
        sh=np.frombuffer(bsp_lumps(data)[1],dtype="S64,i4,i4")
        skyNames=[k.decode().lower() for k,s,c in sh if s&SURF_SKY]
        doc,patch=revised(original)
        edits=load(HERE/"maps"/(m+".edits.json"))+patch
        inv=load(WORK/m/"inventory.json")
        for k,ids in inv["unknown"].items():
            unknown[k][m]=len(ids)
        for k in load(WORK/m/"glow.json"):
            if k not in roles and k not in panels:
                raise ValueError("Unclassified glow "+k)
            masks[k].append(m)
        if compose(inv,edits)!=doc:
            raise ValueError("Stale edits "+m)
        sky=environment(doc["sky"],policy[m])
        sky["bspSkyMaterials"]=skyNames
        if bool(skyNames)!=(sky["period"]!="interior"):
            raise ValueError("Unexpected sky materials "+m)
        values,ltc=[],[]
        lights=doc["lights"]
        for l in lights:
            v,item=photometry(l)
            values.append(v)
            if item:ltc.append(item)
            owner=l["owner"]
            key=owner.get("model") or owner.get("shader")
            if l["source"]=="model" and key not in model:
                raise ValueError(l["id"])
            if l["source"]=="shader":
                if materials.get(key) in ("accent","background"):
                    exceptions.append((m,key))
                if key not in roles and key not in panels and key not in materials:
                    raise ValueError(key)
                if key in roles and roles[key][0]!="lamp" and (m,key) not in EXCEPTIONS:
                    raise ValueError((m,key))
            if key:usage[key][m].append(v)
        pos=np.array([center(l["geometry"]) for l in lights])
        close=[]
        for i,p in enumerate(pos):
            close.extend([lights[i]["id"],lights[j]["id"]] for j in np.flatnonzero(np.linalg.norm(pos[:i]-p,axis=1)<5))
        rows[m]=dict(count=len(lights),sources=Counter(l["source"] for l in lights),
            spots=sum(l["geometry"]["type"]=="spot" for l in lights),
            points=sum(l["geometry"]["type"]=="point" for l in lights),removed=patch,near5=close,sky=sky,
            originalHash=digest(path.read_bytes()),bspHash=doc["bspHash"],
            nitsPercentiles=np.percentile([v["luminanceNits"] for v in values if "luminanceNits" in v],[5,50,95]))
        save(OUT/(m+".lighting.json"),doc)
        save(OUT/(m+".edits.json"),edits)
        save(OUT/(m+".arealights.json"),dict(lights=ltc))
        save(OUT/(m+".photometry.json"),dict(map=m,bspHash=doc["bspHash"],sky=sky,
            worldUnitsPerMeter=UNITS_PER_M,scenePerNit=SCENE_PER_NIT,
            calibration="preview equivalent only",lights=values))
        print(m,len(lights),len(close),flush=True)
    stats={}
    for k,permap in usage.items():
        # Compare same model by flux, same material by luminance per area.
        metric="nominalLumens" if k in model else "luminanceNits"
        medians={m:float(np.median([v[metric] for v in vs])) for m,vs in permap.items()}
        stats[k]=dict(metric=metric,medians=medians,ratio=max(medians.values())/min(medians.values()),
                      counts={m:len(vs) for m,vs in permap.items()})
    save(OUT/"libraries.json",dict(modelPolicies=index,unindexedReferences=unknown,
        glow={k:dict(maps=v,role=roles.get(k),panel=panels.get(k),auto=materials.get(k)) for k,v in masks.items()},
        manualOverrides=[dict(map=m,shader=k,count=n) for (m,k),n in Counter(exceptions).items()]))
    save(OUT/"campaign.json",dict(maps=rows,modelIndex=index,models=len(model),
         glowRoles=len(roles),panels=len(panels),materials=len(materials),usage=stats,
         exceptions=[dict(map=m,shader=k,reason=v) for (m,k),v in EXCEPTIONS.items()]))


def check_pairs():
    from .pipeline import Bsp
    from .rift import floor_check
    stats={}
    for m in PAIRS:
        f=WORK/"audit-check"/m
        name=m+".lighting.json"
        save(f/"coverage.json",load(WORK/m/"coverage.json"))
        save(f/"old"/name,load(HERE/"maps"/name))
        save(f/"clean"/name,load(OUT/name))
        floor_check(Bsp(m),["old","clean"],f,256)
        a,b=[load(f/r/"floor.json")["tested"] for r in ("old","clean")]
        if [x["entity"] for x in a]!=[x["entity"] for x in b]:
            raise ValueError("Floor sample mismatch")
        stats[m]=dict(points=len(a),newlyDark=[x["entity"] for x,y in zip(a,b)
            if y["total"]<.002<=x["total"]],maxLoss=max(1-y["total"]/x["total"]
            for x,y in zip(a,b) if x["total"]>.002))
    save(OUT/"pairs.json",stats)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--check-pairs",action="store_true")
    args=parser.parse_args()
    run()
    if args.check_pairs:
        check_pairs()
