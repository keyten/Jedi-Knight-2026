"""Taspir 2. Inherited horizontal pools and new furnace, lamp and trim profiles."""
import sys
import numpy as np
from tools.rend2.relight_probe.bspdata import in_opaque_brush
from .pipeline import WORK, Bsp, load, save, compose, lamp, center, read_member, to_ltc, unit
from .panels import frame, inside
from . import route_checks

F = WORK/"taspir2"
SKY = dict(sky=dict(state="overcast",dome=[.38,.305,.20],sun=None,provisional=True),
           reason="Same volcanic haze as Taspir 1, no shader sun.")
CHECK = [105,31,43,39,67,85,145,1]
NEW = {"textures/taspir/lamp2_bulb","textures/impdetention/lightnew",
       "textures/taspir/t_trim2","textures/taspir/panellong"}


def lava(b):
    for i in range(b.world_first,b.world_first+b.world_surface_count):
        s = b.surfs[i]
        key = b.shader_names[s["shader"]]
        if key!="textures/taspir/ore_lightemitting_lavapool":
            continue
        tris = b.verts["xyz"][b.surface_triangles(i)].astype(float)
        n = unit(b.verts["n"][s["fv"]].astype(float))
        p,r,wh = frame(tris,n)
        dims = np.ceil(wh/512).astype(int)
        size = wh/dims
        for j,cell in enumerate(np.ndindex(*dims)):
            u,v = (np.array(cell)+.5-dims/2)*size
            q = p+r*u+np.cross(n,r)*v
            if not inside(tris,q):
                continue
            g = dict(type="rect",center=q+n*3,direction=n,right=r,size=size)
            yield lamp(f"lava-{i}-{j}","shader",g,[1,.125,.015],.24*np.prod(size)/512,
                       dict(surface=i,shader=key,range=1250),"fill")


def accents(b):
    cool = [.53,.73,1]
    warm = [1,.52,.21]
    # Side lighting for the dark generator casings and the alcove around the field.
    for i,p,n in [(4586,[1680,896,200],[0,-1,0]),
                  (4588,[1680,-896,200],[0,1,0]),(4586,[2496,896,200],[0,-1,0]),
                  (4588,[2496,-896,200],[0,1,0]),(3103,[-5920,3744,1744],[0,-1,0]),
                  (3103,[-5592,3744,1744],[0,-1,0]),(3111,[-5984,3080,1744],[1,0,0])]:
        if not inside(b.verts["xyz"][b.surface_triangles(i)].astype(float),np.array(p)):
            raise ValueError((i,p))
        g = dict(type="rect",center=np.array(p)+np.array(n)*5,direction=n,right=[0,0,1],
                 size=[336,18] if p[0]>0 else [168,12])
        yield lamp(f"wall-{i}-{p[0]}","manual",g,cool,22 if p[0]>0 else 6,dict(surface=i,range=740),"fill")
    for i,x in [(464,-3456),(469,-4160)]:
        for y in (720,1600,2480,3360):
            g = dict(type="rect",center=[x,y,2076],direction=[0,0,-1],right=[0,1,0],size=[420,24])
            yield lamp(f"bridge-{i}-{y}","manual",g,cool,68,dict(surface=i,range=1380),"fill")
    # Surface, point on the underside, long axis, length, width, flux, tint.
    bays = [
        (291,[-7648,-3006,2704],0,160,14,13,cool),
        (288,[-7648,-2650,2704],0,160,14,13,cool),
        (2001,[-7648,1200,2848],1,300,26,52,cool),
        (2002,[-7670,1216,1936],0,460,22,50,cool),
        (1234,[-7200,1920,2976],1,640,80,230,cool),
        (2943,[-6900,1280,2528],0,314,28,120,warm),
        (12423,[-3808,1000,1504],1,420,25,69,cool),
        (11731,[-2480,0,1296],0,304,24,26,cool),
        (13153,[-5760,3376,1968],1,608,20,86,cool),
        (141,[0,-570,640],0,190,32,68,warm),
        (143,[0,570,640],0,190,32,68,warm),
        (433,[320,0,64],0,704,16,24,cool),
        (3222,[832,0,32],0,204,14,9,cool),
        (11148,[1304,544,64],1,144,18,14,cool),
        (11149,[1304,-544,64],1,144,18,14,cool),
        (1964,[1104,0,384],1,970,24,65,cool),
        (455,[112,340,84],0,1070,18,30,warm),
        (457,[112,-340,84],0,1070,18,30,warm),
        (800,[-7750,-1050,5024],0,2600,2200,1850,[1,.65,.38]),
    ]
    for i,p,axis,length,width,power,color in bays:
        tris = (b.patch_triangles(i) if b.surfs[i]["type"]==2 else
                b.verts["xyz"][b.surface_triangles(i)]).astype(float)
        n = unit(np.cross(tris[0,1]-tris[0,0],tris[0,2]-tris[0,0]))
        if n[2]>0:
            n = -n
        r = np.eye(3)[axis]
        p = np.array(p)-n*((np.array(p)-tris[0,0])@n)
        if not inside(tris,p):
            raise ValueError(f"Missing support at {i}")
        g = dict(type="rect",center=p+4*n,direction=n,right=r,size=[length,width])
        yield lamp(f"bay-{i}","manual",g,color,power,dict(surface=i,range=5000 if i==800 else 1800 if power>100 else 880),"fill")
    for j in range(902,908):
        k = b.entities[j]["keys"]
        assert k["model"].endswith("/tank_top.md3")
        p = np.array(k["origin"].split(),float)
        for sign in [-1,1]:
            g = dict(type="rect",center=p+[0,sign*211,0],direction=unit([0,sign,-.8]),
                     right=[1,0,0],size=[116,18])
            yield lamp(f"tank-{j}-{sign}","manual",g,cool,32,dict(entity=j,model=k["model"],range=990),"fill")
    for j in range(536,541):
        k = b.entities[j]["keys"]
        assert k["fxFile"]=="env/lava_flow2"
        p = np.array(k["origin"].split(),float)
        g = dict(type="line",start=p-[0,0,130],end=p-[0,0,14],radius=42)
        yield lamp(f"pour-{j}","manual",g,[1,.235,.033],72,dict(entity=j,effect=k["fxFile"],range=750),"fill")



def design():
    b = Bsp(F.name)
    raw = read_member(b._files,"maps/taspir2.bsp")
    inv = load(F/"inventory.json")
    if not (F/"before/taspir2.lighting.json").exists() and not load(F/"edits.json"):
        save(F/"before/taspir2.lighting.json",compose(inv,[]))
    edits = load(F/"panels/edits.json")+[SKY]
    for l in compose(inv,[])["lights"]:
        edits.append(dict(id=l["id"],set=dict(flux=23),reason="Same work lamp as Taspir 1."))
    for l in lava(b):
        edits.append(dict(id=l["id"],add=l,reason="Steady spill from the exposed face of the lava."))
    def inherited(e):
        if "add" not in e:
            return True
        l = e["add"]
        return l["owner"]["shader"] not in NEW and (not l["id"].startswith("lava-") or l["geometry"]["direction"][2]>.99)
    base = [e for e in edits if inherited(e)]
    for l in accents(b):
        edits.append(dict(id=l["id"],add=l,reason="Stationary spill from "+l["id"].split("-")[0]+" before baking."))
    for version,changes in [("reference",base),("reviewed",edits)]:
        doc = compose(inv,changes)
        blocked = in_opaque_brush(raw,b.shader_cflags,np.array([center(l["geometry"]) for l in doc["lights"]]))
        changes.extend(dict(id=l["id"],active=False,reason="Inside opaque BSP.")
                       for l,bad in zip(doc["lights"],blocked) if bad)
        doc = compose(inv,changes)
        save(F/version/"edits.json",changes)
        save(F/version/"taspir2.lighting.json",doc)
        save(F/version/"taspir2.arealights.json",dict(lights=[x for l in doc["lights"] if (x:=to_ltc(l))]))
        print(version,len(doc["lights"]),sum(blocked))


def first_pass():
    doc = load(F/"reviewed/taspir2.lighting.json")
    doc["lights"] = [l for l in doc["lights"] if not l["id"].startswith(("bridge-","wall-"))]
    save(F/"first/taspir2.lighting.json",doc)
    save(F/"first/taspir2.arealights.json",dict(lights=[to_ltc(l) for l in doc["lights"]]))


def comparison(labels):
    from PIL import Image, ImageDraw
    sheet = Image.new("RGB",(880,4*268),"#101820")
    draw = ImageDraw.Draw(sheet)
    views = load(F/"survey/index.json")["views"]
    for col,(label,version) in enumerate(zip(labels,["first","reviewed"],strict=True)):
        home = F/"captures/runs"/label/"home/base"
        actual = load(home/"maps/taspir2.arealights.json")["lights"]
        expected = load(F/version/"taspir2.arealights.json")["lights"]
        if actual!=expected:
            raise ValueError("Stale SP lights")
        for row,i in enumerate([67,85,145,39]):
            path = F/"captures/taspir2"/f"{label}-{CHECK.index(i)}.tga"
            info = load(path.with_suffix(".json"))
            if info["camera"]!=views[i-1]["pose"] or not info["dome"] or info["meter"]["meter"]!="gameplay":
                raise ValueError(path)
            x,y = 440*col,268*row
            draw.text((x+4,y),f"{i:03}   {version}   /   {len(actual)} LTC",fill="white")
            with Image.open(path) as src:
                sheet.paste(src.resize((432,243)),(x+4,y+18))
    sheet.save(F/"second.png")


if __name__=="__main__":
    args = sys.argv[1:]
    if args[:1]==["second"]:
        first_pass()
        comparison(args[1:])
    else:
        if args[:1]==["game"] and args[2:3]==["first"]:
            first_pass()
        route_checks.run(F,CHECK,design,args,sky_samples=512,compact=True)
