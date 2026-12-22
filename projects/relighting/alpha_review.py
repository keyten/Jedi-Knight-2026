"""Reproducible receiver measurements and isolated v2 pilot grids."""
import csv
import ctypes
import io
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

import numpy as np
from PIL import Image

from . import bake_grid as bg
from .alpha_visibility import Masks, restore
from .grid_positions import Space


def peak():
    # Windows PROCESS_MEMORY_COUNTERS.PeakWorkingSetSize
    counters = (ctypes.c_size_t*10)()
    process = ctypes.c_void_p(-1)
    if not ctypes.windll.psapi.GetProcessMemoryInfo(process, ctypes.byref(counters), ctypes.sizeof(counters)):
        raise OSError("process memory")
    return round(counters[1]/2**20, 1)


def points(w, g, space, scene):
    if w.name == "t2_rancor":
        c = np.array([s["emitter"]["center"] for s in scene["sources"]
                      if s["id"] in {"fixture-"+str(i) for i in range(11437,11449)}])
        assert len(c) == 12
        starts = c-[0,0,84]
    elif w.name == "vjun2":
        starts = np.array([[1918,1009,248.]])
    else:
        starts = np.array([list(map(float,e["keys"]["origin"].split())) for e in w.entities
                           if e["keys"].get("classname") == "NPC_Snowtrooper"][:4])
    starts = np.vstack([starts+[dx,0,0] for dx in range(-32,33,8)])
    h,t = g.trace(starts,np.tile([0,0,-1.],(len(starts),1)))
    rows = []
    for origin,i,z in zip(starts,h,t):
        if i < 0 or not 0 < z < 150 or abs(g.normal[i,2]) < .9:
            continue
        for kind,height in (("surface",.25),("character",32)):
            p = origin+[0,0,height-z]
            radius = .1 if kind=="surface" else 15
            if min(space.leaf(p)[:2]) >= 0 and all(d.max()>radius for _,d in space.nearby(p,radius)):
                rows.append((kind,*p))
    assert set(r[0] for r in rows)=={"surface","character"}
    return rows


def evaluate(g, scene, cookies, p, mode):
    # Count only production rays. Capture direct before bake adds its bounce.
    calls = []
    original = bg.illuminate
    def record(*args):
        result = original(*args)
        if len(args)==4:
            calls.append(result.copy())
        return result
    before = time.perf_counter()
    rays = 0
    raw = g.trace
    def count(origin, direction):
        nonlocal rays
        rays += len(origin)
        return raw(origin,direction)
    with patch.object(bg,"illuminate",record), patch.object(g,"trace",count):
        total = bg.bake(g,scene,cookies,p)
    elapsed = time.perf_counter()-before
    direct, = calls
    dc = np.stack([x[:,0]@[.2126,.7152,.0722]*.2820947918 for x in (direct,total-direct,total)],axis=1)
    print(mode,len(p),rays,elapsed,dc.mean(0),flush=True)
    return dc,dict(seconds=elapsed,segments=rays,peakMiB=peak(),
                   stats=dict(g.masks.stats) if hasattr(g,"masks") else dict(rays=rays))


def review(root,out,name):
    bg.ROOT = root/"after/maps"
    files = bg.bsp.archive_view()
    w = bg.bsp.Bsp(name,files)
    raw = bg.bsp.read_member(files,"maps/"+name+".bsp")
    scene = bg.load_scene((bg.ROOT/(name+".lightscene.json")).read_bytes())
    assert scene["bspSha256"]==bg.sha(raw)
    cookies = {}
    for s in scene["sources"]:
        if "cookie" in s["emitter"]:
            path = s["emitter"]["cookie"]["path"]
            cookies[path] = np.asarray(Image.open(io.BytesIO(bg.bsp.read_member(files,path.lower()))).convert("RGB"))/255
    space = Space(bg.bsp.bsp_lumps(raw), w.shader_cflags)
    geom = bg.Geometry(w,np.ones((32,3)))
    rows = points(w,geom,space,scene)
    p = np.array([r[1:] for r in rows])
    print(name,len(p),p[0],flush=True)
    report = {}
    values = {}
    for mode in ("opaque","point","bilinear"):
        dest = out/mode/"maps"
        bg.generate(name,files,True,pilot_points=p,output=dest,alpha=None if mode=="opaque" else mode)
        folder = dest/name/"lighting"
        g = bg.Geometry(w,np.fromfile(folder/"grid.rho","<f4").reshape(32,3).astype(float))
        start = time.perf_counter()
        restore(g,files,folder)
        setup = time.perf_counter()-start
        values[mode],report[mode] = evaluate(g,scene,cookies,p,mode)
        report[mode]["setup"] = setup
        report[mode]["grid"] = bg.sha((folder/"grid.bin").read_bytes())
        if name!="t2_rancor":
            np.testing.assert_array_equal(values[mode],values["opaque"])
            assert report[mode]["grid"]==report["opaque"]["grid"]
        if name=="t2_rancor":
            local = dict(scene,sources=[s for s in scene["sources"] if s["id"] in
                         {"fixture-"+str(i) for i in range(11437,11449)}],
                         environment=dict(directional=None,dome=None))
            if hasattr(g,"masks"):
                g.masks.stats.clear()
            values[mode+"12"],report[mode+"12"] = evaluate(g,local,cookies,p,mode+"12")
    with (out/(name+".csv")).open("w",newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["receiver","x","y","z"]+[m+"_"+k for m in values for k in ("direct","bounce","DC")])
        writer.writerows([*r,*np.concatenate([a[i] for a in values.values()])] for i,r in enumerate(rows))
    (out/(name+".json")).write_text(json.dumps(report,indent=2))


if __name__=="__main__":
    review(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
