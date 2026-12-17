"""Authored stock hoth3 lighting pass. Rebuild from the saved pilot, never stack gains."""
import numpy as np
from .pipeline import WORK, Bsp, load, save, digest, compose, export, center, lamp, read_member, entity_transform, unit
from tools.rend2.relight_probe.bspdata import in_opaque_brush

F = WORK/"hoth3"
BASE = F/"art/before"
ICE = [.38,.65,1]
STEEL = [.66,.86,1]
WARM = [1,.76,.51]


def design(b,lights):
    edits = []
    def remove(l,reason):
        edits.append(dict(id=l["id"],active=False,reason=reason))
    def add(key,geo,color,power,owner,reason,role="key"):
        obj = lamp(key,"manual",geo,color,power,owner,role)
        edits.append(dict(id=key,add=obj,reason=reason))
    def panel(key,pos,size,color,power,owner,reason,role="key",right=(1,0,0)):
        add(key,dict(type="rect",center=pos,direction=[0,0,-1],right=list(right),size=size),
            color,power,owner,reason,role)
    clusters = {}
    for l in lights:
        owner = l["owner"]
        k = owner.get("model",owner.get("shader","")).split("/")[-1]
        g = l["geometry"]
        x,y,z = p = center(g)
        def tune(power,color,why):
            edits.append(dict(id=l["id"],set=dict(flux=round(float(power),3),color=color),reason=why))
        if l["id"]=="manual-clinic-door":
            remove(l,"Replace floating test panel with actual aisle fixtures.")
        elif k=="light_01b":
            remove(l,"Use one emitter for the complete recessed fixture.")
            key = next((k for k in clusters if np.linalg.norm(p-k)<30),tuple(p))
            clusters.setdefault(key,[]).append(l)
        elif k=="light_blue":
            remove(l,"Rebuild the five marker lamps with enough reach for the ice chute.")
        elif k=="lights_tube":
            if 1700<x<2400 and z>150:
                tune(18,STEEL,"Carry light from the overhead banks to the lower catwalk.")
            elif x<0:
                remove(l,"Short extraction range stops above the cargo. Keep the tilted fixture.")
                add("bay-"+l["id"],g,STEEL,118,dict(shader=owner["shader"],original=l["id"],range=960),
                    "High bay work light over cargo.")
            else:
                tune(l["flux"]*(6 if x>8500 and z>50 else 3.4 if x>8500 else 2.3),
                     STEEL,"Keep blue-white pool under each hangar tube.")
        elif k=="light_ceiling":
            tune(l["flux"]*(3.1 if z>600 else 4.2),[1,.91,.81],"Soft warm ceiling grid in occupied rooms.")
        elif k=="light_wall.md3":
            tune(4 if x>8500 else 2.6,WARM,"Warm doorway rhythm, stronger on the broken perimeter.")
        elif k=="light_wallbeam.md3":
            tune(17,ICE,"Blue vertical ribs frame the power hall.")
        elif k=="heater_coil.md3":
            tune(2.4,[1,.205,.038],"Local amber heat without flooding the room.")
        elif k=="light_floor.md3":
            tune(1.45,[.8,.91,1],"Low path markers, keep the overhead key dominant.")
        elif k=="bed_lamp.md3":
            tune(1.85,[.8,.92,1],"Reading pool on bed.")
        elif k=="bacta_tank.md3":
            tune(9,[.18,.53,1],"Cyan cylinder spill in the infirmary.")
        elif k=="floorlight.md3":
            tune(3.2,[1,.86,.65],"Portable work lamp aimed across debris.")
    for group in clusters.values():
        p = np.mean([center(l["geometry"]) for l in group],axis=0)
        x,y,z = p
        panel("recess-"+group[0]["id"],p-[0,0,2],[18,18],STEEL if x<0 else [1,.94,.86],
              68 if x<0 else 9 if z<150 else 16,
              dict(shader=group[0]["owner"]["shader"],parts=[l["id"] for l in group]),
              "One downlight per lens, clear of the trim.")
    for i,s in enumerate(b.surfs):
        shader = b.shader_names[s["shader"]]
        if shader not in ("textures/colors/white","textures/impdetention/light_blue") or not s["nv"]:
            continue
        v = b.verts[s["fv"]:s["fv"]+s["nv"]]
        xyz = v["xyz"].astype(float)
        p,n = xyz.mean(0),v["n"][0].astype(float)
        x,y,z = p
        if shader.endswith("light_blue"):
            axis = np.eye(3)[np.argmin(abs(n))]
            geo = dict(type="rect",center=p+n*2,direction=n,right=np.cross(axis,n)/np.linalg.norm(np.cross(axis,n)),size=[10,10])
            add(f"chute-{i}",geo,ICE,13,dict(surface=i),"Blue wayfinding along the upper snow shaft.")
        elif n[2]<-.99 and 9.9<np.linalg.norm(np.ptp(xyz,axis=0))<11.2:
            # Only the downward 4 x 10 faces of the white six-sided inserts.
            if not np.allclose(sorted(np.linalg.norm(xyz-xyz[0],axis=1)),[0,4,10,np.hypot(4,10)],atol=.15):
                continue
            right = xyz[np.argmin(abs(np.linalg.norm(xyz-xyz[0],axis=1)-10))]-xyz[0]
            clinic = x<4150 and y>0
            panel(f"pin-{i}",p-[0,0,2],[10,4],[.73,.88,1] if clinic else [1,.85,.67],
                  3.6 if clinic else 5.5,dict(surface=i,shader=shader),
                  "Recessed white service lamp omitted from shader extraction.",right=right/np.linalg.norm(right))
    for i,e in enumerate(b.entities):
        k = e["keys"]
        if k.get("model","").endswith("/console_on.md3"):
            m,o = entity_transform(k)
            geo = dict(type="rect",center=m@[16,2,48]+o,direction=unit(m[:,0]),
                       right=unit(m[:,1]),size=[19,14])
            add(f"display-{i}",geo,[.35,1,.76],.85,dict(entity=i,model=k["model"],range=110),
                "Short green spill from powered terminals only.","fill")
        if k.get("model","").endswith("/hall.md3"):
            pos = np.fromstring(k["origin"],sep=" ")
            a = np.radians(float(k.get("angle",0)))
            panel(f"ice-{i}",pos+[0,0,53],[146,50],ICE,10,dict(entity=i,model=k["model"],range=235),
                  "Soft transmitted light through the crown of the ice tunnel.","fill",[np.cos(a),np.sin(a),0])
    for i,y in [(9658,-736),(9664,-928)]:
        panel(f"store-{i}",[5200,y,537],[116,16],[1,.9,.78],18,dict(surface=i),
              "Storage aisle white strips.")
    # Ice faces traced above the collapse, access bends and console room.
    for i,p,n,size,power in [
        (76,[9200,-2050,570],[-.11,-.78,-.62],[290,180],255),
        (12068,[10400,-2050,159],[.5,0,-.87],[164,94],56),
        (275,[8400,125,110],[-.13,.14,-.98],[100,72],15),
        (12322,[6652,460,8],[.57,-.07,-.82],[74,46],6),
        (12217,[7020,660,28],[0,0,-1],[102,62],11),
        (12217,[7292,798,25],[.35,.55,-.76],[66,44],6)]:
        normal = unit(n)
        geo = dict(type="rect",center=np.array(p)+normal*8,direction=normal,
                   right=unit(np.cross(normal,[0,1,0])),size=size)
        add(f"frost-{i}-{p[0]}",geo,ICE,power,dict(surface=i),
            "Soft skylight through fractured ice. Local substitute for transmission.","fill")
    return edits


def main():
    doc = load(BASE/"hoth3.lighting.json")
    if digest((BASE/"hoth3.lighting.json").read_bytes())!="d783951d01b1a9207171f1ed43c8f91db3821394fc6b1bbcb495e7722dadc6c1":
        raise ValueError("Different starting list")
    b = Bsp("hoth3")
    raw = read_member(b._files,"maps/hoth3.bsp")
    assert digest(raw)==doc["bspHash"]
    before = load(BASE/"edits.json")
    current = load(F/"edits.json")
    if current!=before and current!=load(F/"art/applied.json"):
        raise ValueError("Preserve new manual edits before rebuilding")
    edits = before+design(b,doc["lights"])
    result = compose(load(F/"inventory.json"),edits)
    new = [l for l in result["lights"] if l["source"]=="manual"]
    blocked = in_opaque_brush(raw,b.shader_cflags,np.array([center(l["geometry"]) for l in new]))
    print("in solid",[l["id"] for l,bad in zip(new,blocked) if bad])
    if any(blocked):
        raise ValueError("Move blocked emitters")
    save(F/"art/applied.json",edits)
    save(F/"edits.json",edits)
    export("hoth3")


if __name__=="__main__":
    main()
