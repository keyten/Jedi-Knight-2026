"""Korriban finale: match baked-in fixtures to live flames."""
import sys
import numpy as np
from tools.rend2.relight_probe.bspdata import in_opaque_brush
from .pipeline import WORK, Bsp, load, save, compose, lamp, center, read_member, to_ltc, unit
from .panels import frame
from .kor1 import SKY, fires
from .taspir2 import lava
from . import route_checks

F = WORK/"kor2"
CHECK = [124,39,57,99,86,104,81,189]


def sources(b, inv):
    bowls = {}
    for i,s in enumerate(b.surfs):
        key = b.shader_names[s["shader"]]
        if key.endswith(("/brazier","/torch_hang")):
            pts = b.verts["xyz"][s["fv"]:s["fv"]+s["nv"]]
            bowls[i] = (key,(pts.min(0)+pts.max(0))*.5)
    for l in fires(inv):
        o = l["owner"]
        p = o["origin"]
        for i,(key,q) in bowls.items():
            if np.linalg.norm(q-p)<12:
                o.update(surface=i,shader=key)
                if key.endswith("/torch_hang"):
                    l["geometry"]["end"] = p+[0,0,28]
                del bowls[i]
                break
        yield l
    if bowls:
        raise ValueError(bowls)
    yield from lava(b)


def review(b, lights):
    for l in lights:
        o = l["owner"]
        if "fxEntity" not in o:
            continue
        p = o["origin"]
        high = o.get("shader","").endswith("/torch_hang")
        flux = 210 if high else (70 if p[0]>9000 else 40)
        g = dict(l["geometry"],start=p+[0,0,18],end=p+[0,0,28 if high else 54])
        yield dict(id=l["id"],set=dict(flux=flux,geometry=g,
                   color=[1,.48,.19] if high else [1,.355,.088]),
                   reason="Carry the pendants down to the curved gallery." if high else "Warm bowl spill.")
    for i,s in enumerate(b.surfs):
        key = b.shader_names[s["shader"]]
        if not key.endswith(("/light_whited","/doortrim01d","/light_blue")):
            continue
        tris = b.verts["xyz"][b.surface_triangles(i)].astype(float)
        n = unit(b.verts["n"][s["fv"]].astype(float))
        p,r,wh = frame(tris,n)
        g = dict(type="rect",center=p+n*2,direction=n,right=r,size=wh)
        l = lamp(f"panel-{i}","shader",g,[.78,.88,1],(46 if key.endswith("light_blue") else 22 if key.endswith("01d") else 9),
                 dict(surface=i,shader=key,range=550),"fill")
        yield dict(id=l["id"],add=l,reason="Visible ship or infirmary fixture.")


    for name,p,n,axis,size,flux,color in [
        ("descent",[10848,2672,-2524],[-2,0,-3],[0,1,0],[96,980],32,[.97,.73,.49]),
        ("west-slope",[13096,-952,-2360],[2,0,-1],[0,1,0],[340,184],125,[1,.61,.38]),
        ("east-slope",[15136,-952,-2376],[-2,0,-1],[0,1,0],[340,184],125,[1,.61,.38]),
    ]:
        g = dict(type="rect",center=p,direction=unit(np.array(n,float)),right=axis,size=size)
        l = lamp("bounce-"+name,"manual",g,color,flux,dict(range=1600),"fill")
        yield dict(id=l["id"],add=l,reason="Reflected light following the slope of the vault.")

    # Broad bounce proxies on architectural surfaces, in map units.
    for name,p,size,flux,color in [
        ("threshold",[10320,2672,-2232],[160,92],10,[.83,.80,.73]),
        ("landing",[11296,2672,-2816],[28,104],9,[1,.59,.31]),
        ("broken-stair",[10824,5960,-3436],[264,390],45,[1,.54,.29]),
        ("vault",[14112,-848,-2172],[280,1712],870,[.65,.72,1]),
        ("arch",[14112,308,-2240],[880,352],290,[.68,.74,1]),
        ("west",[13248,-924,-2256],[176,1440],460,[1,.59,.36]),
        ("east",[14976,-924,-2256],[176,1440],460,[1,.59,.36]),
    ]:
        g = dict(type="rect",center=p,direction=[0,0,-1],right=[1,0,0],size=size)
        l = lamp("bounce-"+name,"manual",g,color,flux,dict(range=1980 if flux>100 else 920),"fill")
        yield dict(id=l["id"],add=l,reason="Art-directed reflected light along the ceiling. Recheck after GI.")


def design():
    b = Bsp(F.name)
    raw = read_member(b._files,"maps/kor2.bsp")
    inv = load(F/"inventory.json")
    survey = load(F/"survey/index.json")
    ship = dict(id="189",pose=[13248,3540,-3020,90,0],zone="ship",waypoint=None)
    if len(survey["views"])==188:
        survey["views"].append(ship)
        save(F/"survey/index.json",survey)
    assert survey["views"][188]==ship
    if not (F/"before/kor2.lighting.json").exists() and not load(F/"edits.json"):
        save(F/"before/kor2.lighting.json",compose(inv,[]))
    lights = list(sources(b,inv))
    edits = [SKY]+[dict(id=l["id"],add=l,reason="One spill per permanent flame." if "fxEntity" in l["owner"] else "Lava face.") for l in lights]
    import copy
    tuned = copy.deepcopy(edits)
    for e in tuned:
        if "add" in e and e["add"]["owner"].get("shader","").endswith("/torch_hang"):
            e["add"]["owner"]["range"] = 1550
    for version,changes in [("reference",edits),("reviewed",tuned+list(review(b,lights)))]:
        doc = compose(inv,changes)
        blocked = in_opaque_brush(raw,b.shader_cflags,np.array([center(l["geometry"]) for l in doc["lights"]]))
        print("Blocked",[l["id"] for l,bad in zip(doc["lights"],blocked) if bad])
        changes.extend(dict(id=l["id"],active=False,reason="Inside opaque BSP.")
                       for l,bad in zip(doc["lights"],blocked) if bad)
        doc = compose(inv,changes)
        endpoints = [l["geometry"][k] for l in doc["lights"] if l["geometry"]["type"]=="line"
                     for k in ("start","end")]
        if in_opaque_brush(raw,b.shader_cflags,np.array(endpoints)).any():
            raise ValueError("Fire crosses solid geometry at an endpoint")
        save(F/version/"edits.json",changes)
        save(F/version/"kor2.lighting.json",doc)
        save(F/version/"kor2.arealights.json",dict(lights=[x for l in doc["lights"] if (x:=to_ltc(l))]))
        print(version,len(doc["lights"]))


def stairs(label):
    from PIL import Image, ImageDraw
    views = load(F/"survey/index.json")["views"]
    poses = [views[i-1]["pose"] for i in [58,64,65,66,75,76]]
    floor = load(F/"reference/floor.json")["tested"]
    for i,yaw in [(90,0),(93,180)]:
        x,y,z = next(r["point"] for r in floor if r["entity"]==i)
        poses.append([int(x),int(y),int(z)+48,yaw,5])
    root = F/"stairs"/F.name
    save(root/"survey/index.json",dict(views=[dict(pose=p) for p in poses]))
    save(root/"reviewed/kor2.lighting.json",load(F/"reviewed/kor2.lighting.json"))
    route_checks.game(root,list(range(1,len(poses)+1)),label,"reviewed",exposure="gameplay",
                      dome=True,compact=True,small=True)
    sheet = Image.new("RGB",(960,4*290),"#101820")
    draw = ImageDraw.Draw(sheet)
    for j,title in enumerate(["058","064","065","066","075","076","floor 90","floor 93"]):
        x,y = j%2*480,j//2*290
        draw.text((x+4,y),title,fill="white")
        path = root/"captures/kor2"/f"{label}-{j}.tga"
        assert load(path.with_suffix(".json"))["camera"]==poses[j]
        with Image.open(path) as im:
            sheet.paste(im,(x,y+18))
    sheet.save(F/"stairs.png")


if __name__=="__main__":
    if sys.argv[1:2]==["stairs"]:
        stairs(sys.argv[2])
    else:
        route_checks.run(F,CHECK,design,sys.argv[1:],sky_samples=512,compact=True,small=True)
