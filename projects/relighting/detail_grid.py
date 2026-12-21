"""Subdivide high-contrast regions of a verified physical SH1, without probe fitting."""
import argparse
from itertools import product
import json
from pathlib import Path
import shutil
import time

import numpy as np

from . import campaign_points as cp, full_grid
from .campaign_points import ag, bg, cpu, digest, write
from .motion_repair import bake_vertices

OFFSETS = tuple(product((0,1),repeat=3))


def children(cells, h, lookup, budget, threshold):
    # Shared cells and their guard stencils must fit together. Never admit a
    # partial octet. Compare non-solar DC because the parent resolves the disk.
    scores = []
    for x,y,z in cells:
        values = [lookup[k] for i,j,l in OFFSETS if (k:=(x+i*h,y+j*h,z+l*h)) in lookup]
        if not values and threshold >= 0:
            continue
        span = max(values)-min(values) if values else 0.
        if values and len(values)<8:
            span = max(span, max(values)*.25)
        if span > threshold:
            scores.append((-span,(x,y,z)))
    result = []
    for _,(x,y,z) in sorted(scores)[:budget//8]:
        result.extend((x+i*(h//2),y+j*(h//2),z+k*(h//2)) for i,j,k in OFFSETS)
    return sorted(result)


def energy(rows, solar):
    v = np.asarray(rows).reshape(-1,37)
    result = (v[:,6:9]@ag.Y)*(.2820947918e-4)
    if solar is not None:
        result -= v[:,33:]@solar
    return result


def subdivide(scene, data, max_nodes):
    cfg = data["settings"]
    cfg.update(detail=1,depth=7,nodes=max_nodes,detailThreshold=.025,
               detailCells=[2400,4000,5600])
    solar = ag.metrics(np.asarray(data["edge"]["rays"])[:,3:])[:,0] if "edge" in data else None
    # Only base nodes within a fine stencil can contribute. Do not duplicate
    # the full BSP grid in memory.
    lookup = {}
    parents = data["levels"][3][1]
    for c in parents:
        for k in map(tuple, c+8*cpu.CORNERS):
            if k in scene.coarse and k not in lookup:
                v = scene.coarse[k][1]
                lookup[k] = ag.metrics(v)[0]-(v[27:]@solar if solar is not None else 0.)
    for h,limit in zip((4,2,1),cfg["detailCells"]):
        nodes = data["nodes"]
        lookup.update((tuple(row[:3]),v) for row,v in zip(nodes,energy(nodes,solar)))
        remaining = cfg["memory"]-sum(len(c)*2048 for _,c in data["levels"])
        available = (remaining-max_nodes*160)//2048
        # Equal endpoints can hide a narrow occluder. Complete the last
        # subdivision when a whole level fits, including quiet siblings.
        complete = h == 1 and 8*len(parents) <= available
        limit = 8*len(parents) if complete else max(0,min(limit,available))
        if complete:
            cfg["detailCells"][-1] = limit
        cells = children(parents,h*2,lookup,limit,-1 if complete else cfg["detailThreshold"])
        start = len(nodes)
        while cells:
            bake_vertices(scene,data,cells,h)
            if len(nodes)<=max_nodes:
                break
            del nodes[start:]
            limit = len(cells)//2
            cells = children(parents,h*2,lookup,limit,cfg["detailThreshold"])
        data["levels"].append([h,cells])
        parents = cells


def extend(scene, data, cap):
    # Second budget tier. Preserve existing cores, including occupied rings.
    # Prioritise the middle step to prevent isolated h=1 islands.
    cfg = data["settings"]
    cfg["detailCells"][1:] = [10000,10000]
    solar = ag.metrics(np.asarray(data["edge"]["rays"])[:,3:])[:,0] if "edge" in data else None
    for i in (5,6):
        nodes = data["nodes"]
        lookup = {tuple(row[:3]):v for row,v in zip(nodes,energy(nodes,solar))}
        h,prev = data["levels"][i]
        existing = set(map(tuple,prev))
        available = (cfg["memory"]-cap*160)//2048-sum(len(c) for _,c in data["levels"])
        limit = min(available,cfg["detailCells"][i-4]-len(prev))
        # The low corner identifies an already admitted octet.
        parents = [q for q in data["levels"][i-1][1] if tuple(q) not in existing]
        while limit>=8:
            more = children(parents,2*h,lookup,limit,cfg["detailThreshold"])
            if not more:
                break
            start = len(nodes)
            bake_vertices(scene,data,more,h)
            if len(nodes)<=cap:
                data["levels"][i][1] = sorted(existing.union(more))
                break
            del nodes[start:]
            limit //= 2


def half_level(scene, data, cap):
    """Test every current leaf core at its centre, independent of validation routes."""
    cfg = data["settings"]
    h,parents = data["levels"][-1]
    cpu.require(h in (1,.5))
    cfg.update(half=1, depth=len(data["levels"])+1, halfThreshold=.025)
    solar = ag.metrics(np.asarray(data["edge"]["rays"])[:,3:])[:,0] if "edge" in data else None
    cores = np.asarray(parents,float).reshape(-1,3)
    nodes = data["nodes"]
    values = {tuple(r[:3]):(np.add(r[:3],r[3:6]),v)
              for r,v in zip(nodes,energy(nodes,solar))}
    for q,(p,a) in scene.coarse.items():
        values[q] = p,ag.metrics(a)[0]-(a[27:]@solar if solar is not None else 0.)
    centres = cores+.5*h
    valid = [i for i,p in enumerate(centres) if scene.valid(p)]
    scores = []
    if valid:
        truth = scene.trace(centres[valid])
        dc = ag.metrics(truth)[:,0]
        if solar is not None:
            dc -= truth[:,27:]@solar
        for i,v in zip(valid,dc):
            corners = [values[tuple(q)] for q in cores[i]+h*cpu.CORNERS if tuple(q) in values]
            visible = [x for p,x in corners if scene.visible(centres[i],p)]
            if len(visible)<2:
                continue
            error = abs(v-np.mean(visible))
            if error > cfg["halfThreshold"]:
                scores.append((-error,tuple(cores[i])))
    remaining = cfg["memory"]-cap*160-sum(len(c)*2048 for _,c in data["levels"])
    limit = min(len(scores),max(0,remaining//(8*2048)))
    start = len(nodes)
    while limit:
        cells = sorted(tuple(np.add(q,offset*(h*.5))) for _,q in sorted(scores)[:limit]
                       for offset in cpu.CORNERS)
        bake_vertices(scene,data,cells,h*.5)
        if len(nodes)<=cap:
            data["levels"].append([h*.5,cells])
            print("midpoints",len(cores),len(valid),len(scores),limit,flush=True)
            return
        del nodes[start:]
        limit //= 2
    raise ValueError("no qualifying half cells within the layer budget")


def coverage(scene, data, cap, layer):
    """Subdivide unsupported interiors without importing any evaluation routes."""
    reader = scene.reader(layer)
    h,cells = data["levels"][-1]
    cpu.require(h==8 and len(cells)>0)
    cells = np.asarray(cells,int)
    offsets = np.array(list(product((.375,.625),repeat=3)))
    weights = np.prod(np.where(cpu.CORNERS,offsets[:,None,:],1-offsets[:,None,:]),axis=2)
    # First test visibility against static triangles in batches. Brush,
    # style and parent support are checked by the original reader below.
    p = cells[:,None,:]+h*offsets
    support = np.zeros(p.shape[:2])
    for k,corner in enumerate(cpu.CORNERS):
        nodes = [reader.nodes.get(tuple(q)) for q in cells+h*corner]
        ids = [i for i,v in enumerate(nodes) if v is not None]
        if not ids:
            continue
        end = np.array([nodes[i][0] for i in ids])
        delta = end[:,None,:]-p[ids]
        length = np.linalg.norm(delta,axis=2)
        far = length>=1e-7
        clear = ~far
        if far.any():
            _,hit = scene.g.trace(p[ids][far],delta[far]/length[far,None])
            clear[far] = hit>=length[far]
        support[ids] += clear*weights[:,k]
    holes = []
    for i in np.flatnonzero(np.any(support<.25,axis=1)):
        missed = 0
        for j in np.flatnonzero(support[i]<.25):
            q = p[i,j]
            if scene.valid(q):
                log = []
                if reader.sample(q,log=log) is None and log and log[-1][0]==4:
                    missed += 1
        if missed:
            holes.append((-missed,tuple(cells[i].tolist())))
    print("unsupported",len(holes),-sum(rank for rank,_ in holes),flush=True)
    cfg = data["settings"]
    cfg.update(detail=1,depth=7,nodes=cap,coverage=1)
    budget = (cfg["memory"]-cap*160)//2048-sum(len(c) for _,c in data["levels"])
    # Reserve complete octets at all three levels, including guard nodes.
    steps = (4,2,1)
    octets = sum((h//step)**3 for step in steps)
    stencil = sum((h//step+3)**3 for step in steps)
    count = min(budget//octets,(cap-len(data["nodes"]))//stencil)
    cpu.require(count>0 and holes)
    parents = [key for _,key in sorted(holes)[:count]]
    for step in steps:
        parents = sorted((x+i*step,y+j*step,z+k*step)
                         for x,y,z in parents for i,j,k in OFFSETS)
        bake_vertices(scene,data,parents,step)
        data["levels"].append([step,parents])
    cpu.require(len(data["nodes"])<=cap)


def weak_children(scene, data, cap, layer):
    """Extend weak 4-unit cores, including those of a reserve-only layer."""
    cfg = data["settings"]
    cpu.require(cfg.get("interiors")==2 and len(data["levels"]) >= 5)
    reader = scene.reader(layer)
    h,cells = data["levels"][4]
    cpu.require(h==4)
    if len(data["levels"])==5:
        data["levels"].append([2,[]])
        cfg.update(depth=6, reserveParent=1)
    selected = set(map(tuple,data["levels"][5][1]))
    holes = []
    for cell in cells:
        if all(tuple(cell+2*d) in selected for d in cpu.CORNERS):
            continue
        p = np.asarray(cell)+2
        if not scene.valid(p):
            continue
        # Each visible corner carries 1/8 at the centre. Require a
        # majority, since one entire face can be visible from just one side.
        count = 0
        for q in cell+4*cpu.CORNERS:
            node = reader.nodes.get(tuple(q))
            if node is not None and scene.visible(p,node[0]):
                count += 1
                if count >= 5:
                    break
        if count < 5:
            holes.append((count,tuple(cell)))
    # Reclaim unused guard reservations after each batch. Shared and
    # rejected nodes cost nothing in the serialized layer. Still reserve
    # the worst case for every new octet before tracing it.
    holes.sort()
    admitted = 0
    while admitted < len(holes):
        budget = cfg["memory"]-len(data["nodes"])*160-sum(len(c)*2048 for _,c in data["levels"])
        limit = min(budget//(8*2048+125*160),(cap-len(data["nodes"]))//125)
        if limit <= 0:
            break
        batch = holes[admitted:admitted+limit]
        extra = [(x+i*2,y+j*2,z+k*2) for _,(x,y,z) in batch for i,j,k in OFFSETS]
        bake_vertices(scene,data,extra,2)
        selected.update(extra)
        data["levels"][5][1] = sorted(selected)
        admitted += len(batch)
    cfg.update(childCorners=5,childCandidates=len(holes),childBlocks=admitted)
    cpu.require(len(data["nodes"])<=cap)
    print("children",len(holes),admitted,flush=True)


def interiors(scene, data, cap, layer, minimum):
    """Detect narrow free components missed by the eight offset samples."""
    reader = scene.reader(layer)
    h,cells = data["levels"][3]
    cpu.require(h==8 and len(data["levels"]) in (4,7,8,9))
    cfg = data["settings"]
    cpu.require(minimum in (2,5))
    cfg.update(detail=1,nodes=cap,coverage=1,interiors=1 if minimum==2 else 2)
    if len(data["levels"])==4:
        data["levels"].append([4,[]])
    cfg["depth"] = len(data["levels"])
    selected = set(map(tuple,data["levels"][4][1]))
    holes = []
    for cell in cells:
        p = np.asarray(cell)+h*.5
        if all(tuple(np.add(cell,np.multiply(d,4))) in selected for d in OFFSETS) or not scene.valid(p):
            continue
        visible = 0
        for q in cell+h*cpu.CORNERS:
            node = reader.nodes.get(tuple(q))
            if node is not None and scene.visible(p,node[0]):
                visible += 1
                if visible>=minimum:
                    break
        if visible<minimum:
            holes.append((visible,tuple(cell)))
    # Charge each full block and its guard before allocation. Deep layers
    # may have space for only a few blocks, or already cover every centre.
    budget = cfg["memory"]-len(data["nodes"])*160-sum(len(c)*2048 for _,c in data["levels"])
    limit = max(0,min(budget//(8*2048+125*160),(cap-len(data["nodes"]))//125))
    cfg.update(interiorCandidates=len(holes),interiorBlocks=min(len(holes),limit))
    print("interiors",len(holes),limit,flush=True)
    extra = [(x+i*4,y+j*4,z+k*4) for _,(x,y,z) in sorted(holes)[:limit] for i,j,k in OFFSETS]
    if extra:
        bake_vertices(scene,data,extra,4)
    data["levels"][4][1] = sorted(selected.union(extra))
    cpu.require(len(data["nodes"])<=cap)


def build(payload):
    name,args,manifest = payload
    start = time.perf_counter()
    rel = Path("maps")/name/"lighting"
    src, folder = args.source/rel, args.output/rel
    dest = args.output/name
    dest.mkdir()
    folder.mkdir(parents=True)
    record = json.loads((args.source/name/"full.json").read_bytes())
    meta = args.source/name/"full-base.json"
    child = getattr(args,"children",False)
    minimum = child or getattr(args,"interiors",None)
    scopes = ("physical-v1","detail-v1") if minimum else ("detail-v1" if args.extend or args.half else "physical-v1",)
    cpu.require(record["scope"] in scopes and digest(meta)==record["source"]
                and digest(src/"grid.sh1")==record["layer"])
    shutil.copyfile(meta,dest/meta.name)
    for ext,sha in json.loads(meta.read_bytes())["files"].items():
        cpu.require(ext in ("bin","json","rho","pos","alpha.json"))
        f = "grid."+ext
        cpu.require(digest(src/f)==sha)
        if getattr(args,"link_base",False):
            # Read-only inputs in another verified build on the same volume.
            (folder/f).hardlink_to(src/f)
        else:
            shutil.copyfile(src/f,folder/f)
    scene_path = Path("maps")/(name+".lightscene.json")
    shutil.copyfile(args.source/scene_path,args.output/scene_path)
    scene = ag.Scene(name,args.root,args.output/"maps",bg.bsp.archive_view(),None,manifest)
    data = json.loads((src/"grid.sh1").read_bytes())
    signature = data.pop("sha256")
    cpu.require(data["settings"].get("alphaVisibility")==scene.alpha_hash)
    depths = (5,7,8,9) if child else (4,7,8,9) if minimum else (7,8) if args.half else (7,) if args.extend else (4,)
    cpu.require(data["inputs"]==scene.identity and cpu.sha(cpu.encode(data))==signature
                and len(data["levels"]) in depths)
    for (_,v),mask in zip(scene.coarse.values(),data["disk"]):
        v[27:] = [(mask>>i)&1 for i in range(4)]
    cap = min(90000, ((192<<20)-272)//216-len(scene.coarse))
    if getattr(args,"coverage",False) or minimum:
        layer = cpu.load(src/"grid.sh1",scene.identity,scene.layout,scene.coarse,record["settings"])
        cpu.require(layer is not None)
        if child:
            weak_children(scene,data,cap,layer)
        elif minimum:
            interiors(scene,data,cap,layer,minimum)
        else:
            coverage(scene,data,cap,layer)
    elif args.half:
        half_level(scene,data,cap)
    elif args.extend:
        extend(scene,data,cap)
    else:
        subdivide(scene,data,cap)
    path = folder/"grid.sh1"
    blob = ag.pack(data)
    cpu.require(len(blob)<=data["settings"]["memory"])
    write(path,blob)
    settings = cpu.sha(cpu.encode(data["settings"]))
    layer = cpu.load(path,scene.identity,scene.layout,scene.coarse,settings)
    cpu.require(layer is not None)
    counts = [len(c) for h,c in data["levels"][4:]]
    print(name,counts,len(data["nodes"]),len(blob),flush=True)
    reader = scene.reader(layer)
    native = full_grid.replay(scene,folder,reader,dest,args.fixture)
    record.update(scope="detail-v1",parent=record["layer"],layer=digest(path),
                  settings=settings,native=native,nodes=len(data["nodes"]),detail=counts,
                  seconds=round(time.perf_counter()-start,2))
    write(dest/"full.json",cpu.encode(record))
    return name,record["seconds"],native["checked"]


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("source","root","fixture","output"):
        parser.add_argument("--"+k,type=Path,required=True)
    parser.add_argument("--workers",type=int,default=3)
    parser.add_argument("--maps",nargs="+",required=True)
    parser.add_argument("--link-base",action="store_true",help="hard-link immutable verified base files on the same volume")
    budget = parser.add_mutually_exclusive_group()
    budget.add_argument("--children",action="store_true",help="split weak four-unit interior cells")
    budget.add_argument("--interiors",type=int,choices=(2,5),help="minimum visible corners at the center (quarter support or majority)")
    budget.add_argument("--coverage",action="store_true",help="subdivide unsupported interiors")
    budget.add_argument("--half",action="store_true",help="split nonlinear unit or half-unit cells of a detail layer")
    budget.add_argument("--extend",action="store_true",help="spend a larger budget on an existing detail layer")
    args = parser.parse_args()
    cpu.require(Path("build").resolve() in args.output.resolve().parents and len(set(args.maps))==len(args.maps))
    cp.dispatch(build,args)
