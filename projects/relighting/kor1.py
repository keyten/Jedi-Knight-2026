"""Korriban tombs. One static spill per lit fire, keyed to the FX entity."""
import sys
import numpy as np
from tools.rend2.relight_probe.bspdata import in_opaque_brush
from .pipeline import WORK, Bsp, load, save, compose, lamp, center, read_member, to_ltc, unit
from .panels import frame, inside
from . import route_checks

F = WORK/"kor1"
SKY = dict(sky=dict(state="overcast",dome=[.32,.31,.29],sun=None,provisional=True),
           reason="Cloudy DOS cubemap. No directional source specified.")
CHECK = [134,125,7,30,51,115,39,164]


def fires(inv):
    models = [e["light"] for e in inv["entries"].values()
              if e["light"]["owner"].get("model","").endswith(("/brazier.md3","/torch_hang.md3","/torch_top.md3"))]
    points = np.array([center(l["geometry"]) for l in models]).reshape(-1,3)
    paired = set()
    for e in inv["references"]:
        k = e["entity"]
        if k.get("fxFile")!="env/small_fire" or int(k.get("spawnflags",0))&3:
            continue
        p = np.array(k["origin"].split(),float)
        owner = dict(fxEntity=e["index"],effect=k["fxFile"],origin=p,range=660)
        matches = np.flatnonzero(np.linalg.norm(points-p,axis=1)<18)
        if len(matches):
            j, = matches
            if j in paired:
                raise ValueError("Two flames on the same fixture")
            paired.add(j)
            a = models[j]["owner"]
            owner.update(model=a["model"],entity=a["entity"])
        g = dict(type="line",start=p+[0,0,15],end=p+[0,0,47],radius=13)
        yield lamp("fire-"+str(e["index"]),"model" if len(matches) else "manual",g,
                   [1,.34,.075],14,owner)
    if len(paired)!=len(models):
        raise ValueError("Unmatched fire fixture")


def lava(b):
    for i,s in enumerate(b.surfs):
        key = b.shader_names[s["shader"]]
        if key!="textures/korriban/kor1_lava":
            continue
        tris = b.verts["xyz"][b.surface_triangles(i)].astype(float)
        n = unit(b.verts["n"][s["fv"]].astype(float))
        p,r,wh = frame(tris,n)
        dims = np.ceil(wh/320).astype(int)
        size = wh/dims
        for j,cell in enumerate(np.ndindex(*dims)):
            u,v = (np.array(cell)+.5-dims/2)*size
            q = p+r*u+np.cross(n,r)*v
            if inside(tris,q):
                g = dict(type="rect",center=q+n*2,direction=n,right=r,size=size)
                yield lamp(f"lava-{i}-{j}","shader",g,[1,.109,.012],.31*np.prod(size)/512,
                           dict(surface=i,shader=key,range=1120),"fill")


def review(b,lights):
    changes = []
    for l in lights:
        o = l["owner"]
        if "fxEntity" not in o:
            continue
        j = o["fxEntity"]
        model = o.get("model","").split("/")[-1]
        p = o["origin"]
        flux = {"torch_hang.md3":46,"torch_top.md3":54,"brazier.md3":25,"":31}[model]
        reason = "Keep the hotter hanging flames above the smaller bowls."
        if 394<=j<=401:
            flux = 10
            reason = "Keep the short double row of bowls from washing out the steps."
        elif j in (725,726,727):
            flux = 125
            reason = "Carry the three pendants down to the sunken crossing."
        elif j in (366,367):
            flux = 63
            reason = "Lift the two flames above the raised threshold."
        elif 342<=j<=349 or j in (410,411,429,430,715,716,354,355,260,261):
            flux = 53
            reason = "Read the turn beyond the brazier."
        elif 235<=j<=242:
            flux = 34
            reason = "Light the landings from the raised bowls."
        high = model=="torch_hang.md3" or j in (366,367)
        g = dict(l["geometry"],start=p+[0,0,18],end=p+[0,0,66 if high else 54])
        changes.append(dict(id=l["id"],set=dict(flux=flux,geometry=g,
                       color=[1,.48,.19] if high else [1,.355,.088]),reason=reason))
    # Soft reflected light at the seams of the passage below the tomb.
    from .review import Scene
    scene = Scene(b)
    points = np.array([[-2304,2624,-2944],[-3232,2624,-2944],[-3200,2840,-2950],
                       [-3200,3280,-2950],[-3200,3750,-2930],[-3200,4180,-2770],[-3200,4670,-2730],
                       [-3200,3060,-2960],[-3200,3520,-2950],[-3200,3980,-2850],[-3200,4432,-2710]],float)
    q,n,ok,ids,_ = scene.surface(points,np.broadcast_to([0.,0.,1.],points.shape))
    for j,(pt,normal,i) in enumerate(zip(q,n,ids)):
        if not ok[j] or normal[2]>-.45:
            raise ValueError((j,pt,normal))
        if j<2:
            r = unit(np.cross(normal,[0,1,0]))
            g = dict(type="rect",center=pt+normal*6,direction=normal,right=r,size=[96,30])
            color = [1,.48,.18]
        else:
            axis = unit(np.cross(normal,[1,0,0]))
            p = pt+normal*19
            g = dict(type="line",start=p-axis*58,end=p+axis*58,radius=10)
            color = [.68,.83,1] if j not in (2,6,10) else [1,.62,.32]
        obj = lamp(f"passage-{j}","manual",g,color,16 if j<2 else 19,dict(surface=int(i),range=510),"fill")
        changes.append(dict(id=obj["id"],add=obj,reason="Low reflected spill in the concealed passage."))
    return changes


def design():
    b = Bsp(F.name)
    raw = read_member(b._files,"maps/kor1.bsp")
    inv = load(F/"inventory.json")
    if not (F/"before/kor1.lighting.json").exists() and not load(F/"edits.json"):
        save(F/"before/kor1.lighting.json",compose(inv,[]))
    lights = [*fires(inv),*lava(b)]
    edits = [SKY]+[dict(id=l["id"],add=l,reason="Steady fire spill, no duplicate FX layer." if "fxEntity" in l["owner"] else "Lava face.") for l in lights]
    import copy
    tuned = copy.deepcopy(edits)
    for e in tuned:
        if "add" in e and e["add"]["owner"].get("model","").endswith("torch_hang.md3"):
            e["add"]["owner"]["range"] = 1550
    for version,changes in [("reference",edits),("reviewed",tuned+review(b,lights))]:
        doc = compose(inv,changes)
        blocked = in_opaque_brush(raw,b.shader_cflags,np.array([center(l["geometry"]) for l in doc["lights"]]))
        print("Blocked",[l["id"] for l,bad in zip(doc["lights"],blocked) if bad])
        changes.extend(dict(id=l["id"],active=False,reason="Inside opaque BSP.")
                       for l,bad in zip(doc["lights"],blocked) if bad)
        doc = compose(inv,changes)
        endpoints = [l["geometry"][k] for l in doc["lights"] if l["geometry"]["type"]=="line"
                     for k in ("start","end")]
        if in_opaque_brush(raw,b.shader_cflags,np.array(endpoints)).any():
            raise ValueError("Fire or passage emitter crosses solid geometry at an endpoint")
        save(F/version/"edits.json",changes)
        save(F/version/"kor1.lighting.json",doc)
        save(F/version/"kor1.arealights.json",dict(lights=[x for l in doc["lights"] if (x:=to_ltc(l))]))
        print(version,len(doc["lights"]))


def thresholds():
    """Check the three low floor readings from both sides of the route."""
    from PIL import Image,ImageDraw
    from .art_review import inspect,Scene,Materials,Appearance
    b = Bsp(F.name)
    scene = Scene(b,Materials())
    doc = load(F/"reviewed/kor1.lighting.json")
    fx = Appearance(b,scene,doc)
    out = F/"thresholds"
    out.mkdir(exist_ok=True)
    floor = {r["entity"]:r for r in load(F/"reviewed/floor.json")["tested"]}
    sheet = Image.new("RGB",(656,600),"#101820")
    draw = ImageDraw.Draw(sheet)
    rows = []
    for j,(i,yaw) in enumerate([(845,0),(24,0),(823,90)]):
        for col in range(2):
            pos = np.array(floor[i]["point"])+[0,0,48]
            v = dict(id=f"{i}-{col}",pose=[*pos,yaw+180*col,18])
            row,rgb = inspect(scene,doc,fx,v,80,3,2,out,sky_samples=32)
            rows.append(row)
            x,y = col*328,j*200
            draw.text((x+4,y),f"{i}   yaw {v['pose'][3]}   dark {row['illumination'][-1]['dark']:.0%}",fill="white")
            sheet.paste(Image.fromarray(rgb).resize((320,180)),(x+4,y+16))
    sheet.save(F/"thresholds.png")
    save(out/"index.json",rows)


def passage(label):
    from PIL import Image, ImageDraw
    poses = [v["pose"] for v in load(F/"survey/index.json")["views"][72:76]]
    poses.extend(v["pose"] for v in load(F/"thresholds/index.json")[::2])
    # Captures must retain the real BSP name even with a separate list of poses.
    root = F/"passage"/F.name
    save(root/"survey/index.json",dict(views=[dict(pose=p) for p in poses]))
    save(root/"reviewed/kor1.lighting.json",load(F/"reviewed/kor1.lighting.json"))
    route_checks.game(root,list(range(1,len(poses)+1)),label,"reviewed",exposure="gameplay",
                      dome=True,compact=True,small=True)
    sheet = Image.new("RGB",(800,4*246),"#101820")
    draw = ImageDraw.Draw(sheet)
    for j,title in enumerate(["073","074","075","076","floor 845","floor 24","floor 823"]):
        x,y = j%2*400,j//2*246
        draw.text((x+4,y),title,fill="white")
        with Image.open(root/"captures/kor1"/f"{label}-{j}.tga") as im:
            sheet.paste(im.resize((392,220)),(x+4,y+16))
    sheet.save(F/"passage.png")


if __name__=="__main__":
    args = sys.argv[1:]
    if args==["thresholds"]:
        thresholds()
    elif args[:1]==["passage"]:
        passage(args[1])
    else:
        route_checks.run(F,CHECK,design,args,sky_samples=512,compact=True,small=True)
