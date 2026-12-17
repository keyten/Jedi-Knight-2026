"""Tier 1. Static lights for the five missions following the rail pilot."""
import sys
from collections import Counter
import numpy as np
from .pipeline import Bsp, WORK, compose, load, save, lamp, unit, center, digest, read_member, to_ltc
from .panels import frame, inside
from . import route_checks
from tools.rend2.relight_probe.bspdata import in_opaque_brush

MAPS=["t1_danger","t1_fatal","t1_inter","t1_sour","t1_surprise"]
SKIES={
 "t1_danger":([.29,.335,.42],[-.515,.799,.309],[1.07,.89,.58]),
 "t1_fatal":([.255,.31,.37],[.009,-.144,.99],[.45,.46,.38]),
 "t1_inter":([.27,.32,.42],[.04,-.818,.574],[1.12,1,.72]),
 "t1_sour":([.30,.34,.41],[.633,-.451,.629],[1.03,.88,.62]),
 "t1_surprise":([.30,.34,.41],[-.221,.342,.913],[1.03,.88,.62]),
}
PALE=[.71,.86,1]
GOLD=[1,.71,.35]
WHITE=[1,.92,.77]
PANELS={
 "t1_danger":{"light_danger":(6,PALE),"light_danger2":(15,WHITE),"light_01b":(23,PALE)},
 "t1_fatal":{"u_light02":(20,PALE),"lightnewd":(24,PALE),"tracklight":(15,GOLD),
             "trimlight":(16,[.48,.53,1]),"light2":(23,WHITE),"lights3":(12,GOLD)},
 "t1_sour":{"light_yellow":(21,[1,.78,.43])},
 "t1_surprise":{"light_yellow":(14,[1,.78,.43]),"s_light":(17,PALE)},
}
MODEL={"ceiling_light_b":18,"brace_b":7,"light_post_base_16":13,"lamp":10,
       "wall_light":24,"landing_light":3,"support":16,"cave_lamp":31,"tank_lamp":40}
CHECK={"t1_danger":[1,37,109,163],"t1_fatal":[1,28,55,82,109,136],"t1_inter":[1,2],
       "t1_sour":[1,28,37,55,73,82],"t1_surprise":[1,37,73,109,145,181,217,253],
       "t1_rail":[9,17,32]}


def sky(m):
    dome,axis,rgb=SKIES[m]
    return dict(state="sunny",dome=dome,provisional=True,
                sun=dict(direction=unit(np.array(axis,float)),color=rgb,diameter=.53))


def coverage(m,b,f):
    zones=load(f/"coverage.json")
    if m=="t1_danger":
        for i,e in enumerate(b.entities):
            k=e["keys"]
            if k["classname"] not in ("NPC_Monster_Sand_Creature","target_location","NPC_Player",
                    "target_autosave","item_medpak_instant","ref_tag","target_position",
                    "item_shield_lrg_instant","NPC_Merchant"):
                continue
            pos=np.array(k["origin"].split(),float)
            cell="_".join(map(str,np.floor(pos/[768,768,384]).astype(int)))
            z=zones.setdefault(cell,dict(camera=pos,reviewed=False,waypoints=[]))
            if i not in z["waypoints"]:
                z["waypoints"].append(i)
        save(f/"coverage.json",zones)
    return zones


def geometry(g):
    if g["type"]=="point":
        p=np.array(g["center"])
        return dict(type="line",start=p-[0,0,5],end=p+[0,0,5],radius=g["radius"])
    if g["type"]=="spot":
        n=np.array(g["direction"])
        r=unit(np.cross(n,np.eye(3)[np.argmin(abs(n))]))
        return dict(type="rect",center=g["center"],direction=n,right=r,size=[16,14])
    return g


def coolant(b):
    # The scrolling liquid has no glow mask. Keep the line inside the end caps.
    for i in range(b.world_first,b.world_first+b.world_surface_count):
        s=b.surfs[i]
        shader=b.shader_names[s["shader"]]
        if shader not in ("textures/factory/coolant_test","textures/factory/coolant_test_red"):
            continue
        pts=b.verts["xyz"][s["fv"]:s["fv"]+s["nv"]].astype(float)
        span=np.ptp(pts,axis=0)
        axis=np.argmax(span)
        radius=np.median(span)*.42
        if radius<2 or span[axis]<4*radius:
            continue
        p=(pts.min(0)+pts.max(0))/2
        h=np.eye(3)[axis]*(span[axis]/2-max(radius,22))
        g=dict(type="line",start=p-h,end=p+h,radius=radius)
        red=shader.endswith("_red")
        color=[1,.14,.045] if red else [.13,.34,1]
        flux=span[axis]*radius*.0045
        yield lamp("coolant-"+str(i),"shader",g,color,flux,
                   dict(surface=i,shader=shader,range=520),"fill")


def fills(m):
    if m=="t1_fatal":
        yield "service",[344,-632,4978],[0,0,-1],[144,200],58,PALE
        yield "hangar",[512,-1150,5032],[0,0,-1],[62,220],10,PALE
    if m=="t1_sour":
        yield "arrival",[9040,-4900,248],[0,0,-1],[230,148],22,WHITE
        yield "turn",[9440,-6000,416],[0,0,-1],[96,26],8,GOLD
        yield "landing",[9440,-6272,456],[0,0,-1],[120,120],9,WHITE
        yield "west",[4496,-3208,392],[0,0,-1],[130,240],8,WHITE
        yield "upper",[7056,-2776,376],[0,0,-1],[168,120],7,GOLD
    if m=="t1_inter":
        yield "window",[-64,-736,340],[0,1,-.45],[534,135],82,[.74,.84,1]
        yield "stone",[-64,-243,312],[0,-1,-.45],[560,184],54,[1,.82,.56]


def changes(m,b,inv):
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
        if model=="wall_light":
            tune["color"]=[1,.79,.48]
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
    if m=="t1_surprise":
        # Two hot tanks, steady spill only. The intermittent jets stay with the FX.
        for i,s in enumerate(b.surfs):
            shader=b.shader_names[s["shader"]]
            if shader!="textures/desert/s_tank":
                continue
            pts=b.verts["xyz"][s["fv"]:s["fv"]+s["nv"]].astype(float)
            p=(pts.min(0)+pts.max(0))/2
            for j,d in enumerate(np.array([[1,0,0],[-1,0,0],[0,1,0],[0,-1,0]])):
                q=p+d*(np.ptp(pts@d)/2+4)
                g=dict(type="rect",center=q,direction=d,right=np.cross(d,[0,0,1]),size=[118,102])
                l=lamp(f"tank-{i}-{j}","shader",g,[1,.15,.035],13,
                       dict(surface=i,shader=shader,range=440),"fill")
                yield dict(id=l["id"],add=l,reason="Hot band on the tank. Exclude flame jets.")
    if m=="t1_fatal":
        for l in coolant(b):
            yield dict(id=l["id"],add=l,reason="Mean spill from the red or blue coolant inside the pipe.")
    for key,p,n,size,power,rgb in fills(m):
        g=dict(type="rect",center=p,direction=unit(np.array(n,float)),right=[1,0,0],size=size)
        l=lamp("return-"+key,"manual",g,rgb,power,dict(range=1550),"fill")
        yield dict(id=l["id"],add=l,reason="Architectural bounce proxy, verify after GI.")


def design(m):
    from .capture import PILOT
    from .survey import plan,Scene
    f=WORK/m
    b=Bsp(m)
    raw=read_member(b._files,"maps/"+m+".bsp")
    inv=load(f/"inventory.json")
    assert inv["meta"]["bspHash"]==digest(raw)
    zones=coverage(m,b,f)
    atlas=load(f/"survey/index.json")
    if not atlas:
        atlas=plan(b,raw,Scene(b),zones)
        atlas["bspHash"]=digest(raw)
        for i,v in enumerate(atlas["views"],1):
            v["id"]=f"{i:03}"
    if atlas["bspHash"]!=digest(raw):
        raise ValueError("Stale survey")
    atlas["views"]=[v for v in atlas["views"] if v["zone"]!="manual"]
    extra=PILOT[m].copy()
    if m=="t1_inter":
        extra.extend([[-164,-376,108,321,10],[-34,-290,199,217,19]])
    if m=="t1_danger":
        extra.extend([[-3712,-3104,1160,270,0],[-608,-1504,850,0,0],[-2583,-2372,1232,180,16]])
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
    save(f/"checks.json",ids+CHECK[m]+{"t1_sour":[42],"t1_fatal":[89],"t1_surprise":[3,95,169,170]}.get(m,[]))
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
        scan(m,48 if m=="t1_inter" else 32,1,2,label,f/label/(m+".lighting.json"),
             sky_samples=12,prepared=(b,scene))


# Extra SP-only views include positions that did not win the automatic zone survey.
PROBES={
    "t1_fatal":[[344,-632,4352,90,12]],
    "t1_sour":[[4496,-3208,304,90,8],[7040,-2736,312,270,8],[9440,-5992,256,270,8]],
    "t1_danger":[[-3704,-3520,1152,90,0],[-3704,-2840,1152,270,0]],
}


def game(names,label):
    from . import capture as cap
    cap.WORK=WORK/"tier1-sp"
    cap.PILOT={}
    for m in names:
        f=WORK/m
        views=load(f/"survey/index.json")["views"]
        ids=CHECK[m] if m=="t1_rail" else load(f/"checks.json")
        cap.PILOT[m]=[list(map(int,views[j-1]["pose"])) for j in ids]
        cap.PILOT[m].extend(PROBES.get(m,[]))
        for suffix in ("lighting","arealights"):
            path=m+"."+suffix+".json"
            save(cap.WORK/m/path,load((f if m=="t1_rail" else f/"reviewed")/path))
    cap.capture(names,label,True,["lightmap","grid","vertex"],exposure="gameplay",
                settle=32,small=True,dome=True,sun=True)


if __name__=="__main__":
    action,*names=sys.argv[1:]
    if action=="game":
        game(names[1:],names[0])
        sys.exit()
    for m in names or MAPS:
        if action=="design":
            design(m)
        elif action in ("render","reference","reviewed"):
            render(m,["reviewed","reference"] if action=="render" else [action])
        else:
            route_checks.run(WORK/m,load(WORK/m/"checks.json"),None,[action],sky_samples=256,compact=True,small=True)
