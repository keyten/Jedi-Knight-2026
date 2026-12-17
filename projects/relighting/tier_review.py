"""Shared fixture placement and SP checks."""
import numpy as np
from .pipeline import Bsp, WORK, compose, load, save, lamp, unit, center, digest, read_member, to_ltc
from .panels import frame, inside
from tools.rend2.relight_probe.bspdata import in_opaque_brush

def geometry(g):
    if g["type"]=="point":
        p=np.array(g["center"])
        return dict(type="line",start=p-[0,0,5],end=p+[0,0,5],radius=g["radius"])
    if g["type"]=="spot":
        n=np.array(g["direction"])
        r=unit(np.cross(n,np.eye(3)[np.argmin(abs(n))]))
        return dict(type="rect",center=g["center"],direction=n,right=r,size=[16,14])
    return g


def changes(m,b,inv,MODEL,PANELS,fills):
    seen=set()
    for key,row in inv["entries"].items():
        if not row["active"]:
            continue
        l=row["light"]
        model=l["owner"].get("model","").split("/")[-1].split(".")[0]
        g=geometry(l["geometry"])
        location=tuple(np.round(center(g),1))
        if l["source"]=="shader" or location in seen:
            yield dict(id=key,active=False,reason="Consolidate repeated masks and overlapping fixtures.")
            continue
        seen.add(location)
        tune=dict(geometry=g,flux=MODEL[model])
        if model=="tank_lamp":
            tune["color"]=[.42,.68,1]
        yield dict(id=key,set=tune,reason="Calibrate fixture spill and use a finite LTC emitter.")
    for i in range(b.world_first,b.world_first+b.world_surface_count):
        s=b.surfs[i]
        shader=b.shader_names[s["shader"]]
        profile=PANELS.get(m,{}).get(shader.split("/")[-1])
        if profile is None:
            continue
        n=unit(b.verts["n"][s["fv"]].astype(float))
        tris=b.verts["xyz"][b.surface_triangles(i)].astype(float)
        rect=frame(tris,n)
        if rect is None:
            continue
        p,r,size=rect
        if not inside(tris,p) or tuple(np.round(p,1)) in seen:
            continue
        seen.add(tuple(np.round(p,1)))
        power,rgb=profile
        power*=np.clip(np.prod(size)/1100,.24,1.7)
        g=dict(type="rect",center=p+2*n,direction=n,right=r,size=size)
        l=lamp(f"fixture-{i}","shader",g,rgb,power,dict(surface=i,shader=shader,range=760),"fill")
        yield dict(id=l["id"],add=l,reason="Single fixture face, mean spill independent of material animation.")
    for key,p,n,size,power,rgb in fills(m):
        g=dict(type="rect",center=p,direction=unit(np.array(n,float)),right=[1,0,0],size=size)
        l=lamp("return-"+key,"manual",g,rgb,power,dict(range=1550),"fill")
        yield dict(id=l["id"],add=l,reason="Architectural bounce proxy, verify after GI.")


def design(m,sky,changes,CHECK,extra_views):
    from .capture import PILOT
    from .survey import plan,Scene
    f=WORK/m
    b=Bsp(m)
    raw=read_member(b._files,"maps/"+m+".bsp")
    inv=load(f/"inventory.json")
    assert inv["meta"]["bspHash"]==digest(raw)
    zones=load(f/"coverage.json")
    atlas=load(f/"survey/index.json")
    if not atlas:
        atlas=plan(b,raw,Scene(b),zones)
        atlas["bspHash"]=digest(raw)
        for i,v in enumerate(atlas["views"],1):
            v["id"]=f"{i:03}"
    if atlas["bspHash"]!=digest(raw):
        raise ValueError("Stale survey")
    atlas["views"]=[v for v in atlas["views"] if v["zone"]!="manual"]
    extra=PILOT[m]+extra_views.get(m,[])
    def blocked(points):
        return in_opaque_brush(raw,b.shader_cflags,np.array(points,float))
    ids=[]
    for pose,bad in zip(extra,blocked([p[:3] for p in extra])):
        if bad:
            print("blocked camera",pose)
            continue
        i=len(atlas["views"])+1
        atlas["views"].append(dict(id=f"{i:03}",zone="manual",waypoint=None,pose=pose))
        ids.append(i)
    save(f/"survey/index.json",atlas)
    save(f/"checks.json",ids+CHECK[m])
    path=m+".lighting.json"
    if not (f/"before"/path).exists():
        save(f/"before"/path,compose(inv,[]))
    base=[dict(sky=sky(m),reason="Provisional daylight informed by grid directions and sky art.")]
    for label,edits in [("reference",base),("reviewed",base+list(changes(m,b,inv)))]:
        lights=compose(inv,edits)["lights"]
        points=[(l["id"],p) for l in lights for p in ([l["geometry"][k] for k in ("start","end")] if l["geometry"]["type"]=="line" else [])+[center(l["geometry"])]]
        if points:
            reject=sorted({i for (i,p),bad in zip(points,blocked([p for i,p in points])) if bad})
            edits=edits+[dict(id=i,active=False,reason="Emitter intersects BSP solid.") for i in reject]
            print(m,label,"blocked",len(reject),reject[:6])
        doc=compose(inv,edits)
        save(f/label/path,doc)
        save(f/label/"edits.json",edits)
        save(f/label/(m+".arealights.json"),dict(lights=[x for l in doc["lights"] if (x:=to_ltc(l))]))
        print(m,label,len(doc["lights"]),ids,flush=True)


def render(m,labels):
    from .art_review import scan,Scene,Materials
    from .rift import floor_check
    f=WORK/m
    b=Bsp(m)
    scene=Scene(b,Materials())
    floor_check(b,labels,f,256,scene=scene)
    for label in labels:
        scan(m,32,1,2,label,f/label/(m+".lighting.json"),
             sky_samples=12,prepared=(b,scene))


def game(names,label,profile):
    from . import capture as cap
    cap.WORK=WORK/profile
    cap.PILOT={}
    for m in names:
        f=WORK/m
        views=load(f/"survey/index.json")["views"]
        ids=load(f/"checks.json")
        cap.PILOT[m]=[list(map(int,views[j-1]["pose"])) for j in ids]
        for suffix in ("lighting","arealights"):
            path=m+"."+suffix+".json"
            doc=load(f/"reviewed"/path)
            # SP only accepts sunny or overcast. A zero dome is inert on enclosed maps.
            if suffix=="lighting" and doc["sky"]["state"]=="absent":
                doc["sky"]["state"]="overcast"
            save(cap.WORK/m/path,doc)
    cap.capture(names,label,True,["lightmap","grid","vertex"],exposure="gameplay",
                settle=32,small=True,dome=True,sun=True)
