"""Shared daylight and separate cinematic sets for the Yavin maps."""
import sys
import numpy as np
from tools.rend2.relight_probe.bspdata import in_opaque_brush
from .pipeline import WORK, Bsp, compose, center, lamp, load, save, unit, to_ltc, read_member, digest
from .kor1 import fires
from .panels import frame
from . import route_checks

MAPS = ["yavin1","yavin1b","yavin2"]+[f"academy{i}" for i in range(1,7)]
HALL = [[-1408,272,752,270,0],[-1408,-860,717,271,2],[-1457,-1414,824,90,12]]
EXTRA = {
 "academy1":[[-350,-448,804,90,0]],
 "academy6":[[2276,-623,-149,192,46],[2159,-655,-475,185,-6],[992,1096,-314,270,18]],
 "yavin1":[[296,-4848,480,100,0],[2488,391,116,114,0],[4043,-191,-16,109,12],
           [4000,524,0,270,0],[2368,400,144,270,0]],
 "yavin1b":[[296,-4848,480,100,0],[1296,965,168,90,0],[-600,-648,480,45,0],[-1984,4416,768,45,0]],
 "yavin2":[[2516,-5520,112,180,0],[-992,-640,48,270,0],[583,4883,233,94,40],[-32,416,-208,270,5],[-992,2928,48,270,0],[-992,1410,56,135,-12],[1072,-5440,108,225,-12]]
}


def daylight(m):
    if m=="yavin2":
        return dict(state="overcast",dome=[.31,.36,.46],sun=None,provisional=True)
    hall=m.startswith("academy")
    d=[.04057,-.81755,.57443] if hall else [.19385,-.104,.9755]
    sun=dict(direction=unit(np.array(d)),color=[1.12,1,.72] if hall else [.78,.72,.51],diameter=.53)
    return dict(state="sunny",dome=[.27,.32,.42] if hall else [.24,.30,.39],sun=sun,provisional=True)


def fills(m):
    if m=="yavin1b":
        yield "aisle",[1296,1092,208],[0,0,-1],[72,308],9,[.71,.85,1],500
    if m=="yavin1":
        yield "flight-deck",[4000,-178,88],[0,0,-1],[60,56],9,[.63,.79,1],370
    if m=="yavin2":
        for key,p,size,flux,tint in [
            ("vault",[-32,416,-40],[220,88],6,[1,.54,.26]),
            ("garden",[-416,-1620,288],[208,112],9,[.74,.83,1]),
            ("entrance",[-532,-5440,296],[270,196],11,[1,.68,.35]),
            ("turn",[-1016,2896,322],[136,208],19,[1,.64,.32]),
        ]:
            yield key,p,[0,0,-1],size,flux,tint,730
    if m.startswith("academy"):
        # Reflected window light, with a warmer return from the dais.
        yield "high-north",[-1408,275,2350],[0,-1,-.6],[690,480],1800,[.74,.85,1],3400
        yield "high-south",[-1408,-1576,2350],[0,1,-.6],[690,480],1800,[.74,.85,1],3400
        yield "dais",[-1408,-1548,1060],[0,1,-.45],[632,380],160,[1,.85,.61],1700
    if m=="academy1":
        yield "cockpit",[-350,-456,812],[0,1,-.25],[94,28],2,[.44,.65,1],154
    if m=="academy6":
        for x in (1056,2672,4080):
            yield "hangar-"+str(x),[x,-460,625],[0,0,-1],[680,1300],780,[.72,.84,1],2700
        yield "lift",[992,848,620],[0,0,-1],[600,820],410,[1,.8,.55],2100


def changes(m,b,inv):
    seen=set()
    for key,row in inv["entries"].items():
        if not row["active"]:
            continue
        l=row["light"]
        g=l["geometry"]
        pos=tuple(np.round(center(g),1))
        if pos in seen or l["source"]=="shader":
            yield dict(id=key,active=False,reason="Duplicate model or mask replaced by whole fixture.")
            continue
        seen.add(pos)
        if g["type"]=="spot":
            d=np.array(g["direction"])
            geom=dict(type="rect",center=g["center"],direction=d,right=unit(np.cross(d,[0,0,1])),size=[18,14])
            yield dict(id=key,set=dict(geometry=geom,flux=28),reason="Use the two physical faces of the hangar lamp in LTC.")
        else:
            yield dict(id=key,set=dict(flux=8 if m=="academy6" else 14),reason="Spill from the existing fixture.")
    panels={"yavin1":{"light_01b":23,"light_danger":6},"yavin1b":{"light_danger":1.4},
            "yavin2":{"supports_light":8},"academy6":{"met_light01":210}}.get(m,{})
    for i,s in enumerate(b.surfs):
        shader=b.shader_names[s["shader"]]
        power=panels.get(shader.split("/")[-1])
        if not power:
            continue
        n=unit(b.verts["n"][s["fv"]].astype(float))
        p,r,size=frame(b.verts["xyz"][b.surface_triangles(i)].astype(float),n)
        g=dict(type="rect",center=p+2*n,direction=n,right=r,size=size)
        l=lamp(f"fixture-{i}","shader",g,[1,.73,.41] if m=="yavin2" else [.68,.84,1],power,
               dict(surface=i,shader=shader,range=1850 if power>50 else 680),"fill")
        yield dict(id=l["id"],add=l,reason="One emitting surface per physical fixture.")
    if m=="yavin2":
        for l in fires(inv):
            l.update(flux=60 if l["owner"]["fxEntity"] in (504,530,532,541) else 35,color=[1,.364,.093])
            yield dict(id=l["id"],add=l,reason="One steady spill per active flame.")
    for key,p,n,size,power,rgb,reach in fills(m):
        g=dict(type="rect",center=p,direction=unit(np.array(n,float)),right=[1,0,0],size=size)
        l=lamp("return-"+key,"manual",g,rgb,power,dict(range=reach),"fill")
        yield dict(id=l["id"],add=l,reason="Soft architectural return. Recheck with baked GI.")


def design(m):
    b=Bsp(m)
    f=WORK/m
    inv=load(f/"inventory.json")
    raw=read_member(b._files,"maps/"+m+".bsp")
    assert digest(raw)==inv["meta"]["bspHash"]
    def solid(points):
        return in_opaque_brush(raw,b.shader_cflags,np.array(points,float))
    atlas=load(f/"survey/index.json")
    if atlas is None:
        from .survey import plan, Scene
        atlas=plan(b,raw,Scene(b),load(f/"coverage.json"))
        atlas["bspHash"]=digest(raw)
        for j,v in enumerate(atlas["views"],1):
            v["id"]=f"{j:03}"
    if atlas["bspHash"]!=digest(raw):
        raise ValueError("Stale survey for "+m)
    poses=(HALL if m.startswith("academy") else [])+EXTRA.get(m,[])
    atlas["views"]=[v for v in atlas["views"] if v["zone"]!="cinema"]
    ids=[]
    for pose,bad in zip(poses,solid([p[:3] for p in poses])):
        if bad:
            print(m,"blocked camera",pose)
            continue
        num=len(atlas["views"])+1
        atlas["views"].append(dict(id=f"{num:03}",pose=pose,zone="cinema",waypoint=None))
        ids.append(num)
    save(f/"survey/index.json",atlas)
    save(f/"checks.json",ids)
    path=m+".lighting.json"
    if not (f/"before"/path).exists():
        save(f/"before"/path,compose(inv,[]))
    base=[dict(sky=daylight(m),reason="Cloudy training course or shared sun direction from dominant grid samples.")]
    for label,edits in [("reference",base),("reviewed",base+list(changes(m,b,inv)))]:
        doc=compose(inv,edits)
        if doc["lights"]:
            for l,bad in zip(doc["lights"],solid([center(l["geometry"]) for l in doc["lights"]])):
                if bad:
                    print(m,"blocked",l["id"])
                    edits=edits+[dict(id=l["id"],active=False,reason="Emitter in solid BSP.")]
        doc=compose(inv,edits)
        save(f/label/path,doc)
        save(f/label/"edits.json",edits)
        save(f/label/(m+".arealights.json"),dict(lights=[x for l in doc["lights"] if (x:=to_ltc(l))]))
        print(m,label,len(doc["lights"]),ids,flush=True)


def render(m,labels):
    from .art_review import scan, Scene, Materials
    from .rift import floor_check
    f=WORK/m
    b=Bsp(m)
    scene=Scene(b,Materials())
    floor_check(b,labels,f,256,scene=scene)
    small=m in ("yavin1b","yavin2")
    for label in labels:
        scan(m,32 if small else 48,2,2,label,f/label/(m+".lighting.json"),
             sky_samples=12 if small else 32,prepared=(b,scene))


def game(names,label,probes=False):
    from . import capture as cap
    cap.WORK=WORK/"yavin-sp"
    cap.PILOT={}
    for m in names:
        f=WORK/m
        views=load(f/"survey/index.json")["views"]
        ids = ({"yavin1b":[43,44,52],"yavin2":[48]}[m] if probes else load(f/"checks.json"))
        cap.PILOT[m]=[list(map(int,views[j-1]["pose"])) for j in ids]
        for suffix in ("lighting","arealights"):
            path=m+"."+suffix+".json"
            save(cap.WORK/m/path,load(f/"reviewed"/path))
    cap.capture(names,label,True,["lightmap","grid","vertex"],exposure="gameplay",
                settle=32,small=True,dome=True,sun=True)


if __name__=="__main__":
    action,*names=sys.argv[1:]
    if action in ("game","probes"):
        game(names[1:],names[0],action=="probes")
        sys.exit()
    for m in names or MAPS:
        if action in ("render","reference","reviewed"):
            render(m,["reviewed","reference"] if action=="render" else [action])
        elif action=="design":
            design(m)
        else:
            route_checks.run(WORK/m,load(WORK/m/"checks.json"),None,[action],sky_samples=256,compact=True,small=True)
