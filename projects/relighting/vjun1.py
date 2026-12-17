"""Vjun in rain. Build the lighting document from reviewed material profiles."""
import sys
import numpy as np
from tools.rend2.relight_probe.bspdata import in_opaque_brush
from .pipeline import WORK, Bsp, load, save, compose, lamp, center, read_member, to_ltc
from .panels import inside

F = WORK/"vjun1"
SKY = dict(sky=dict(state="overcast",dome=[.29,.207,.135],sun=None,provisional=True),reason="Amber cloud deck over Vjun in rain, no shader sun.")


def design():
    b = Bsp("vjun1")
    edits = load(F/"panels/edits.json")+[SKY]
    for l in load(F/"panels/vjun1.lighting.json")["lights"]:
        owner = l["owner"]
        if l["source"]=="model":
            power = {"door_frame.md3":1.25,"block_light_wall.md3":10,
                     "block_light_ceiling.md3":16,"light_wall.md3":26}[owner["model"].split("/")[-1]]
            edits.append(dict(id=l["id"],set=dict(flux=power),
                              reason="Warm jambs, white work lights and long throw over the landing pad."))
        elif l["source"]=="shader":
            w,h = sorted(l["geometry"]["size"])
            if owner["shader"].endswith("/light_blue") and w<=12:
                edits.append(dict(id=l["id"],set=dict(flux=3.5),reason="Small blue guide light."))
    # Recessed bent strips missed by a single rectangular fit. Sample only supported arms.
    def strip(surface,xy,step,count,size,color,flux):
        tris = b.verts["xyz"][b.surface_triangles(surface)].astype(float)
        assert np.ptp(tris[:,:,2])<.01
        right = [1,0,0] if step[0] else [0,1,0]
        for j in range(count):
            p = np.r_[np.array(xy)+j*np.array(step),tris[0,0,2]]
            if not all(inside(tris,p+np.array(right)*t) for t in (-size/2,0,size/2)):
                raise ValueError((surface,j))
            key = f"bend-{surface}-{right[0]}-{j}"
            geom = dict(type="rect",center=p-[0,0,3],direction=[0,0,-1],right=right,size=[size,12])
            owner = dict(shader=b.shader_names[b.surfs[surface]["shader"]],surface=surface,range=460)
            obj = lamp(key,"shader",geom,color,flux,owner,"key")
            edits.append(dict(id=key,add=obj,reason="Follow the illuminated arm of a bent ceiling strip."))
    white = [.74,.85,1]
    strip(12574,[6320,5504],[208,0],3,200,white,11)
    strip(12574,[6208,5360],[0,1],1,206,white,8)
    strip(12619,[5480,3836],[0,180],4,168,white,6)
    strip(12625,[5400,3872],[0,168],4,156,white,6)
    strip(11886,[-1504,-1750],[0,150],3,138,[1,.52,.18],5)
    strip(12590,[5770,4230],[202,0],2,192,white,9)
    strip(12601,[5960,5048],[1,0],1,212,white,11)
    strip(12646,[4424,4268],[0,1],1,194,white,11)
    strip(12630,[5048,4288],[0,1],1,108,white,9)
    strip(12595,[5992,1776],[0,1],1,72,white,7)
    strip(12596,[5992,1552],[0,1],1,72,white,7)
    doc = compose(load(F/"inventory.json"),edits)
    raw = read_member(b._files,"maps/vjun1.bsp")
    blocked = in_opaque_brush(raw,b.shader_cflags,np.array([center(l["geometry"]) for l in doc["lights"]]))
    if blocked.any():
        raise ValueError([l["id"] for l,bad in zip(doc["lights"],blocked) if bad])
    print("Sources",len(doc["lights"]))
    save(F/"reviewed/edits.json",edits)
    save(F/"reviewed/vjun1.lighting.json",doc)
    save(F/"reviewed/vjun1.arealights.json",dict(lights=[x for l in doc["lights"] if (x:=to_ltc(l))]))


CHECK = [264,193,83,103,108,169,281,317]


def compare_game(labels):
    """Change only the LTC budget or exposure bounds, keeping the final list fixed."""
    from PIL import Image, ImageDraw
    sheet = Image.new("RGB",(3*328,len(CHECK)*198),"#0d1620")
    draw = ImageDraw.Draw(sheet)
    controls = [(None,"auto"),(256,"auto"),(64,"extended")]
    folder = F/"captures/vjun1"
    views = load(F/"survey/index.json")["views"]
    stats = []
    for col,(label,(limit,mode)) in enumerate(zip(labels,controls,strict=True)):
        actual = load(F/"captures/runs"/label/"home/base/maps/vjun1.arealights.json")
        if actual!=load(F/"reviewed/vjun1.arealights.json"):
            raise ValueError(label)
        for row,i in enumerate(CHECK):
            path = folder/f"{label}-{row}.tga"
            info = load(path.with_suffix(".json"))
            if (info.get("ltcLimit"),info["exposure"])!=(limit,mode) or info["camera"]!=views[i-1]["pose"]:
                raise ValueError(path)
            with Image.open(path) as src:
                rgb = src.convert("RGB")
                y = np.asarray(rgb)@[.2126,.7152,.0722]
                if col==0:
                    stats.append(dict(view=i,readings=[]))
                stats[row]["readings"].append(dict(limit=limit or 64,mode=mode,median=float(np.median(y)),black=float((y<12).mean())))
                x,y0 = col*328,row*198
                draw.text((x+4,y0),f"{i:03}   {limit or 64} LTC   {mode}   /   Y50 {np.median(y):.1f}",fill="white")
                sheet.paste(rgb.resize((320,180)),(x+4,y0+16))
    save(F/"limits.json",stats)
    sheet.save(F/"limits.png")


def reference():
    inv = load(F/"inventory.json")
    # Only the blue markers had a profile before this map was reviewed.
    edits = [e for e in load(F/"panels/edits.json") if "add" not in e
             or e["add"]["owner"]["shader"]=="textures/impdetention/light_blue"]
    edits.append(SKY)
    save(F/"reference/edits.json",edits)
    save(F/"reference/vjun1.lighting.json",compose(inv,edits))


if __name__=="__main__":
    from . import route_checks
    args = sys.argv[1:]
    if not args:
        reference()
        design()
    elif args[0]=="game":
        route_checks.game(F,CHECK,*args[1:])
    elif args[0]=="sheet":
        route_checks.game_sheet(F,CHECK,args[1:],"reviewed")
    elif args[0]=="limits":
        compare_game(args[1:])
    elif args[0]=="detail":
        from .art_review import scan
        scan("vjun1",128,3,2,"detail",F/"reviewed/vjun1.lighting.json",CHECK,sky_samples=96)
    elif args[0]=="recheck":
        from .art_review import scan
        scan("vjun1",64,6,2,"recheck",F/"reviewed/vjun1.lighting.json",
             [34,49,142,159,193,199,249,252],sky_samples=128)
    elif args[0]=="accept":
        route_checks.accept(F,"reviewed")
    elif args[0]=="floor":
        from .rift import floor_check
        floor_check(Bsp("vjun1"),["reference","reviewed"],F,256)
    elif args[0]=="scan":
        from .art_review import scan
        for version in args[1:] or ["reference","reviewed"]:
            scan("vjun1",48,2,2,version,F/version/"vjun1.lighting.json")
    else:
        raise SystemExit("Use scan, detail, recheck, floor, game, sheet, limits or accept.")
