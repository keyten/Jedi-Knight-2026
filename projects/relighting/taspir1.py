"""Taspir 1 static fixtures, lava pools and pouring ore."""
import sys
import numpy as np
from tools.rend2.relight_probe.bspdata import in_opaque_brush
from .pipeline import WORK, Bsp, load, save, compose, lamp, center, read_member, to_ltc, unit
from .panels import inside
from . import route_checks

F = WORK/"taspir1"
SKY = dict(sky=dict(state="overcast",dome=[.38,.305,.20],sun=None,provisional=True),reason="Warm diffuse sky through volcanic haze. Worldspawn disables shader sun.")
CHECK = [9,14,55,109,166,192,212,245]


def fixtures(b):
    cones = []
    for s in b.surfs:
        if b.shader_names[s["shader"]].endswith("/minelamp_on"):
            pts = b.verts["xyz"][s["fv"]:s["fv"]+s["nv"]]
            cones.append((pts.min(0)+pts.max(0))*.5)
    for i,s in enumerate(b.surfs[:b.world_first+b.world_surface_count]):
        key = b.shader_names[s["shader"]]
        if not key.endswith(("/ore_lightemitting","/ore_lightemitting_lavapool","/lamp_bulb")):
            continue
        pts = b.verts["xyz"][s["fv"]:s["fv"]+s["nv"]].astype(float)
        lo,hi = pts.min(0),pts.max(0)
        mid = (lo+hi)*.5
        def rect(j,p,n,r,size,intensity,reach,color=(1,.125,.015)):
            g = dict(type="rect",center=p,direction=n,right=r,size=size)
            return lamp(f"ore-{i}-{j}","shader",g,list(color),intensity*np.prod(size)/512,
                        dict(surface=i,shader=key,range=reach),"fill")
        if key.endswith("/lamp_bulb"):
            d = unit(min(cones,key=lambda q:np.linalg.norm(q-mid))-mid)
            yield rect(0,mid+d*5,d,unit(np.cross(d,[0,0,1])),[48,14],12,620,(.62,.8,1))
        elif key.endswith("_lavapool"):
            tris = b.verts["xyz"][b.surface_triangles(i)].astype(float)
            dims = np.ceil((hi-lo)[:2]/640).astype(int)
            size = (hi-lo)[:2]/dims
            for j,cell in enumerate(np.ndindex(*dims)):
                p = lo+[*((np.array(cell)+.5)*size),0]
                if inside(tris,p):
                    yield rect(j,p+[0,0,3],[0,0,1],[1,0,0],size,.24,1550)
        else:
            # Four outward sectors per height interval around each 224-unit stream.
            count = int(np.ceil((hi[2]-lo[2])/288))
            step = (hi[2]-lo[2])/count
            for j in range(count):
                for k,d in enumerate(([1,0,0],[0,1,0],[-1,0,0],[0,-1,0])):
                    p = mid+np.array(d)*115
                    p[2] = lo[2]+step*(j+.5)
                    yield rect(j*4+k,p,d,[0,0,1],[step,172],.49,850)


def design():
    b = Bsp(F.name)
    raw = read_member(b._files,"maps/taspir1.bsp")
    inv = load(F/"inventory.json")
    if not (F/"before/taspir1.lighting.json").exists() and not load(F/"edits.json"):
        save(F/"before/taspir1.lighting.json",compose(inv,[]))
    save(F/"reference/taspir1.lighting.json",compose(inv,[SKY]))
    edits = load(F/"panels/edits.json")+[SKY]
    for l in compose(inv,[])["lights"]:
        key = l["owner"]["model"].split("/")[-1]
        power = {"lamp_rotated.md3":23,"lamp2_double.md3":38,"lava_ring.md3":2.6}[key]
        edits.append(dict(id=l["id"],set=dict(flux=power),reason="Cool working lights and low amber bands on the machinery."))
    # The two crossing galleries have matching recessed bays but no luminous material.
    for x,faces in [(4544,[5670,5669,5671]),(7040,[5646,5643,5649])]:
        for y,i in zip([-96,-960,-1824],faces):
            p = np.array([x,y,1536])
            tris = b.verts["xyz"][b.surface_triangles(i)].astype(float)
            if np.max(abs(tris[:,:,2]-p[2]))>.1 or not all(inside(tris,p+[0,dy,0]) for dy in (-96,0,96)):
                raise ValueError(f"Unsupported gallery light {i}")
            g = dict(type="rect",center=p-[0,0,4],direction=[0,0,-1],right=[0,1,0],size=[192,24])
            l = lamp(f"bay-{i}","manual",g,[.63,.79,1],24,
                     dict(surface=i,range=740),"fill")
            edits.append(dict(id=l["id"],add=l,reason="Cool strip under recessed ceiling above the gallery crossing."))
    extra = list(fixtures(b))
    edits.extend(dict(id=l["id"],add=l,reason="Static emission from the BSP surface.") for l in extra)
    doc = compose(inv,edits)
    blocked = in_opaque_brush(raw,b.shader_cflags,np.array([center(l["geometry"]) for l in doc["lights"]]))
    bad = [l["id"] for l,x in zip(doc["lights"],blocked) if x]
    print("Blocked",len(bad),bad[:10])
    edits.extend(dict(id=k,active=False,reason="Emitter inside opaque geometry.") for k in bad)
    doc = compose(inv,edits)
    save(F/"reviewed/edits.json",edits)
    save(F/"reviewed/taspir1.lighting.json",doc)
    save(F/"reviewed/taspir1.arealights.json",dict(lights=[x for l in doc["lights"] if (x:=to_ltc(l))]))
    print("Sources",len(doc["lights"]))


def galleries(label,replay=False):
    """Isolate the six ceiling strips in SP, keeping all other fixtures and FX."""
    from PIL import Image, ImageDraw
    from . import capture
    capture.WORK = F/"galleries"
    poses = [[4544,-960,1208,0,18],[7040,-960,1208,180,18],
             [4496,-96,1208,0,15],[7088,-1824,1208,180,15]]
    capture.PILOT = {F.name:poses}
    folder = capture.WORK/F.name
    doc = load(F/"reviewed/taspir1.lighting.json")
    save(folder/"taspir1.lighting.json",doc)
    save(folder/"taspir1.arealights.json",load(F/"reviewed/taspir1.arealights.json"))
    sheet = Image.new("RGB",(880,272*len(poses)),"#101820")
    draw = ImageDraw.Draw(sheet)
    for col in range(2):
        run = label+str(col)
        mask = ["lightmap","vertex","grid"]+([] if col else ["manual"])
        if not replay:
            capture.capture([F.name],run,True,mask,exposure="gameplay",settle=100,dome=True)
        home = capture.WORK/"runs"/run/"home/base"
        actual = load(home/"maps/taspir1.arealights.json")
        log = (home/"qconsole.log").read_text(errors="replace")
        expected = [l for l in load(F/"reviewed/taspir1.arealights.json")["lights"]
                    if col or not l["name"].startswith("bay-")]
        if actual["lights"]!=expected or f"{len(expected)} lights, r_ltcAreaLights active" not in log:
            raise ValueError("Unexpected gallery mask")
        for j,pose in enumerate(poses):
            x,y = 440*col,272*j
            draw.text((x+4,y),f"{pose[:3]}   gallery strips {'on' if col else 'off'}",fill="white")
            section = log.partition(f"METER_taspir1_{j}\n")[2].split("METER_")[0]
            reading = [s for s in section.splitlines() if "EXPOSURE|" in s][-1]
            if "meter=gameplay" not in reading or list(map(float,reading.split("origin=")[1].split()[0].split(",")))!=pose[:3]:
                raise ValueError("Check camera or exposure")
            with Image.open(home/f"screenshots/taspir1-{j}.tga") as src:
                sheet.paste(src.resize((432,243)),(x+4,y+18))
    sheet.save(F/"galleries.png")


def detail():
    """Keep visible lava and every other source fixed while isolating lava spill."""
    from PIL import Image, ImageDraw
    from .art_review import scan
    path = F/"reviewed/taspir1.lighting.json"
    without = F/"no_lava/taspir1.lighting.json"
    doc = load(path)
    doc["lights"] = [l for l in doc["lights"] if not
                     l["owner"].get("shader","").startswith("textures/taspir/ore_lightemitting")]
    save(without,doc)
    views = [14,55,189,245,9,166,192,212]
    scan(F.name,96,3,2,"detail",path,views,sky_samples=64)
    scan(F.name,96,3,2,"no_lava",without,views[:4],sky_samples=64)
    sheet = Image.new("RGB",(784,4*236),"#101820")
    draw = ImageDraw.Draw(sheet)
    for j,(label,title) in enumerate([("no_lava","glow only"),("detail","glow + lava lighting")]):
        with Image.open(F/label/"sheet-0.png") as src:
            for k,i in enumerate(views[:4]):
                x,y = 392*j,236*k
                draw.text((x+4,y),f"{i:03}   {title}",fill="white")
                sheet.paste(src.crop((196*k,16,196*k+192,124)).resize((384,216)),(x+4,y+16))
    sheet.save(F/"lava.png")


if __name__=="__main__":
    if sys.argv[1:2]==["scan"]:
        from .art_review import scan
        for v in sys.argv[2:] or ["reference","reviewed"]:
            scan(F.name,32,2,2,v,F/v/"taspir1.lighting.json")
    elif sys.argv[1:]==["detail"]:
        detail()
    elif sys.argv[1:2]==["galleries"] and len(sys.argv)==3 and sys.argv[2].isalnum():
        galleries(sys.argv[2])
    else:
        route_checks.run(F,CHECK,design,sys.argv[1:],sky_samples=512)
