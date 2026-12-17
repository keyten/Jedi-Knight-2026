"""Map-wide diagnostic views from stock waypoints. No edits to lights or review flags."""
import argparse
from collections import Counter
import numpy as np
from PIL import Image, ImageDraw
from tools.rend2.relight_probe.bspdata import Bsp, in_opaque_brush, read_member
from .pipeline import WORK, PILOT, load, save, validate, digest, center
from .review import Scene, camera

W,H = 160,90
ANGLES = [(yaw, pitch) for yaw in range(0,360,45) for pitch in (-12,12)]


def candidates(scene, origins):
    rays = np.stack([camera([0,0,0,*a],16,9)[1] for a in ANGLES])
    for start in range(0,len(origins),16):
        pts = origins[start:start+16]
        shape = (len(pts),len(ANGLES),144,3)
        hits,t = scene.cast(np.broadcast_to(pts[:,None,None,:],shape).reshape(-1,3),
                            np.broadcast_to(rays,shape).reshape(-1,3))
        ids = np.where((hits>=0)&~scene.sky[hits],scene.ids[hits],-1).reshape(shape[:-1])
        for i,depth in enumerate(t.reshape(shape[:-1])):
            for j,d in enumerate(depth):
                mask = ids[i,j]!=-1
                visible = set(ids[i,j,mask].tolist())
                score = (mask.mean()+np.minimum(d[mask],500).sum()/72000+
                         min(len(visible),50)/50-3*(d<52).mean())
                yield start+i,j,score,visible


def choose(options,used):
    selected = []
    for _ in range(2):
        def merit(o):
            pose,score,seen,_ = o
            bonus = min(1,len(seen-used)/22)
            for prev,*_ in selected:
                if np.linalg.norm(np.subtract(prev[:3],pose[:3]))<128 and abs((prev[3]-pose[3]+180)%360-180)<75:
                    return -100
            return score+bonus
        if options:
            best = max(options,key=merit)
            if merit(best)>-5:
                selected.append(best)
                used.update(best[2])
    return selected


def plan(b,raw,scene,zones):
    points = [(key,i,[*map(float,b.entities[i]["keys"]["origin"].split())])
              for key,z in zones.items() for i in z["waypoints"]]
    pos = np.array([p for _,_,p in points])
    origins = pos+[0,0,32]
    bad = in_opaque_brush(raw,b.shader_cflags,origins)
    origins[bad] = pos[bad]+[0,0,12]
    bad = in_opaque_brush(raw,b.shader_cflags,origins)
    opts = {key:[] for key in zones}
    all_seen = set()
    for k,j,score,seen in candidates(scene,origins):
        if bad[k] or not seen:
            continue
        key,entity,_ = points[k]
        opts[key].append(([*origins[k].tolist(),*ANGLES[j]],score,seen,entity))
        all_seen.update(seen)
    chosen,used,missing = [],set(),[]
    for key in zones:
        selected = choose(opts[key],used)
        if not selected:
            missing.append(key)
        for pose,_,_,entity in selected:
            chosen.append(dict(zone=key,pose=pose,waypoint=entity))
    return dict(waypoints=len(points),blocked=int(sum(bad)),cells=len(zones),missing=missing,
                sampledSurfaces=len(all_seen),selectedSurfaces=len(used),views=chosen)


def material(b,i):
    if i<=-2:
        return b.entities[-i-2]["keys"].get("model","?")
    return b.shader_names[b.surfs[i]["shader"]] if i>=0 else ""


def render(b,scene,doc,view,active,deferred):
    org,rays,_ = camera(view["pose"],W,H)
    xyz,n,valid,ids,depth = scene.surface(org,rays)
    ids[~valid] = -1
    rgb = np.zeros_like(n)
    rgb[valid] = sum(scene.lighting(doc,xyz[valid],n[valid]).values())
    y = rgb[valid] @ [.2126,.7152,.0722]
    values,idx,counts = np.unique(ids,return_inverse=True,return_counts=True)
    names = [material(b,i) for i in values]
    palette = []
    materials = Counter()
    for i,name,num in zip(values,names,counts):
        if i==-1:
            palette.append([30,46,63])
            continue
        materials[name] += int(num)
        si = b.surfs[i]["shader"] if i>=0 else None
        if name in active:
            color = [99,255,197]
        elif name in deferred or (si is not None and (b.shader_glow(si) or b.shader_surfacelight(si))):
            color = [255,175,65]
        elif i<0:
            color = [120,170,242]
        else:
            color = [158,170,184]
        palette.append(color)
    geo = np.array(palette)[idx.reshape(-1)].astype(float)
    light = (.55+.26*(n@[.32,.48,.81])+.19*abs((rays*n).sum(1)))
    geo[valid] *= (light/(1+depth/3400))[valid,None]
    z = depth.reshape(H,W)
    edge = np.zeros_like(z,bool)
    for axis in (0,1):
        edge |= np.abs(np.diff(z,axis=axis,prepend=np.take(z,[0],axis=axis)))>.1*z+3
    geo[edge.ravel()] *= .45
    lit = 255*(8*rgb/(1+8*rgb))**(1/2.2)
    def tile(a):
        return Image.fromarray(a.reshape(H,W,3).clip(0,255).astype('uint8'))
    view.update(dark=round(float((y<.002).mean()),4) if len(y) else None,
                near=round(float((depth<52).mean()),4),valid=round(float(valid.mean()),4),
                materials=[s for s,_ in materials.most_common(5)],
                emitters=sorted(set(materials)&(active|deferred)))
    return tile(geo),tile(lit),set(values.tolist())-{-1}


def run(name):
    folder = WORK/name
    path = folder/f"{name}.lighting.json"
    doc = load(path)
    validate(doc)
    b = Bsp(name)
    raw = read_member(b._files,f"maps/{name}.bsp")
    if digest(raw)!=doc["bspHash"]:
        raise ValueError("Wrong BSP")
    scene = Scene(b)
    result = plan(b,raw,scene,load(folder/"coverage.json"))
    print(name,{k:v for k,v in result.items() if k!="views"},len(result["views"]),flush=True)
    output = folder/"survey"
    output.mkdir(exist_ok=True)
    inv = load(folder/"inventory.json")
    def label(l):
        return l["owner"].get("shader") or l["owner"].get("model","")
    active = {label(l) for l in doc["lights"]}-{""}
    deferred = (set(inv["deferred"])|{label(x["light"]) for x in inv["entries"].values()})-{""}
    seen = set()
    for i,view in enumerate(result["views"]):
        if i%24==0:
            page = Image.new("RGB",(3*(2*W+8),8*(H+22)),"#101821")
            draw = ImageDraw.Draw(page)
        geo,lit,surfaces = render(b,scene,doc,view,active,deferred)
        seen.update(surfaces)
        x,y = i%3*(2*W+8),i%24//3*(H+22)
        view["id"] = f"{i+1:03}"
        draw.text((x+2,y+2),f'{i+1:03}   {view["zone"]}    dark {100*(view["dark"] or 0):.0f}%',fill="#bbdce8")
        page.paste(geo,(x,y+18))
        page.paste(lit,(x+W,y+18))
        if i%24==23 or i==len(result["views"])-1:
            page.save(output/f"{i//24+1:02}.png")
            print(name,i+1,flush=True)
    result.update(map=name,lightingHash=digest(path.read_bytes()),bspHash=doc["bspHash"],
                  visibleSurfaces=len(seen),width=W,height=H)
    save(output/"index.json",result)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("maps",nargs="+",choices=PILOT)
    for name in parser.parse_args().maps:
        run(name)
