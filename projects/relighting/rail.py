"""Consolidate static carriage luminaires by world face, away from scrolling scenery."""
from .pipeline import WORK, load, save, Bsp, compose, lamp, unit, center, to_ltc, digest, read_member
from tools.rend2.relight_probe.bspdata import in_opaque_brush
import numpy as np

F = WORK/"t1_rail"
PRIOR = "326e6978ce2cf4600a5d7dab7984aaf1c826388520588359f6e8840c9bdc683d"
CHECK = [1,2,9,13,17,31,32,49,53,60,76,81,93,100]


def fixtures(b):
    for i in range(b.world_first,b.world_first+b.world_surface_count):
        s = b.surfs[i]
        name = b.shader_names[s["shader"]]
        key = name.split("/")[-1]
        if key not in {"light_blue","light_purple","lightnewglow2","railtrim4_blue",
                       "rail_light_inside_noclip","rail_tracklight","railtrim4","rail_console5"}:
            continue
        verts = b.verts[s["fv"]:s["fv"]+s["nv"]]
        xyz = verts["xyz"].astype(float)
        p = (xyz.min(0)+xyz.max(0))/2
        x,y,z = p
        n = unit(verts["n"][0])
        size = np.clip(np.ptp(xyz,axis=0)[:2],12,80)
        c = [.58,.78,1.]
        if key=="light_blue":
            power = 34 if 9800<x<11000 else 22 if x<-2100 else 32
        elif key=="light_purple" and n[2]<-.8:
            power,c = 12,[.57,.49,1.]
        elif key=="railtrim4_blue" and n[2]<-.95:
            power,c,size = 48,[.23,.43,1.],[14,290]
        elif key=="lightnewglow2":
            # Four contiguous sections give useful penumbrae along the aisle.
            for j in range(4):
                g = dict(type="rect",center=p+[256*j-384,0,-3],right=[1,0,0],
                         direction=[0,0,-1],size=[254,16])
                yield lamp(f"aisle-{i}-{j}","shader",g,[1,.76,.68],48,
                           dict(shader=name,surface=i,range=450))
            continue
        elif key=="rail_light_inside_noclip" and x>16000 and abs(y)>200:
            p[1] = np.sign(y)*173
            n = unit([0,-np.sign(y),-.25])
            power,c,size = 24,[.34,.65,1.],[70,80]
        elif key=="rail_tracklight":
            n = np.array([0,-np.sign(y),0.])
            power,c,size = 26,[.4,.53,1.],[550,16]
        elif key=="railtrim4" and i in (6967,6968,6970,6971,6973,6975,6976,6977):
            power,c,size = 17,[.43,.69,1.],[76,10]
        elif key=="rail_console5" and 22000<x<23500 and abs(n[1])>.6:
            power,c,size = 11,[1.,.49,.23],[72,24]
        else:
            continue
        axis = np.eye(3)[np.argmin(abs(n))]
        right = unit(axis-n*(axis@n))
        if abs(right[1])>.8 and abs(n[2])>.8:
            size = size[::-1]
        g = dict(type="rect",center=p+3*n,direction=n,right=right,size=size)
        yield lamp("rail-"+str(i),"shader",g,c,power,dict(shader=name,surface=i,range=560))


def draft(b):
    data = load(F/"inventory.json")
    raw = read_member(b._files,"maps/t1_rail.bsp")
    assert digest(raw)==data["meta"]["bspHash"]
    edits = [dict(id=k,active=False,reason="Replace isolated texel fits with world panel groups. Exclude moving scenery.")
             for k,e in data["entries"].items() if e["active"]]
    extra = list(fixtures(b))
    blocked = in_opaque_brush(raw,b.shader_cflags,np.array([center(l["geometry"]) for l in extra]))
    for l,bad in zip(extra,blocked):
        if not bad:
            edits.append(dict(id=l["id"],add=l,reason="Static carriage luminaire. Power grouped by material and cabin."))
    doc = compose(data,edits)
    out = F/"route"
    save(out/"edits.json",edits)
    save(out/"t1_rail.lighting.json",doc)
    save(out/"t1_rail.arealights.json",dict(lights=[to_ltc(l) for l in doc["lights"]]))
    print("accepted",len(doc["lights"]),"blocked",[l["id"] for l,bad in zip(extra,blocked) if bad],flush=True)
    return doc


if __name__=="__main__":
    from .art_review import scan
    draft(Bsp("t1_rail"))
    scan("t1_rail",64,2,2,label="route",source=F/"route/t1_rail.lighting.json")
