"""First art pass for the stock t3_rift BSP. Generate candidates away from live exports."""
import numpy as np
from .pipeline import (WORK, Bsp, load, save, lamp, digest, read_member, compose,
                       center, unit, to_ltc, ltc_candidate)
from .review import Scene, camera, pack_lights, shade
from tools.rend2.relight_probe.bspdata import in_opaque_brush

F = WORK/"t3_rift"
PRIOR = "324e72e5d0516ea2b5309b437557bdc79afa388d5c6cee75916008223891fc3a"
WALL = [.26,.61,1.]
VIOLET = [.53,.42,1.]
PALE = [.54,.83,1.]


def crystal(l):
    owner = l["owner"]
    name = owner["model"].split("/")[-1][:-4]
    power,color = {
        "crystal_pilar_b":(135, WALL),
        "crystal_wall":(155, PALE),
        "crystal_pilar":(26, WALL),
        "crystal_floor":(32, VIOLET),
        "crystal_wall_lamp":(42, WALL),
        "crystal_lamp":(24, VIOLET)
    }[name]
    g = l["geometry"]
    if g["type"]=="point":
        axis = unit(np.array(owner["transform"])[:,2])
        radius = g["radius"]
        p = center(g)
        g = dict(type="line",start=p-axis*radius*.85,end=p+axis*radius*.85,radius=.62*radius)
    return dict(id=l["id"],active=True,set=dict(geometry=g,flux=power,color=color),
                reason="Static crystal core. Match the local pillar or sconce, keep distant stone legible.")


def strips(items):
    # Keep the dominant texel fits. Group nearby facets only on the same oriented plane.
    groups = []
    for x in sorted(items,key=lambda x:-x["litArea"]):
        if x["name"] not in ("textures/rift/newcolumn","textures/rift/stone_rim") or x["animated"]:
            continue
        if x["review"] or min(x["halfWidth"],x["halfHeight"])<=0:
            continue
        c = np.array(x["center"])
        n = unit(np.cross(x["right"],x["up"]))
        for p,d,parts in groups:
            if d@n>.90 and abs((c-p)@d)<10 and np.linalg.norm(c-p)<96 and x["name"]==parts[0]["name"]:
                parts.append(x)
                break
        else:
            groups.append((c,n,[x]))
    for _,n,parts in groups:
        x = parts[0]
        rim = x["name"].endswith("stone_rim")
        area = sum(t["litArea"] for t in parts)
        if not rim and area<52:
            continue
        original = ltc_candidate(x)
        g = original["geometry"]
        p = np.average([t["center"] for t in parts],axis=0,weights=[t["litArea"] for t in parts])
        if len(parts)>1:
            delta = np.subtract([t["center"] for t in parts],p)
            axis = delta[np.argmax(np.linalg.norm(delta,axis=1))]
            if np.linalg.norm(np.cross(axis,n))>1:
                right = unit(axis-(axis@n)*n)
                g.update(right=right,size=[np.ptp(delta@right)+12,12])
        g.update(center=p+n*1.75)
        g["size"] = np.maximum(g["size"],10.)
        flux = min(21,6+area*.095) if rim else min(36,6+area*.065)
        color = np.array(x["color"])/max(x["color"])
        yield lamp("rune-"+original["id"],"shader",g,.48*color+.52*np.array(VIOLET if rim else WALL),
                   float(flux),dict(shader=x["name"],parts=len(parts),litArea=area,range=420 if rim else 550),"fill")


def additions(b):
    # The crystal outcrops in world geometry are separate from the MD3s.
    clusters = []
    for i in range(b.world_first,b.world_first+b.world_surface_count):
        s = b.surfs[i]
        if b.shader_names[s["shader"]]!="textures/rift/env_crystal":
            continue
        xyz = b.verts["xyz"][s["fv"]:s["fv"]+s["nv"]]
        for group in clusters:
            if np.linalg.norm(group[0][1].mean(0)-xyz.mean(0))<110:
                group.append((i,xyz))
                break
        else:
            clusters.append([(i,xyz)])
    for group in clusters:
        xyz = np.concatenate([t for i,t in group])
        p = (xyz.max(0)+xyz.min(0))*.5
        axis = np.eye(3)[np.argmax(np.ptp(xyz,axis=0))]
        d = axis*max(8,np.ptp(xyz,axis=0).max()*.35)
        yield lamp("outcrop-"+str(group[0][0]),"shader",
                   dict(type="line",start=p-d,end=p+d,radius=12),VIOLET,45,
                   dict(shader="textures/rift/env_crystal",surfaces=[i for i,t in group]))


def entrance():
    # The only sky opening is around a bend. The shaft walls were traced
    # from the player start and three stations along the descent.
    for surface,point,axis,size,power in [
            (8595,[2272,7464,4287],[0,-.47,-1],[72,68],68),
            (8595,[2260,7384,4150],[0,-.45,-1],[58,52],25),
            (8595,[2262,7232,3874],[0,-.56,-1],[52,44],27),
            (8595,[2262,7136,3720],[0,-.66,-1],[64,54],44),
            (8595,[2224,6864,3290],[0,-.4,-1],[64,68],51)]:
        g = dict(type="rect",center=point,direction=unit(axis),right=[1,0,0],size=size)
        yield lamp("shaft-"+str(point[1]),"manual",g,[.41,.79,1],power,
                   dict(surface=surface,range=620),"fill")


def cavern():
    # Broad diffuse fill at the black BSP caps above and below the chasm.
    for surface,p,power in [
            (7198,[-500,-700,-4940],1350),
            (7198,[2100,-1930,-4930],750),
            (7205,[-440,-550,3300],2100),
            (7199,[-800,3300,4800],1250),
            (7199,[2000,6000,4800],385)]:
        g = dict(type="rect",center=p,direction=[0,0,1 if p[2]<0 else -1],
                 right=[1,0,0],size=[1200,1050])
        yield lamp("rift-"+str(p[1]),"manual",g,[.24,.5,1],power,
                   dict(surface=surface,range=7600),"fill")


def ledges():
    # Cool reflected light on overhangs. Keep the lower stair run connected.
    for surf,p,axis,w,power in [
            (8756,[1260,-1690,-1010],[-.4,-.15,-1],120,10),
            (8719,[812,-2180,-1100],[0,.45,-1],340,32),
            (8732,[546,-2140,-1390],[0,.3,-1],216,19),
            (8923,[200,-2050,-1540],[0,.3,-1],175,26),
            (8923,[-48,-1968,-1820],[0,.25,-1],160,34),
            (8923,[-320,-1960,-2080],[0,.35,-1],160,18),
            (3285,[948,-1888,-2260],[0,0,-1],180,38),
            (2118,[663,1252,832],[-.4,0,-1],180,21),
            (848,[160,6752,2304],[0,0,-1],96,9),
            (2217,[2080,2624,1480],[0,0,-1],240,47)]:
        g = dict(type="rect",center=p,direction=unit(axis),
                 right=unit([1,0,axis[0]]),size=[w,68])
        yield lamp("ledge-"+str(p[0]),"manual",g,[.38,.56,1],power,
                   dict(surface=surf,range=760),"fill")


def draft(b,label="route"):
    data = load(F/"inventory.json")
    assert data["meta"]["map"]=="t3_rift"
    raw = read_member(b._files,"maps/t3_rift.bsp")
    assert digest(raw)==data["meta"]["bspHash"]
    edits = [crystal(e["light"]) for e in data["entries"].values() if e["light"]["mode"]=="static"]
    extra = list(strips(load(F/"ltc.json")["lights"]))+list(additions(b))+list(entrance())+list(cavern())
    extra.extend(ledges())
    blocked = in_opaque_brush(raw,b.shader_cflags,np.array([center(l["geometry"]) for l in extra]))
    reasons = {"rift":"Blue chasm fill.", "shaft":"Cool skylight carried around the entry bend.",
               "ledge":"Reflected light along the route under an overhang."}
    for l,bad in zip(extra,blocked):
        if not bad:
            edits.append(dict(id=l["id"],add=l,reason=reasons.get(l["id"].split("-")[0],
                              "Static glow material. One source per patch.")))
    doc = compose(data,edits)
    out = F/label
    save(out/"edits.json",edits)
    save(out/"t3_rift.lighting.json",doc)
    save(out/"t3_rift.arealights.json",dict(lights=[to_ltc(l) for l in doc["lights"]]))
    print("accepted",len(doc["lights"]),"blocked",sum(blocked),flush=True)
    return doc


def floor_check(b,labels=("before","route"),root=F,sky_samples=10,scene=None):
    """A waypoint is only a proxy for the player. Exclude ledges over empty space."""
    from .camera_gi import Materials, paths
    if scene is None:
        scene = Scene(b,Materials())
    ids = [i for zone in load(root/"coverage.json").values() for i in zone["waypoints"]]
    pos = np.array([b.entities[i]["keys"]["origin"].split() for i in ids],float)
    eye = pos+[0,0,32]
    raw = read_member(b._files,f"maps/{b.name}.bsp")
    blocked = in_opaque_brush(raw,b.shader_cflags,eye)
    eye[blocked] = pos[blocked]+[0,0,12]
    pts,n,valid,_,dist = scene.surface(eye,np.broadcast_to([0.,0.,-1.],eye.shape))
    valid &= (dist<128)&(n[:,2]>.65)&~in_opaque_brush(raw,b.shader_cflags,eye)
    p,n = pts[valid],n[valid]
    for label in labels:
        doc = load(root/label/(b.name+".lighting.json"))
        groups = scene.lighting(doc,p,n,limit=sky_samples)
        light = sum(groups.values())
        indirect = np.zeros((2,len(p),3))
        paths(scene,doc,p,n,64,2,17,indirect)
        weights = [.2126,.7152,.0722]
        values = (light+indirect.sum(0))@weights
        rows = [dict(entity=int(i),point=q,direct=d,total=y,
                     sources={k:float(v[j]@weights) for k,v in groups.items()})
                for j,(i,q,d,y) in enumerate(zip(np.array(ids)[valid],p,light@weights,values))]
        save(root/label/"floor.json",dict(tested=rows,excluded=np.array(ids)[~valid]))
        print(label,len(rows),sum(light@weights<.002),sum(values<.002),np.median(values))


DETAILS = [26,59,69,73,93,98,119,133,149,165,169,156]


def shader_layer(b):
    """Linear transport attributable to shader lamps at the exact detail sample paths."""
    from .camera_gi import Materials, trace
    from .appearance import Appearance
    path = F/"route/t3_rift.lighting.json"
    doc = load(path)
    doc["lights"] = [l for l in doc["lights"] if l["source"]=="shader"]
    doc["sky"] = dict(dome=[0,0,0],sun=None)
    scene = Scene(b,Materials())
    fx = Appearance(b,scene,doc)
    out = F/"details"
    out.mkdir(exist_ok=True)
    views = load(F/"survey/index.json")["views"]
    for index in DETAILS:
        v = views[index-1]
        _,_,extra = trace(scene,doc,v["pose"],160,5,2,17)
        diffuse = extra["transport"].sum(0)*extra["reflectance"]
        effects = fx.render(v["pose"],160,2,5,extra["reflectance"])
        # Exclude visible glow and its mirror image. Both are properties of the material.
        np.savez_compressed(out/(v["id"]+"-shader.npz"),base=diffuse,
                            gloss=effects["gloss"],scatter=effects["scatter"])
    save(out/"shader.json",dict(lightingHash=digest(path.read_bytes()),width=160,spp=5,bounces=2))


def quick(b,doc,label):
    from PIL import Image,ImageDraw
    scene = Scene(b)
    lights = pack_lights(doc,"direct")
    views = load(F/"survey/index.json")["views"]
    result = []
    for i,v in enumerate(views):
        if i%48==0:
            sheet = Image.new("RGB",(6*130,8*89),"#101820")
        o,d,_ = camera(v["pose"],64,36)
        p,n,ok,_,_ = scene.surface(o,d)
        rgb = np.zeros_like(n)
        rgb[ok] = shade(scene.lib,lights,scene.ids,p[ok],n[ok],1).sum(1)
        y = rgb[ok]@[.2126,.7152,.0722]
        dark = float((y<.002).mean())
        result.append(dict(id=v["id"],dark=dark,median=float(np.median(y))))
        x,r=i%6*130,i%48//6*89
        ImageDraw.Draw(sheet).text((x,r),f"{i+1:03}  {dark:.0%}")
        im = (255*(rgb*4/(1+rgb*4))**(1/2.2)).reshape(36,64,3)
        sheet.paste(Image.fromarray(im.astype("uint8")).resize((128,72)),(x,r+16))
        if i%48==47 or i==len(views)-1:
            sheet.save(F/label/f"quick-{i//48}.png")
    save(F/label/"quick.json",result)
    print("dark", [r["id"] for r in result if r["dark"]>.9])


def review_route():
    from .art_review import scan
    from .appearance_viewer import build
    orig = F/"before/t3_rift.lighting.json"
    if not orig.is_file():
        save(orig,compose(load(F/"inventory.json"),[]))
    if digest(orig.read_bytes())!=PRIOR:
        raise ValueError("Wrong baseline for t3_rift")
    route = F/"route/t3_rift.lighting.json"
    scan("t3_rift",80,3,2,label="reference",source=orig)
    scan("t3_rift",80,3,2,label="route",source=route)
    build(F/"route")
    scan("t3_rift",160,5,2,label="details",source=route,views=DETAILS)
    shader_layer(Bsp("t3_rift"))
    build(F/"details")


if __name__=="__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--review",action="store_true")
    args = parser.parse_args()
    b = Bsp("t3_rift")
    doc = draft(b)
    if not args.review:
        quick(b,doc,"route")
    floor_check(b,["route"])
    if args.review:
        review_route()
