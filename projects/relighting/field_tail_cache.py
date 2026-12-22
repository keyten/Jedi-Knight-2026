"""Additional oblique training pairs and a disjoint set of test crossings."""
import json
import sys
import time

import numpy as np

from .field_blocks_cache import OUT as PRIOR, GRID, MAPS, open_scene, measure, union_nodes, cp
from .field_grid import ROOT

OUT = ROOT/"tails"


def probes(origins):
    # Stagger the two planes on opposite sides of the old central probes.
    centers = origins[:,None]+16*GRID+8
    offsets = np.array([[3.,-3.,-4.5],[-3.,3.,4.5]])
    vectors = np.array([[.15,.2,0],[-.2,.15,0]])
    pairs = offsets[:,None]+vectors[:,None]*np.array([-1,1])[:,None]
    return (centers[:,:,None,None]+pairs).reshape(-1,3)


def routes(cells,ids):
    rng = np.random.default_rng(15004)
    used = np.r_[ids,rng.choice(np.setdiff1d(np.arange(len(cells)),ids),8,replace=False)]
    theta = np.radians(48+90*(np.arange(len(used))%4)+rng.uniform(-18,18,len(used)))
    direction = np.column_stack((np.cos(theta),np.sin(theta),np.zeros_like(theta)))
    shift = rng.uniform(-7,7,(len(used),3))
    shift[:,2] = rng.choice([-5.875,-2.625,3.125,6.875],len(used))
    return (cells[used]+8+shift)[:,None]+np.linspace(-68,68,273)[None,:,None]*direction[:,None],used


def run(name):
    start = time.perf_counter()
    scene,reader,_,_,_ = open_scene(name)
    with np.load(PRIOR/(name+".npz")) as d:
        train = probes(d["cells"][d["ids"]])
        test,ids = routes(d["cells"],d["ids"])
        keys = np.vstack([d["keys"],d["cells"]])
        if np.intersect1d(np.r_[d["p"][:,2],train[:,2]],test[:,:,2]).size:
            raise ValueError("training overlap")
    nodes = union_nodes(reader,json.loads((PRIOR/(name+".nodes")).read_bytes()))
    for suffix,p in (("",train),(".routes",test)):
        points,index = np.unique(p.reshape(-1,3),axis=0,return_inverse=True)
        values = measure(scene,reader,nodes,keys,points)
        cp.save(OUT/(name+suffix+".npz"),p=p,used=ids,seconds=time.perf_counter()-start,
                **{k:v[index.ravel()] for k,v in values.items()})
        print(name,suffix,len(points),round(time.perf_counter()-start,2),flush=True)


if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    for name in sys.argv[1:] or MAPS:
        if name not in MAPS:
            raise ValueError(name)
        run(name)
