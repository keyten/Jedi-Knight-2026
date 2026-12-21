"""Hidden SP replay of the immutable coverage controls and new interior centres."""
import argparse
import csv
from functools import partial
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np

from .coverage_report import read_logs
from .coverage_routes import candidates
from .occlusion_campaign import commands,points,read,rt,settings,summarize,verify
from .occlusion_report import check,probes,require,signature,solid
from .recovery_report import dc
from projects.relighting.campaign_points import digest


def install(maps,home,names,case,*,layers,split,rect,oc):
    os.link(oc,home/"zz_geometry.pk3")
    for name in names:
        folder = Path("maps")/name/"lighting"
        (home/folder).mkdir(parents=True)
        scene = Path("maps")/(name+".lightscene.json")
        os.link(layers/scene,home/scene)
        for ext in ("json","bin","rho","pos","sh1"):
            rel = folder/("grid."+ext)
            os.link(layers/rel,home/rel)
        os.link(split/name/"grid.od2",home/folder/"grid.od2")
        if name=="t3_rift":
            os.link(rect/name/"grid.rx1",home/folder/"grid.rx1")


def query(layer,old,neighbors):
    controls = candidates(old,points(old),neighbors)
    a,b,_ = np.split(controls,3)
    existing = set(map(tuple,old["levels"][4][1])) if len(old["levels"])>4 else set()
    cells = sorted(set(map(tuple,layer["levels"][4][1]))-existing)
    if cells:
        cells = np.asarray(cells)[np.linspace(0,len(cells)-1,min(48,len(cells)),dtype=int)]
        a = np.vstack((a,cells+2))
        b = np.vstack((b,cells+[2.125,2,2]))
    return np.vstack((a,b,a)).astype("f")


def child_queries(controls,layer,parent):
    a,b,c=np.split(controls,3)
    require(np.array_equal(a,c) and layer["settings"]["childCorners"]==5,"child route")
    prev=set(map(tuple,parent["levels"][5][1])) if len(parent["levels"])>5 else set()
    new=sorted(set(map(tuple,layer["levels"][5][1]))-prev)
    if not new:
        return controls
    cells=np.asarray(new)[np.linspace(0,len(new)-1,min(48,len(new)),dtype=int)]
    a=np.vstack((a,cells+1))
    b=np.vstack((b,cells+[1.125,1,1]))
    return np.vstack((a,b,a)).astype("f")


def compare(ref,rows):
    n,m = len(ref)//3,len(rows)//3
    require(n<=m,"missing controls")
    prev = [rows[j*m+i] for j in range(3) for i in range(n)]
    new = [rows[j*m+i] for j in range(3) for i in range(n,m)]
    for a,b in zip(ref,prev):
        require(a.splitlines()[0].split()[-3:]==b.splitlines()[0].split()[-3:],"changed position")
    skipped,inside = check(prev)
    lost = sum(np.isfinite(dc(a)) and not np.isfinite(dc(b)) for a,b in zip(ref,prev))
    gained = sum(not np.isfinite(dc(a)) and np.isfinite(dc(b)) for a,b in zip(ref,prev))
    failed,blocked = check(new) if new else (0,0)
    require(not any(solid(r) and np.isfinite(dc(r)) for r in rows),"solid leak")
    return dict(controls=len(ref),solid=inside,rejected=skipped-inside,gained=int(gained),lost=int(lost),
                additional=len(new),additionalSolid=blocked,additionalRejected=failed-blocked,
                retries=sum("GridRecovery " in r for r in rows))


def run(base,rift,oc,layers,split,rect,previous,assets,binaries,output,names,batch,reference=None,parents=None,cache=False,child_reference=None,rays=False):
    require(Path("build").resolve() in output.resolve().parents and 1<=batch<=6,"isolated build")
    output.mkdir(parents=True,exist_ok=True)
    verify(base,"8fb64aa5359ac167eba3ba56e23231682a8dbc571edce25035f3f4aa14fe2223")
    verify(rift,"767ac805744624d0d336aa0d3c82206ccbf0c4a32e35fac8b58df80ee016bc2d")
    verify(oc,"73e2c87619be2270c9b8d0dc302eefed2a823364b627e1e1cb5b5bfa262dcdaa")
    with ZipFile(oc) as z:
        meta=json.loads(z.read("receipts/occlusion.json"))["maps"]
    old=read_logs(previous/"play")
    expanded=read_logs(previous/"near")
    old.update(expanded)
    require(old.keys()==meta.keys() and len(old)==34,"reference")
    names=names or sorted(old)
    baseline=read_logs(reference) if reference else {}
    if child_reference:
        require(parents is not None,"need original layers")
        old=read_logs(child_reference)
        require(old.keys()==meta.keys(),"incomplete parent logs")
    cfg=settings("od2")
    cfg["r_lightSceneGridRayCache"]=int(rays)
    cfg["r_lightSceneGridVisibilityFirst"]=int(reference is not None or cache)
    cfg["r_lightSceneGridSearchCache"]=int(cache)
    cfg.update(r_lightSceneGridGuard=0,r_lightSceneGridRecovery=1,r_lightSceneGridOcclusion=1,
               r_lightSceneGridDetail=1,r_lightSceneGridHalf=1,r_lightSceneGridRect=1,r_lightSceneObjectDirectCampaign=1)
    for i in range(0,len(names),batch):
        group=names[i:i+batch]
        case="oc"+group[0]
        queries,records={},{}
        for name in group:
            record=json.loads((split/name/"od.json").read_bytes())
            path=layers/"maps"/name/"lighting/grid.sh1"
            require(record["layer"]==digest(path) and record["sha256"]==digest(split/name/"grid.od2"),name)
            layer=json.loads(path.read_bytes())
            require(layer["settings"]["interiors"]==2 and
                    all(layer["inputs"][k]==meta[name][k] for k in ("bsp","scene")),name)
            with ZipFile(rift if name=="t3_rift" else base) as z:
                ref=json.loads(z.read("maps/"+name+"/lighting/grid.sh1"))
            route=layer
            if parents:
                source=parents/"maps"/name/"lighting/grid.sh1"
                require(digest(source)==json.loads((layers/name/"full.json").read_bytes())["parent"],"parent")
                route=json.loads(source.read_bytes())
            queries[name]=query(route,ref,26 if name in expanded else 8)
            if child_reference:
                require(len(queries[name])==len(old[name]),"changed parent route")
                queries[name]=child_queries(queries[name],layer,route)
            records[name]=record
            del layer,ref
        with TemporaryDirectory(dir=output.resolve()) as tmp:
            root=Path(tmp)
            rt.run(None,root,case,map_names=group,executable_dir=binaries,basepath=assets.resolve(),
                   install=partial(install,layers=layers,split=split,rect=rect,oc=oc),overrides=cfg,
                   make_commands=partial(commands,queries=queries))
            log=read(root,case)
            require("GridBaseMismatch" not in log,"base visibility mismatch")
            (output/(case+".log")).write_text(log,encoding="utf8")
        for name in group:
            record=records[name]
            startup=log.split("BEGIN_"+name+"\n")[0].rsplit("Server Initialization",1)[-1]
            require(f'GridRefine ready nodes={record["extra"]} ' in startup and
                    f'{record["base"]+record["extra"]} nodes, OD02' in startup,"wrong layer "+name)
            row=summarize(log,name,queries[name],meta[name])
            samples=probes(log,name)
            row.update(compare(old[name],samples))
            if reference:
                require(len(baseline[name])==len(samples) and all(
                    a.splitlines()[0].split()[-3:]==b.splitlines()[0].split()[-3:]
                    and signature(a)==signature(b) for a,b in zip(baseline[name],samples)),
                    "visibility or SH changed "+name)
            (output/(name+".json")).write_text(json.dumps(row))
            print(name,row["queries"],row["rejected"],row["additionalRejected"],row["lost"],flush=True)
    results=[json.loads((output/(name+".json")).read_bytes()) for name in sorted(old)
             if (output/(name+".json")).exists()]
    with (output/"campaign.csv").open("w",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=results[0],lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("base","rift","oc","layers","split","rect","previous","assets","binaries","output"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--names",nargs="+")
    parser.add_argument("--batch",type=int,default=3)
    parser.add_argument("--compare",dest="reference",type=Path,
                        help="Enable visibility-first and compare against these ordinary logs")
    parser.add_argument("--parents",type=Path,help="Freeze original interior routes before subdivision")
    parser.add_argument("--cache",action="store_true",help="Explicitly enable visibility-first and search cache")
    parser.add_argument("--child-reference",type=Path,help="compare all original controls and sample the new two-unit cores")
    parser.add_argument("--rays",action="store_true")
    run(**vars(parser.parse_args()))
