"""Compile immutable static lighting inputs. No game installation or bake."""
from collections import Counter
import json
from decimal import Decimal
import re
import shutil
import numpy as np
from tools.rend2.relight_probe.bspdata import archive_view
from .campaign_audit import HERE, UNITS_PER_M, Y, environment, photometry, revised
from .pipeline import WORK, area, digest, load, read_member, save, to_ltc

OUT=WORK/"lightscene"
FIELDS=("entity","model","shader","surface","surfaces","fxEntity","effect")


def reach(light):
    # Match the reviewed CPU preview, including explicit overrides for area lights.
    g=light["geometry"]
    if g["type"]=="point" and "range" not in light["owner"]:
        return 650*min(3,np.sqrt(light["flux"]))
    if g["type"]=="spot":
        return 650*min(3,np.sqrt(light["flux"]))
    if "range" in light["owner"]:
        return float(np.clip(light["owner"]["range"],16,8192))
    x=to_ltc(light)
    extent=max(g["size"]) if g["type"]=="rect" else max(
        2*g["radius"],np.linalg.norm(np.subtract(g["start"],g["end"])))
    return min(8192,max(extent+16,np.sqrt(area(g)*max(.05,x["intensity"]*max(x["color"]))/.01)))


def check_fog_scale(source):
    value = source.get("fogScale", 1)
    if type(value) not in (int, float, Decimal) or not 0 <= value <= 1:
        raise ValueError("Invalid fogScale")
    if value and not np.float32(float(value)):
        raise ValueError("fogScale underflow")


def load_scene(data):
    """Keep exact decimal bounds until the renderer's float range is checked."""
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate JSON key")
        return obj

    def invalid(token):
        raise ValueError("Invalid JSON number: " + token)

    doc = json.loads(data, object_pairs_hook=unique, parse_float=Decimal, parse_constant=invalid)
    for source in doc.get("sources", doc.get("lights", [])):
        check_fog_scale(source)
    # Preserve ordinary Python number types in the existing bake/export paths.
    return json.loads(data)


def source(light):
    if light["mode"]!="static" or light["channels"]["liveDiffuse"] or light["group"] is not None:
        raise ValueError("Not a constant static source: "+light["id"])
    if {"fxEntity","effect"} & light["owner"].keys():
        raise ValueError("FX-owned emitter in static input: "+light["id"])
    phot,_=photometry(light)
    g=light["geometry"].copy()
    shape=g.pop("type")
    if shape=="spot":
        del g["coneDegrees"]
        g.update({k:phot[k] for k in ("cosOuter","cosInner","falloff","peakCandela")})
    elif shape=="point":
        g.update(peakCandela=phot["peakCandela"])
    elif shape in ("rect","line"):
        g.update(luminanceNits=phot["luminanceNits"])
    else:
        raise ValueError(shape)
    g["kind"]="tube" if shape=="line" else shape
    owner=light["owner"]
    origin={k:owner[k] for k in FIELDS if k in owner}
    origin["kind"]=light["source"]
    check_fog_scale(light)
    result=dict(id=light["id"],emitter=g,colorY1=phot["colorY1"],rangeWorld=reach(light),
                origin=origin,channels={k:v for k,v in light["channels"].items() if k!="liveDiffuse"})
    if "fogScale" in light:
        result["fogScale"]=light["fogScale"]
    return result


def compile_scene(doc,policy):
    doc,_=revised(doc)
    s=environment(doc["sky"],policy)
    lux=s["previewEquivalent"]
    dome=beam=None
    if lux["diffuseHorizontalLux"]:
        dome=dict(profile=s["domeProfile"],colorY1=s["domeColorY1"],
                  diffuseHorizontalLux=lux["diffuseHorizontalLux"])
    if s["beam"]!="none":
        beam=dict(kind=s["beam"],toEmitter=s["toEmitter"],diameterDegrees=s["diameterDegrees"],
                  colorY1=s["directColorY1"],directNormalLux=lux["directNormalLux"])
    scene=dict(format="openjk.lightscene",version=1,map=doc["map"],bspSha256=doc["bspHash"],
               space="JA_world",worldUnitsPerMeter=UNITS_PER_M,colorSpace="linearRec709",
               calibration="previewEquivalent",environment=dict(period=s["period"],dome=dome,directional=beam),
               sources=[source(l) for l in sorted(doc["lights"],key=lambda x:x["id"])])
    check(scene)
    return scene


def check(scene):
    """Cross-field invariants in addition to lightscene.schema.json."""
    def unit(v):
        if not abs(np.linalg.norm(v)-1)<1e-4:
            raise ValueError("Non-unit direction")
    def chroma(v):
        if not abs(np.dot(Y,v)-1)<1e-4:
            raise ValueError("Color must have unit luminance")
    env=scene["environment"]
    if (env["period"]=="interior")!=(env["dome"] is None and env["directional"] is None):
        raise ValueError("Interior/sky mismatch")
    if env["dome"]:
        chroma(env["dome"]["colorY1"])
    if env["directional"]:
        d=env["directional"]
        chroma(d["colorY1"])
        unit(d["toEmitter"])
        if d["toEmitter"][2]<=0:
            raise ValueError("Below horizon")
    ids=set()
    for l in scene["sources"]:
        if l["id"] in ids:
            raise ValueError("Duplicate ID")
        ids.add(l["id"])
        check_fog_scale(l)
        for channel in ("direct","indirect","objects","specular","fog","shadows"):
            if type(l["channels"].get(channel)) is not bool:
                raise ValueError("Invalid channel: " + channel)
        chroma(l["colorY1"])
        g=l["emitter"]
        if g["kind"]=="point":
            if set(g)!={"kind","center","radius","peakCandela"} or len(g["center"])!=3:
                raise ValueError("Invalid point geometry")
            if not all(np.isfinite(float(v)) for v in [*g["center"],g["radius"],g["peakCandela"]]) or min(g["radius"],g["peakCandela"])<=0:
                raise ValueError("Invalid point parameters")
        if g["kind"]=="tube" and np.linalg.norm(np.subtract(g["start"],g["end"]))<=.001:
            raise ValueError("Zero-length tube")
        if g["kind"] in ("spot","rect"):
            unit(g["direction"])
            axis=g.get("right",g.get("cookie",{}).get("up"))
            if axis is not None:
                unit(axis)
                if abs(np.dot(axis,g["direction"]))>1e-4:
                    raise ValueError("Non-orthogonal axes")
        if g["kind"]=="spot" and not 0<g["cosOuter"]<g["cosInner"]<=1:
            raise ValueError("Invalid cone")


def run():
    files=archive_view()
    policies=load(HERE/"sky_review.json")
    paths=sorted((HERE/"maps").glob("*.lighting.json"))
    if {p.name[:-len(".lighting.json")] for p in paths}!=set(policies):
        raise ValueError("Incomplete sky review")
    records={}
    for path in paths:
        doc=load_scene(path.read_bytes())
        m=doc["map"]
        if path.name!=m+".lighting.json" or not re.fullmatch("[a-z0-9_]+",m):
            raise ValueError(path)
        if digest(read_member(files,"maps/"+m+".bsp"))!=doc["bspHash"]:
            raise ValueError("Wrong BSP "+m)
        scene=compile_scene(doc,policies[m])
        target=OUT/"maps"/(m+".lightscene.json")
        data=(json.dumps(scene,sort_keys=True,ensure_ascii=False,separators=(",",":"),
                         allow_nan=False,default=lambda x:x.tolist())+"\n").encode()
        if len(data)>16*1024**2:
            raise ValueError("Scene too large")
        target.parent.mkdir(parents=True,exist_ok=True)
        tmp=target.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(target)
        records[m]=dict(sha256=digest(data),bspSha256=doc["bspHash"],inputSha256=digest(path.read_bytes()),
                        libraryHash=doc["libraryHash"],bytes=len(data),
                        shapes=Counter(l["emitter"]["kind"] for l in scene["sources"]))
    save(OUT/"manifest.json",records)
    for name in ("README.md","PROMPTS.md","lightscene.schema.json","validate.ps1"):
        shutil.copyfile(HERE/"lightscene"/name,OUT/name)
    # One complete task per file, including the shared compatibility requirements.
    prompts=(OUT/"PROMPTS.md").read_text(encoding="utf8")
    tasks=re.split(r"(?m)^## (?=\d{2}\. )",prompts)
    common=tasks[0][tasks[0].index("## Общий блок"):]
    (OUT/"prompts").mkdir(exist_ok=True)
    for task in tasks[1:]:
        title,body=task.split("\n",1)
        (OUT/"prompts"/(title[:2]+".md")).write_text(
            "# "+title+"\n\n"+common+"## Задача\n"+body,encoding="utf8")
    print(len(records),sum(sum(r["shapes"].values()) for r in records.values()))


if __name__=="__main__":
    run()
