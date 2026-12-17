"""Offline stock lighting inventory, review ledger, validated export and LTC adapter."""
import argparse
import hashlib
import json
import re
from pathlib import Path

import numpy as np

from tools.rend2.relight_probe import gridsun
from tools.rend2.relight_probe.bspdata import Bsp, ROOT, SURF_SKY, read_member, entity_transform
from tools.rend2.relight_probe.sources import parse_map
from .capture import WORK, PILOT

LIB = Path(__file__).with_name("model-lights.json")
CHANNELS = ("direct","indirect","objects","liveDiffuse","specular","shadows","fog")
UNITS = "relative_flux_v1"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load(path, fallback=None):
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else fallback


def save(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp = path.with_suffix(path.suffix+".tmp")
    tmp.write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=1,allow_nan=False,
                              default=lambda x:x.tolist())+"\n",encoding="utf8")
    tmp.replace(path)


def unit(v):
    v = np.asarray(v,float)
    length = np.linalg.norm(v)
    if not np.isfinite(length) or length < 1e-8:
        raise ValueError("degenerate axis")
    return v/length


def transform(local, matrix, offset):
    result = local.copy()
    for key in ("start","end","center"):
        if key in local:
            result[key] = matrix@local[key]+offset
    if local["type"]=="rect":
        d = np.array(local["direction"])
        r = np.array(local["right"])
        tangent = matrix@r
        normal = unit(np.linalg.solve(matrix.T,d))
        result["direction"] = normal
        result["right"] = unit(tangent)
        bitangent = matrix@np.cross(d,r)
        # Preserve the projected area when non-uniform scaling shears a rectangle.
        result["size"] = [local["size"][0]*np.linalg.norm(tangent),
                          local["size"][1]*abs(bitangent@np.cross(normal,unit(tangent)))]
    else:
        if "direction" in local:
            result["direction"] = unit(matrix@local["direction"])
        result["radius"] *= abs(np.linalg.det(matrix))**(1/3)
    return result


def center(light):
    return np.array(light["center"]) if "center" in light else np.mean([light["start"],light["end"]],axis=0)


def lamp(id_, source, geom, color, flux, owner, role="key", group=None):
    static = role not in ("fx","moving")
    return dict(id=id_,source=source,geometry=geom,owner=owner,role=role,group=group,
                mode="static" if static else "runtime",color=color,flux=flux,units=UNITS,
                channels=dict(zip(CHANNELS,[static,static,True,not static,True,role=="key",role=="key"])))


def ltc_candidate(x):
    r = unit(x["right"])
    d = unit(np.cross(r,x["up"]))
    size = [x["halfWidth"]*2,x["halfHeight"]*2]
    geo = dict(type="rect",center=x["center"],direction=d,right=r,size=size)
    sig = json.dumps([x["name"],x["center"],x["right"],x["up"],size],default=lambda v:v.tolist())
    # These are proxies for relative power, not calibrated radiance.
    color = np.array(x["color"])
    peak = max(float(color.max()),.001)
    return lamp("ltc-"+digest(sig.encode())[:16],"shader",geo,color/peak,
                peak*x["intensity"]*np.prod(size)/512,
                dict(shader=x["name"],review=x["review"],confidence=x["confidence"],
                     animated=x["animated"],range=x["range"]),"fx" if x["animated"] else "key")


def validate(doc):
    def check(ok, msg):
        if not ok:
            raise ValueError(msg)
    def vector(x,n=3):
        a = np.array(x)
        check(a.shape==(n,) and a.dtype.kind in "iuf" and np.isfinite(a).all(),str(x))
        return a
    def axis(x):
        a = vector(x)
        check(abs(np.linalg.norm(a)-1)<.001,"invalid direction")
        return a
    check(doc["version"]==1 and doc["space"]=="JA_world" and doc["colorSpace"]=="linearRGB","format")
    check(re.fullmatch("[0-9a-f]{64}",doc["bspHash"]) and doc["map"],"BSP identity")
    sky = doc["sky"]
    check(sky["state"] in ("absent","unknown","overcast","sunny"),"sky")
    check((vector(sky["dome"])>=0).all(),"dome")
    if sky["sun"]:
        axis(sky["sun"]["direction"])
        check((vector(sky["sun"]["color"])>=0).all() and 0<sky["sun"]["diameter"]<180,"sun")
    seen = set()
    for l in doc["lights"]:
        key = l["id"]
        check(key and key not in seen and l["source"] and l["owner"],key)
        seen.add(key)
        check(l["units"]==UNITS and np.isfinite(l["flux"]) and l["flux"]>0,key)
        check((vector(l["color"])>=0).all() and max(l["color"])>0,key)
        flags = l["channels"]
        check(set(flags)==set(CHANNELS) and all(type(x)==bool for x in flags.values()),key)
        check(l["mode"] in ("static","runtime") and not (flags["direct"] and flags["liveDiffuse"]),key)
        if l["mode"]=="runtime" or l["role"] in ("fx","moving"):
            check(not flags["direct"] and not flags["indirect"],key)
        g = l["geometry"]
        kind = g["type"]
        check(kind in ("point","line","spot","rect"),key)
        if kind=="line":
            check(np.linalg.norm(vector(g["start"])-vector(g["end"]))>.001,key)
        else:
            vector(g["center"])
        if kind=="rect":
            check(abs(axis(g["direction"])@axis(g["right"]))<.001 and (vector(g["size"],2)>0).all(),key)
        else:
            check(np.isfinite(g["radius"]) and g["radius"]>0,key)
        if kind=="spot":
            axis(g["direction"])
            check(0<g["coneDegrees"]<180,key)


def to_ltc(l):
    g = l["geometry"]
    if g["type"] not in ("rect","line") or l["mode"]!="static":
        return None
    x = dict(name=l["id"],type=g["type"],color=l["color"],mode="static_full",
             intensity=l["flux"]*512/area(g))
    if g["type"]=="rect":
        x.update(center=g["center"],right=g["right"],up=np.cross(g["direction"],g["right"]),
                 halfWidth=g["size"][0]/2,halfHeight=g["size"][1]/2)
    else:
        x.update(start=g["start"],end=g["end"],radius=g["radius"])
    if "range" in l["owner"]:
        x["range"] = l["owner"]["range"]
    return x


def area(g):
    if g["type"]=="rect":
        return np.prod(g["size"])
    if g["type"]=="line":
        return 2*np.pi*g["radius"]*np.linalg.norm(np.subtract(g["end"],g["start"]))
    return 4*np.pi*g["radius"]**2


def environment(b):
    surfaces = [int(i) for i,s in enumerate(b.surfs) if b.shader_sflags[s["shader"]]&SURF_SKY]
    sun = b.shader_sun()
    evidence = dict(surfaces=surfaces,shader=sun,
                    world={k:v for k,v in b.worldspawn.items() if "sun" in k or "sky" in k or "ambient" in k})
    if surfaces:
        evidence["grid"] = gridsun.find(b.name,b._files)["suns"]
    sky = dict(state="unknown" if surfaces else "absent",dome=[0,0,0],sun=None,provisional=True)
    if surfaces and sun:
        sky.update(state="sunny",dome=[.13,.16,.22],
                   sun=dict(direction=sun["direction"],color=sun["color"]*sun["intensity"]/255,diameter=.53))
    elif surfaces and b.name=="t1_rail":
        sky.update(state="overcast",dome=[.29,.33,.44])
    return sky,evidence


def build(name):
    folder = WORK/name
    b = Bsp(name)
    lib = load(LIB)
    sky,evidence = environment(b)
    meta = dict(version=1,map=name,space="JA_world",colorSpace="linearRGB",
                bspHash=digest(read_member(b._files,f"maps/{name}.bsp")),
                libraryHash=digest(LIB.read_bytes()),libraryVersion=lib["version"],sky=sky)
    entries, refs, unknown, zones = {},[],{},{}
    def add(l,active,reason):
        if l["id"] in entries:
            raise ValueError("duplicate "+l["id"])
        entries[l["id"]] = dict(light=l,active=active,reason=reason)
    policies = {line.split(",")[0] for line in LIB.with_name("model-index.csv").read_text().splitlines()[1:]}
    for index,e in enumerate(b.entities):
        k = e["keys"]
        cls = k.get("classname","")
        path = k.get("model","").lower().replace("\\","/")
        if cls in ("fx_runner","light","misc_model_breakable") or k.get("effect"):
            refs.append(dict(index=index,entity=k))
        if cls.startswith("waypoint") or cls=="info_player_start":
            pos = list(map(float,k.get("origin","0 0 0").split()))
            cell = "_".join(str(int(np.floor(a/w))) for a,w in zip(pos,[768,768,384]))
            zones.setdefault(cell,dict(camera=pos,reviewed=False,waypoints=[]))["waypoints"].append(index)
        if path and path not in policies and not path.startswith("*"):
            unknown.setdefault(path,[]).append(index)
        rule = lib["models"].get(path)
        if not rule:
            continue
        mat,org = entity_transform(k)
        c = np.array(lib["palette"][rule["tint"]])/255
        rgb = np.where(c<=.04045,c/12.92,((c+.055)/1.055)**2.4)
        for j,local in enumerate(rule["lights"]):
            role = rule["role"] if cls=="misc_model_static" else "moving"
            owner = dict(entity=index,model=path,local=local,classname=cls,transform=mat,origin=org)
            l = lamp(f"model-{index}-{j}","model",transform(local,mat,org),rgb,rule["strength"],
                     owner,role,k.get("targetname"))
            add(l,role in ("key","fill") and not l["group"],rule["note"])
    existing = [e["light"] for e in entries.values() if e["active"]]
    raw = load(folder/"ltc.json")
    if raw is None:
        raise ValueError("Capture r_ltcExtractLights into "+str(folder/"ltc.json")+" first")
    conflicts = []
    materials = load(LIB.with_name("materials.json"))
    deferred = {}
    model_points = np.array([center(a["geometry"]) for a in existing]).reshape(-1,3)
    for x in raw["lights"]:
        policy = materials.get(x["name"],"unknown")
        if policy!="fixture":
            group = deferred.setdefault(x["name"],dict(policy=policy,count=0))
            group["count"] += 1
            continue
        if min(x["halfWidth"],x["halfHeight"])<=0 or max(x["color"])<=0:
            continue
        l = ltc_candidate(x)
        if l["id"] in entries:
            conflicts.append([l["id"],"identical"])
            continue
        near = [existing[j]["id"] for j in np.flatnonzero(np.linalg.norm(model_points-x["center"],axis=1)<12)]
        if near:
            conflicts.append([l["id"],*near])
        add(l,not (x["review"] or x["animated"] or near),"near model" if near else "renderer")
    old = load(folder/"inventory.json")
    if old and old["meta"]["bspHash"]!=meta["bspHash"]:
        raise ValueError("BSP changed; preserve the old work folder before rebuilding")
    save(folder/"inventory.json",dict(meta=meta,entries=entries,skyEvidence=evidence,
                                      conflicts=conflicts,references=refs,unknown=unknown,deferred=deferred))
    coverage = load(folder/"coverage.json",{})
    for key in zones:
        if key in coverage:
            zones[key] = coverage[key]
    save(folder/"coverage.json",zones)
    if not (folder/"edits.json").exists():
        save(folder/"edits.json",[])
    print(name,"candidates",len(entries),"conflicts",len(conflicts),"zones",len(zones))
    return export(name)


def compose(data, edits):
    active = {k:v["active"] for k,v in data["entries"].items()}
    lights = {k:v["light"].copy() for k,v in data["entries"].items()}
    doc = data["meta"].copy()
    for edit in edits:
        if not edit.get("reason"):
            raise ValueError("missing review reason")
        if "sky" in edit:
            doc["sky"] = edit["sky"]
            continue
        key = edit["id"]
        if "add" in edit:
            if key in lights or edit["add"]["id"]!=key:
                raise ValueError(key)
            lights[key] = edit["add"].copy()
            active[key] = True
        if key not in lights:
            raise ValueError("stale override "+key)
        if "active" in edit:
            if type(edit["active"])!=bool:
                raise ValueError(key)
            active[key] = edit["active"]
        for field,value in edit.get("set",{}).items():
            if field not in ("geometry","flux","color","channels","group"):
                raise ValueError(field)
            lights[key][field] = value
    doc["lights"] = [lights[k] for k in sorted(lights) if active[k]]
    validate(doc)
    return doc


def export(name, change=None, undo=False):
    folder = WORK/name
    data = load(folder/"inventory.json")
    edits = load(folder/"edits.json")
    if undo:
        edits.pop()
    if change:
        edits.append(change)
    doc = compose(data,edits)
    preview = [x for l in doc["lights"] if (x:=to_ltc(l))]
    if undo or change:
        save(folder/"edits.json",edits)
    save(folder/f"{name}.lighting.json",doc)
    save(folder/f"{name}.arealights.json",dict(lights=preview))
    print(name,len(doc["lights"]),"accepted in draft,",len(preview),"LTC")
    return doc


def publish(name,label):
    if not label.isalnum():
        raise ValueError("invalid profile")
    dest = WORK/"runs"/label/"home/base/maps"
    if not dest.is_dir():
        raise ValueError("unknown diagnostic profile")
    export(name)
    file = name+".arealights.json"
    save(dest/file,load(WORK/name/file))
    print("In game: r_ltcReloadLights")


def solver(name, fresh=False, seed=1):
    folder = WORK/name
    data = load(folder/"inventory.json")
    source = ROOT/"tools/rend2/relight_probe"
    key = dict(bsp=data["meta"]["bspHash"],seed=seed,
               code=digest(b"".join(p.read_bytes() for p in sorted(source.glob("*.py")))))
    if fresh:
        from tools.rend2.relight_probe.solve import solve
        key.update(mode="free",n_lux=12000,grid_suns=True)
        cache = folder/("fit_"+digest(json.dumps(key).encode())+".json")
        if not cache.exists():
            result = solve(name,mode="free",n_lux=12000,grid_suns=True,seed=seed,slot="_library")
            def strip(rows):
                return [{k:v for k,v in l.items() if k!="g"} for l in rows]
            save(cache,dict(lights=strip(result["lights"]),suns=strip(result["suns"])))
        fit = load(cache)
    else:
        path = ROOT/"build/relight-probe"/f"blind_{name}_free.map"
        key = dict(legacy=path.name,sha256=digest(path.read_bytes()),provenance="unverified")
        rows = [e for e in parse_map(path) if e.get("classname")=="light"]
        fit = dict(lights=[dict(origin=list(map(float,e["origin"].split())),entity=e)
                           for e in rows if "_sun" not in e],suns=[e for e in rows if "_sun" in e])
    accepted = load(folder/f"{name}.lighting.json")["lights"]
    points = np.array([center(l["geometry"]) for l in accepted])
    for l in fit["lights"]:
        l["status"] = "unexplained"
        if len(points):
            d = np.linalg.norm(points-l["origin"],axis=1)
            l["nearest"] = accepted[d.argmin()]["id"]
            l["distance"] = round(float(d.min()),2)
            if d.min()<48:
                l["status"] = "near_fixture"
    save(folder/"solver.json",dict(settings=key,**fit))
    print(name,len(fit["lights"]),"solver suggestions only")


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action",choices=["build","export","edit","undo","import","solve","publish"])
    p.add_argument("map",choices=list(PILOT))
    p.add_argument("--change",type=Path)
    p.add_argument("--seed",type=int,default=1)
    p.add_argument("--profile",default="")
    a = p.parse_args()
    if a.action=="build":
        build(a.map)
    elif a.action=="publish":
        publish(a.map,a.profile)
    elif a.action in ("import","solve"):
        solver(a.map,a.action=="solve",a.seed)
    else:
        if a.action=="edit" and not (a.change and a.change.is_file()):
            p.error("--change file required")
        export(a.map,load(a.change) if a.action=="edit" else None,a.action=="undo")
