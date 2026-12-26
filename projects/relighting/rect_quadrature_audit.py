"""10B. Compare a fixed scene and a single emitter with independent shadow queries."""
import argparse
import csv
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from . import adaptive_grid as ag, rect_integral as ri
from .adaptive_grid import bg,cpu

CASES = {"academy1":["return-high-south"], "t1_rail":["rail-8925"],
         "t2_dpred":["fixture-9307","fixture-9308"], "t3_hevil":["fixture-7491"],
         "vjun1":["model-721-0"]}


def metrics(values):
    return np.column_stack((values[:,0]@ag.Y*.2820947918,values[:,9:]@ag.Y))*1e-4


def positions(p,e,rng):
    r,n = np.array(e["right"]),np.array(e["direction"])
    u = np.cross(n,r)
    jitter = rng.uniform(-1,1,(24,3))*min(e["size"])*.3
    line = np.linspace(-.5,.5,65)[:,None]*min(e["size"])*r
    far = e["center"]+max(e["size"])*np.array([1.,2.,3.])[:,None]*n
    return np.vstack((p,p+jitter,p+line,far))


def write(path,rows):
    with path.open("x",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def benchmark(g,doc,source,p,expected,out,rng):
    name,key = doc["map"],source["id"]
    points = positions(p,source["emitter"],rng)
    rows = [dict(map=name,id=key,index=i,x=x,y=y,z=z) for i,(x,y,z) in enumerate(points)]
    values = {}
    for mode,method in [("n2",2),("n8",8),("n32",32),("n64",64),("adaptive","adaptive"),
                        ("fraction","fraction"),("uncapped",2),("shift",2),("rotated",2)]:
        stats = {}
        start = perf_counter()
        v = ri.integrate(g,source,points,method,cap=mode!="uncapped",
                         phase=.25 if mode=="shift" else .5,stats=stats,rotate=mode=="rotated")
        seconds = perf_counter()-start
        values[mode] = metrics(v)
        scale = (np.array(source["colorY1"])@ag.Y)*.2820947918**2*1e-4
        for i,row in enumerate(rows):
            row[mode] = values[mode][i,0]
            row[mode+"Open"] = stats["open"][i]*scale
            row["exactOpen"] = stats["exact"][i]*scale
            row[mode+"Seconds"] = seconds
            row[mode+"Rays"] = stats["rays"]
        if mode in expected:
            np.testing.assert_allclose(values[mode][0,0],float(expected[mode]),atol=1e-6)
    for k in (128,256,512):
        dense = metrics(ri.integrate(g,source,points[:1],k))[0]
        rows[0]["n"+str(k)] = dense[0]
    for mode,v in values.items():
        rows[0][mode+"AxisVs512"] = max(abs(v[0,1:]-dense[1:]))
        for row,err in zip(rows,abs(v[:,1:]-values["n64"][:,1:])):
            row[mode+"AxisMax"] = max(err)
    # Compare the complete scene at the actual receiver. Substitute only the selected
    # direct term in the reference, leaving all other emitters and bounce fixed.
    q = points[:1]
    start = perf_counter()
    full = bg.bake(g,doc,{},q)
    rows[0]["baseTime"] = perf_counter()-start
    rows[0]["scene"] = metrics(full)[0,0]
    rows[0]["sceneReference"] = rows[0]["scene"]+rows[0]["n512"]-rows[0]["n2"]
    if out:
        g.rect_correction = ri.correction
        try:
            start = perf_counter()
            updated = bg.bake(g,doc,{},q)
            rows[0]["adaptiveTime"] = perf_counter()-start
            rows[0]["sceneAdaptive"] = metrics(updated)[0,0]
            rest = dict(doc,sources=[s for s in doc["sources"] if s["id"]!=key])
            residual = bg.bake(g,doc,{},q,direct_scene=rest)
            isolated = dict(doc,sources=[source],environment=dict(dome=None,directional=None))
            direct = bg.illuminate(g,isolated,{},q)
            np.testing.assert_allclose(updated,residual+direct,atol=1e-6)
        finally:
            del g.rect_correction
    print(name,key,[round(rows[0][k],6) for k in values],flush=True)
    return rows,values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path("build/relighting"))
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--adaptive",action="store_true",help="also bake the complete scene with adaptive direct rectangles")
    args = parser.parse_args()
    cpu.require(Path("build").resolve() in args.output.resolve().parents)
    args.output.mkdir(parents=True,exist_ok=False)
    root = args.root/"rooms6"
    audit = args.root/"audit6"
    files = bg.bsp.archive_view()
    ag.verify(root,files)
    settings = dict(rule=ri.SETTINGS,adaptive=args.adaptive,manifest=bg.sha((root/"manifest.json").read_bytes()),
                    seed=916021)
    (args.output/"settings.json").write_bytes(cpu.encode(dict(settings,sha256=cpu.sha(cpu.encode(settings)))))
    rng = np.random.default_rng(settings["seed"])
    with (audit/"quadrature.csv").open() as f:
        checks = list(csv.DictReader(f))
    with (audit/"standing.csv").open() as f:
        standing = list(csv.DictReader(f))
    rows = []
    for name,keys in CASES.items():
        doc = bg.load_scene((root/"maps"/(name+".lightscene.json")).read_bytes())
        cpu.require(doc["bspSha256"]==bg.sha(bg.bsp.read_member(files,"maps/"+name+".bsp")))
        from .rooms4_art import reflectance
        g = bg.Geometry(bg.bsp.Bsp(name,files),reflectance())
        for key in keys:
            source = next(s for s in doc["sources"] if s["id"]==key)
            check = next(r for r in checks if r["map"]==name and r["id"]==key)
            index = next(int(r["index"]) for r in standing if r["map"]==name and r["id"]==key and r["xyz"]==check["xyz"])
            p = np.load(audit/(name+".npz"))["p"][index]
            data,values = benchmark(g,doc,source,p,check,args.adaptive,rng)
            rows.extend(data)
            np.savez(args.output/(name+"-"+key+".npz"),**values)
    write(args.output/"samples.csv",rows)
    write(args.output/"centers.csv",[r for r in rows if r["index"]==0])


if __name__=="__main__":
    main()
