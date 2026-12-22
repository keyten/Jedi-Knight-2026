"""Physical samples around candidate cores for the connected SH1 pilot."""
from itertools import product
import json
import sys
import time

import numpy as np

from .field_grid import ROOT, MAPS, H, ag, bg, cpu, cp, open_scene, bake_vertices
from .field_motion import training
from .field_motion_cache import OUT as PRIOR, dc, sample

OUT = ROOT/"blocks"
GRID = np.array(list(product(range(-3,4),range(-3,4),[0])))
MOVES = np.array([[-.25,0,0],[.25,0,0],[0,-.25,0],[0,.25,0]])


def seeds(name):
    # Use only the training prefix of the previous experiment. No routes or outlier tables.
    with np.load(PRIOR/(name+".npz")) as d:
        cells = d["cells"]
        k = int(d["trained"])
        priority, gain, risk, count = training(d["base"][:k,1],d["fine"][:k,1],d["ramp"][:k],
                                               d["reference"][:k,1], d["scores"])
    order = np.argsort(-priority,kind="stable")
    ids = list(dict.fromkeys([*range(20),*order]))[:40]
    return cells, np.array(ids)


def allowed(scene,reader,keys):
    origin,step,dims = scene.layout
    end = origin+step*(dims-1)
    old = [(np.array(c)+h*.5,h*.5) for h,cells in reader.levels for c in cells]
    centers,radii = zip(*old)
    tree = bg.cKDTree(centers)
    radii = np.array(radii)
    result = []
    for q in keys:
        p = q+H*.5
        if np.any(q<origin) or np.any(q+H>end):
            continue
        ids = tree.query_ball_point(p,1.5*H+radii.max(),p=np.inf)
        if ids and np.any(np.max(abs(tree.data[ids]-p),axis=1)<radii[ids]+1.5*H):
            continue
        if reader.sample(p) is not None:
            result.append(q)
    return np.array(result)


def measure(scene,reader,nodes,cells,p):
    b,f,r = sample(scene,reader,nodes,cells,p)
    truth = np.full_like(b,np.nan)
    sun = reader.sun.sh[:,:3]@ag.Y*.2820947918e-4 if reader.sun else None
    ids = np.flatnonzero(np.isfinite(b[:,0]))
    for i in range(0,len(ids),1024):
        batch = ids[i:i+1024]
        truth[batch] = dc(scene.trace(p[batch]),sun)
    return dict(b=b,f=f,r=r,t=truth)


def union_nodes(reader,rows):
    nodes = reader.nodes.copy()
    for row in rows:
        nodes[tuple(row[:3])] = np.add(row[:3],row[3:6]),np.asarray(row[6:])
    return nodes


def cache(name):
    start = time.perf_counter()
    scene,reader,data,_,_ = open_scene(name)
    cells,ids = seeds(name)
    centers = cells[ids,None]+H*GRID
    inner = np.max(abs(GRID),axis=1)<=2
    keys = allowed(scene,reader,np.unique(centers[:,inner].reshape(-1,3),axis=0))
    # Temporary union only. Each selected layout is baked and validated separately.
    previous = json.loads((PRIOR/(name+".nodes")).read_bytes())
    offset = len(data["nodes"])
    data["nodes"].extend(previous)
    print(name,len(keys),"candidate cores",flush=True)
    bake_vertices(scene,data,keys,H)
    rows = data["nodes"][offset:]
    nodes = union_nodes(reader,rows)
    cp.write(OUT/(name+".nodes"),cpu.encode(rows))
    points = (centers[:,:,None]+[8,8,8.875]+MOVES).reshape(-1,3)
    print(name,len(rows),"nodes",round(time.perf_counter()-start,2),flush=True)
    unique,index = np.unique(points,axis=0,return_inverse=True)
    values = measure(scene,reader,nodes,keys,unique)
    values = {key:v[index.ravel()] for key,v in values.items()}
    cp.save(OUT/(name+".npz"),ids=ids,cells=cells,keys=keys,p=points,seconds=time.perf_counter()-start,
            **values)
    print(name,"trained",round(time.perf_counter()-start,2),flush=True)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for name in sys.argv[1:] or MAPS:
        if name not in MAPS:
            raise ValueError(name)
        cache(name)
