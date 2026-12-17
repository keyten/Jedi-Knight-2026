"""Map-independent static luminaire proposals. No changes to active exports."""
import argparse
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from tools.rend2.relight_probe.bspdata import in_opaque_brush
from .pipeline import (WORK, Bsp, center, compose, digest, lamp, load, read_member,
                       save, to_ltc, unit)

RULES = Path(__file__).with_name("panel_rules.json")


def inside(tris, point, tol=.01):
    """Barycentric support on actual triangles, including boundaries."""
    a,b,c = tris.transpose(1,0,2)
    x,y,z = b-a,c-a,point-a
    def dot(u,v):
        return (u*v).sum(1)
    xx,xy,yy = dot(x,x),dot(x,y),dot(y,y)
    den = xx*yy-xy*xy
    u = dot(z,x)*yy-dot(z,y)*xy
    v = dot(z,y)*xx-dot(z,x)*xy
    return np.any((den>1e-7)&(u>=-tol*den)&(v>=-tol*den)&(u+v<=(1+tol)*den))


def frame(tris,normal):
    """Minimum enclosing rectangle in the actual plane, including tilted fixtures."""
    pts = tris.reshape(-1,3)
    n = unit(normal)
    if np.ptp(pts@n)>.5:
        return None
    edges = (tris-np.roll(tris,1,axis=1)).reshape(-1,3)
    best = None
    for r in edges:
        r = r-(n@r)*n
        if np.linalg.norm(r)<1e-5:
            continue
        r = unit(r)
        axes = np.stack([r,np.cross(n,r)])
        xy = pts@axes.T
        size = np.ptp(xy,axis=0)
        area = size.prod()
        if best is None or area<best[0]-1e-5:
            p = (xy.min(0)+xy.max(0))*.5@axes+n*(pts@n).mean()
            j = int(size[1]>size[0])
            best = area,p,axes[j],np.roll(size,-j)
    if best is None or min(best[3])<1:
        return None
    return best[1:]


def segments(p,r,size,rule):
    count = int(np.ceil(size[0]/rule["segment"])) if "segment" in rule else 1
    span = size[0]/count
    for j in range(count):
        q = p+(j-(count-1)*.5)*span*r
        yield q,np.minimum([span,size[1]],rule.get("maxSize",[span,size[1]]))


def header_fit(tris,n):
    """Find a short, supported horizontal strip on an arched door frame."""
    up = np.array([0.,0.,1.])
    right = unit(np.cross(n,up))
    up = np.cross(right,n)
    pts = tris.reshape(-1,3)
    x,y = pts@right,pts@up
    mid = right*(x.min()+x.max())*.5+n*(pts[0]@n)
    for width in (64,48,32,16):
        for z in np.linspace(y.max()-4,y.mean(),18):
            p = mid+z*up
            if all(inside(tris,p+right*t+up*h) for t in np.linspace(-width/2,width/2,9) for h in (-3,0,3)):
                return p,right,np.array([width,6])
    return None


def panel_power(rule,wh):
    """Scale a segmented fixture by its actual footprint before clearance correction."""
    power = rule.get("smallFlux",rule["flux"]) if max(wh)<12 else rule["flux"]
    if "areaRef" in rule:
        power *= float(np.clip(np.prod(wh)/rule["areaRef"],.12,1.8))
    return power


def height_power(flux,height,limits):
    ref,low,high = limits
    return float(np.clip(flux*(height/ref)**2,low,high))


def adjust_heights(b,accepted,rules):
    selected = [l for l in accepted if "height" in rules[l["owner"]["shader"]]
                and l["geometry"]["direction"][2]<-.6]
    if not selected:
        return
    from .review import Scene
    scene = Scene(b)
    p = np.array([center(l["geometry"]) for l in selected])
    hit,t = scene.cast(p,np.array([0.,0.,-1.]))
    for l,i,d in zip(selected,hit,t):
        if i<0 or scene.sky[i] or d>1024:
            continue
        owner = l["owner"]
        owner["clearance"] = round(float(d),2)
        l["flux"] = height_power(l["flux"],float(d),rules[owner["shader"]]["height"])
        owner["range"] = max(owner["range"],round(1.9*float(d)))


def chip_groups(chips,tris,n):
    """Bound cluster diameter and width so a chain cannot join separate strips."""
    groups = []
    for chip in sorted(chips,key=lambda c:(-c["litArea"],c["center"])):
        p = np.asarray(chip["center"])
        for points,items in groups:
            offsets = np.asarray(points)-p
            distances = np.linalg.norm(offsets,axis=1)
            if distances.max()>96 or distances.min()>58:
                continue
            axis = offsets[distances.argmax()]
            if np.linalg.norm(axis)>1 and np.ptp(offsets@unit(np.cross(n,axis)))>14:
                continue
            if not all(inside(tris,p+t*offsets[distances.argmin()]) for t in (.25,.5,.75)):
                continue
            points.append(p)
            items.append(chip)
            break
        else:
            groups.append(([p],[chip]))
    for points,items in groups:
        area = sum(c["litArea"] for c in items)
        if len(items)==1:
            r = np.asarray(items[0]["right"])
        else:
            r = np.linalg.svd(np.asarray(points)-np.mean(points,axis=0),full_matrices=False)[2][0]
        r = unit(r-(r@n)*n)
        u = np.cross(n,r)
        axes = np.stack([r,u])
        xy = np.asarray(points)@axes.T
        half = np.array([abs(axes@c["right"])*c["halfWidth"]+abs(axes@c["up"])*c["halfHeight"]
                         for c in items])
        lo,hi = (xy-half).min(0),(xy+half).max(0)
        p = ((lo+hi)*.5)@axes+n*(tris[0,0]@n)
        yield p,r,np.maximum(hi-lo,6),area,items


def steady_wave(text):
    """Only a very small modulation of an always-on material may be averaged."""
    text = re.sub(r"//[^\n]*|/\*.*?\*/","",text.lower(),flags=re.S)
    if re.search(r"animmap|tcmod|deformvertexes|alphagen",text):
        return False
    waves = re.findall(r"rgbgen\s+wave\s+\w+\s+([\d.]+)\s+([-\d.]+)",text)
    return len(waves)==1 and float(waves[0][0])>0 and abs(float(waves[0][1]))<=.03*float(waves[0][0])


def cylinder(controls,waypoints):
    """Tangent patch on the accessible side of a closed vertical column."""
    if controls.shape!=(3,9,3) or not len(waypoints):
        return None
    if not np.allclose(controls[:,0],controls[:,-1]) or not np.allclose(controls[:,:,:2],controls[0,:,:2]):
        return None
    xyz = controls.reshape(-1,3)
    p = (xyz.min(0)+xyz.max(0))*.5
    w,d,h = np.ptp(xyz,axis=0)
    if min(w,d,h)<64 or abs(w-d)>2:
        return None
    offsets = waypoints-p
    target = offsets[np.argmin(np.linalg.norm(offsets,axis=1))]
    j = np.argmax(abs(target[:2]))
    if np.linalg.norm(target)>480 or abs(target[j])<w/2:
        return None
    sign = np.sign(target[j])
    p[j] += sign*w/2
    n = np.array([0.,0.,-.25])
    n[j] = sign
    return unit(n),(p,np.eye(3)[1-j],np.array([w*.55,h*.5]))


def find_faces(b,rules,review):
    faces = defaultdict(list)
    waypoints = np.array([k["origin"].split() for e in b.entities for k in [e["keys"]]
                          if "origin" in k and k.get("classname","").startswith("waypoint")],float)
    for i in range(b.world_first,b.world_first+b.world_surface_count):
        s = b.surfs[i]
        key = b.shader_names[s["shader"]]
        if key not in rules:
            continue
        if rules[key].get("defer"):
            review["decorative"].append(i)
            continue
        if b.shader_sflags[s["shader"]]&0x02000000 or b.shader_nodraw(s["shader"]):
            review["hidden"].append(i)
            continue
        if rules[key].get("cylinder"):
            if s["type"]==2:
                controls = b.verts["xyz"][s["fv"]:s["fv"]+s["nv"]].astype(float)
                fit = cylinder(controls.reshape(s["ph"],s["pw"],3),waypoints)
                if fit:
                    faces[key].append((i,fit[0],None,fit[1]))
                    continue
            review["curved"].append(i)
            continue
        ix = b.surface_triangles(i)
        if ix is None or not len(ix):
            review["nonplanar"].append(i)
            continue
        tris = b.verts["xyz"][ix].astype(float)
        n = b.verts["n"][s["fv"]].astype(float)
        if np.linalg.norm(n)<.5:
            review["normal"].append(i)
            continue
        n = unit(n)
        plane = frame(tris,n)
        if plane is None:
            review["nonplanar"].append(i)
            continue
        rule = rules[key]
        if rule.get("slopedStrip"):
            length,width = plane[2]
            strip = -.995<n[2]<-.5 and 96<=length<=400 and 6<=width<=22
            # A broad upright header over a door can use the same trim as its narrow jambs.
            header = abs(n[2])<.05 and 64<=width<=128 and 1.5<=length/width<=3
            if not (strip or header):
                review["trim"].append(i)
                continue
        if ((rule.get("ceiling") and n[2]>-.8) or (rule.get("wall") and abs(n[2])>.65)):
            review["orientation"].append(i)
            continue
        faces[key].append((i,n,tris,plane))
    return faces


def assign(faces,chips,counts):
    by_face = defaultdict(list)
    for c in chips:
        if c.get("animated") or c.get("review") or min(c["halfWidth"],c["halfHeight"],c["litArea"])<=0:
            counts["uncertain"]+=1
            continue
        p = np.asarray(c["center"])
        direction = unit(np.cross(c["right"],c["up"]))
        candidates = []
        for i,n,tris,(q,r,size) in faces:
            distance = abs((p-q)@n)
            if distance<=1 and n@direction>.98 and inside(tris,p):
                candidates.append((distance,i))
        if candidates:
            by_face[min(candidates)[1]].append(c)
        else:
            counts["unmatched"]+=1
    return by_face


def propose(b,raw,extracted,models,rules):
    review = defaultdict(list)
    candidates = []
    stats = Counter()
    raw_groups = defaultdict(list)
    for c in extracted:
        raw_groups[c["name"]].append(c)
    for key,faces in find_faces(b,rules,review).items():
        rule = rules[key]
        chips = rule.get("chips",False)
        rows = raw_groups[key]
        if any(c.get("animated") for c in rows) and not (
                rule.get("steadyWave") and steady_wave(b._defs.get(key,[{}])[0].get("text",""))):
            review["animated"].extend(i for i,*_ in faces)
            continue
        assigned = assign(faces,rows,stats) if chips else {}
        for i,n,tris,(p,r,size) in faces:
            if chips:
                if not assigned[i]:
                    review["noFits"].append(i)
                    continue
                groups = chip_groups(assigned[i],tris,n)
            elif tris is None:
                groups = [(p,r,size,0,[])]
            else:
                a,b1,c = tris.transpose(1,0,2)
                coverage = np.linalg.norm(np.cross(b1-a,c-a),axis=1).sum()*.5/size.prod()
                if coverage<.53:
                    fit = header_fit(tris,n) if rule.get("slopedStrip") and abs(n[2])<.05 else None
                    if fit is None:
                        review["irregular"].append(i)
                        continue
                    p,r,size = fit
                groups = ((q,r,s,0,[]) for q,s in segments(p,r,size,rule))
            for j,(q,right,wh,area,items) in enumerate(groups):
                if area<rule.get("minArea",0):
                    stats["tiny"]+=len(items)
                    continue
                if tris is not None and not inside(tris,q):
                    review["unsupported"].append(i)
                    continue
                color = rule["color"]
                power = panel_power(rule,wh)
                if chips:
                    power = min(power,6+rule["scale"]*area)
                    tint = np.average([x["color"] for x in items],axis=0,weights=[x["litArea"] for x in items])
                    color = .52*np.asarray(color)+.48*tint/max(1e-6,max(tint))
                geom = dict(type="rect",center=q+n*2,direction=n,right=right,size=wh)
                owner = dict(surface=i,shader=key,range=max(550,float(max(wh)+20)),
                             fragments=len(items),litArea=area)
                candidates.append(lamp(f"panel-{i}-{j}","shader",geom,color,power,owner,
                                       "fill" if chips else "key"))
    accepted = []
    if candidates:
        points = np.array([center(l["geometry"]) for l in candidates])
        blocked = in_opaque_brush(raw,b.shader_cflags,points)
        model_points = np.array([center(l["geometry"]) for l in models]).reshape(-1,3)
        for l,p,bad in zip(candidates,points,blocked):
            if bad or np.any(np.linalg.norm(model_points-p,axis=1)<12):
                review["blocked" if bad else "nearModel"].append(l["owner"]["surface"])
            else:
                accepted.append(l)
    adjust_heights(b,accepted,rules)
    return accepted,dict(review=review,fragments=dict(stats),
                         extracted={k:len(v) for k,v in raw_groups.items()},
                         accepted=dict(Counter(l["owner"]["shader"] for l in accepted)))


def build(name):
    root = WORK/name
    b = Bsp(name)
    raw = read_member(b._files,f"maps/{name}.bsp")
    inv = load(root/"inventory.json")
    if inv and inv["meta"]["bspHash"]!=digest(raw):
        raise ValueError("Inventory belongs to a different BSP")
    base = compose(inv,[]) if inv else None
    models = [l for l in base["lights"] if l["source"]=="model"] if base else []
    rules = load(RULES)
    extracted = load(root/"ltc.json",{"lights":[]})["lights"]
    lamps,report = propose(b,raw,extracted,models,rules)
    out = root/"panels"
    save(out/"candidates.json",lamps)
    report.update(map=name,bspHash=digest(raw),inventory=bool(inv),rulesHash=digest(RULES.read_bytes()))
    save(out/"report.json",report)
    if inv:
        edits = [dict(id=l["id"],active=False,reason="Replaced by grouped world fixtures.")
                 for l in base["lights"] if l["source"]=="shader" and l["owner"]["shader"] in rules]
        edits.extend(dict(id=l["id"],add=l,reason="Static fixture from BSP material profile.") for l in lamps)
        doc = compose(inv,edits)
        save(out/"edits.json",edits)
        save(out/(name+".lighting.json"),doc)
        save(out/(name+".arealights.json"),dict(lights=[x for l in doc["lights"] if (x:=to_ltc(l))]))
    print(name,len(lamps),report["accepted"],{k:len(v) for k,v in report["review"].items()},report["fragments"],flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("maps",nargs="+")
    for name in parser.parse_args().maps:
        build(name)
