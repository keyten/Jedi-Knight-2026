"""Held-out, full-length crossings fixed independently of the fitted rectangles."""
import json
import sys
import time

import numpy as np

from .field_blocks_cache import OUT, MAPS, open_scene, measure, union_nodes, cp

LENGTH = 273


def routes(cells,ids):
    rng = np.random.default_rng(15003)
    other = np.setdiff1d(np.arange(len(cells)),ids)
    used = np.r_[ids,rng.choice(other,8,replace=False)]
    theta = np.radians(17+90*(np.arange(len(used))%4)+rng.uniform(-12,12,len(used)))
    direction = np.column_stack((np.cos(theta),np.sin(theta),np.zeros_like(theta)))
    shift = rng.uniform(-5.75,5.75,(len(used),3))
    shift[:,2] = rng.choice([-6.25,-3.75,2.375,5.375],len(used))
    p = (cells[used]+8+shift)[:,None]+np.linspace(-68,68,LENGTH)[None,:,None]*direction[:,None]
    return p,used


def cache(name):
    start = time.perf_counter()
    scene,reader,_,_,_ = open_scene(name)
    with np.load(OUT/(name+".npz")) as d:
        p,used = routes(d["cells"],d["ids"])
        keys = np.vstack([d["keys"],d["cells"]])
        if set(map(tuple,p.reshape(-1,3))).intersection(map(tuple,d["p"])):
            raise ValueError("training overlap")
    nodes = union_nodes(reader,json.loads((OUT/(name+".nodes")).read_bytes()))
    print(name,"testing",len(p),"routes",flush=True)
    v = measure(scene,reader,nodes,keys,p.reshape(-1,3))
    cp.save(OUT/(name+".routes.npz"),used=used,p=p,**v)
    print(name,"done",round(time.perf_counter()-start,2),flush=True)


if __name__ == "__main__":
    for name in sys.argv[1:] or MAPS:
        if name not in MAPS:
            raise ValueError(name)
        if not (OUT/(name+'.routes.npz')).exists():
            cache(name)
