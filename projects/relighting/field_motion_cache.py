"""Cache physical samples for bounded SH1 motion experiments, without editing any layer."""
import json
import sys
import time

import numpy as np

from .field_grid import ROOT, MAPS, H, ag, bg, cpu, cp, open_scene, bake_vertices

OUT = ROOT/"motion"
LENGTH = 129


def candidates(name):
    scores = json.loads((ROOT/(name+".scores")).read_bytes())
    ranked = sorted(scores, key=lambda r: (-r["interior"], r["cell"]))
    unique = {}
    for r in ranked:
        unique.setdefault(tuple(r["cell"]), r["interior"])
    cells = list(unique)[:144]
    old = json.loads((ROOT/"96"/name/"full.json").read_bytes())["added"]
    cpu.require(cells[:len(old)] == list(map(tuple, old)))
    return np.array(cells), np.array([unique[c] for c in cells]), len(old)


def probes(cells):
    # Independent half-unit pairs through the middle of each transition and the core.
    offsets = []
    for d in np.eye(3)[:2]:
        for radius in (-16., 0., 16.):
            offsets.extend((radius+t)*d for t in (-.25,.25))
    return cells[:,None]+[8.,8.,8.5]+np.array(offsets)


def routes(cells, count):
    # Route centres and orientation fixed before any movement samples are observed.
    rng = np.random.default_rng(15002)
    ids = np.concatenate([rng.choice(np.arange(a,b),8,replace=False)
                          for a,b in ((0,24),(24,count),(count,len(cells)))])
    shift = rng.uniform(-4.,4.,(len(ids),3))
    shift[:,2] = rng.choice([-5.625,3.375,6.125],len(ids))
    direction = np.array([[.8,.6,0],[-.6,.8,0],[.6,-.8,0],[-.8,-.6,0]])
    direction = direction[np.arange(len(ids))%4]
    return (cells[ids]+8+shift)[:,None]+direction[:,None]*np.linspace(-32,32,LENGTH)[None,:,None], ids


def dc(a, sun):
    full = a[..., :3]@ag.Y*.2820947918e-4
    direct = a[...,27:]@sun if sun is not None else 0.
    return np.stack([full, full-direct], axis=-1)


def sample(scene, reader, nodes, cells, points):
    # Outside the candidate union use the unmodified Reader. Inside, all candidates
    # are disjoint from older rings and only the base and h=16 can contribute.
    tree = bg.cKDTree(cells+8)
    active = tree.query(points,p=np.inf)[0] < 24
    base = np.full((len(points),2),np.nan)
    fine = base.copy()
    ramp = np.zeros(len(points))
    sun = reader.sun.sh[:,:3]@ag.Y*.2820947918e-4 if reader.sun is not None else None
    for i,p in enumerate(points):
        a = reader.sample(p)
        if a is None:
            continue
        base[i] = dc(a,sun)
        fine[i] = base[i]
        if not active[i]:
            continue
        lo = reader.origin+(p-reader.origin)//H*H
        f = (p-lo)/H
        weights = np.prod(np.where(cpu.CORNERS,f,1-f),axis=1)
        total = 0.
        acc = np.zeros(31)
        for q,w in zip(lo+H*cpu.CORNERS,weights):
            node = nodes.get(tuple(q))
            if w and node is not None and scene.visible(p,node[0]):
                acc += w*node[1]
                total += w
        if total > 0:
            fine[i] = dc(acc/total,sun)
        t = np.clip((total-.25)*4,0,1)
        ramp[i] = t*t*(3-2*t)
    return base, fine, ramp


def cache(name):
    start = time.perf_counter()
    scene, reader, data, _, _ = open_scene(name)
    cells, scores, count = candidates(name)
    cpu.require(not np.any(reader.step % H))
    folder = ROOT/"96"/"maps"/name/"lighting"
    layer = json.loads((folder/"grid.sh1").read_bytes())
    sha = layer.pop("sha256")
    first = len(data["nodes"])
    cpu.require(sha == cpu.sha(cpu.encode(layer)) and layer["inputs"] == scene.identity and
                layer["nodes"][:first] == data["nodes"])
    # Temporary union for ranking only. Never expose it to the engine.
    bake_vertices(scene,layer,cells[count:],H)
    extra = layer["nodes"][first:]
    nodes = reader.nodes.copy()
    for row in extra:
        nodes[tuple(row[:3])] = np.add(row[:3],row[3:6]), np.asarray(row[6:])
    train = probes(cells).reshape(-1,3)
    test, ids = routes(cells,count)
    archive = np.load(ROOT/(name+".audit.npz"))
    old = archive["label"] == "route"
    new = np.vstack([train,test.reshape(-1,3)])
    points = np.vstack([new,archive["p"][old]])
    print(name,"nodes",len(extra),"points",len(points),flush=True)
    reference = np.full((len(points),2),np.nan)
    valid = np.flatnonzero([scene.valid(p) for p in new])
    sun = reader.sun.sh[:,:3]@ag.Y*.2820947918e-4 if reader.sun is not None else None
    for j in range(0,len(valid),1024):
        ix = valid[j:j+1024]
        reference[ix] = dc(scene.trace(points[ix]),sun)
    reference[len(new):,0] = archive["truth"][old,0]
    print(name,"traced",round(time.perf_counter()-start,1),flush=True)
    base,fine,ramp = sample(scene,reader,nodes,cells,points)
    np.testing.assert_allclose(base[len(new):,0],archive["values"][1,old,0],atol=1e-8)
    cp.write(OUT/(name+".nodes"),cpu.encode(extra))
    cp.save(OUT/(name+".npz"), cells=cells, scores=scores, count=count, ids=ids, points=points,
            base=base, fine=fine, ramp=ramp, reference=reference, trained=len(train), tested=len(new),
            original=archive["values"][3,old,0], seconds=time.perf_counter()-start)
    print(name,"done",round(time.perf_counter()-start,1),flush=True)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for name in sys.argv[1:] or MAPS:
        if name not in MAPS:
            raise ValueError(name)
        cache(name)
