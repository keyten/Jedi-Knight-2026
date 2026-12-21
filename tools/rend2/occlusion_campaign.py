"""Run the OC01 campaign against verified SH1/OD02 releases, in hidden SP."""
import argparse
import csv
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np

from projects.relighting.campaign_points import cpu
from . import grid_runtime as rt, coverage_routes
from .grid_09b_sp import settings
from .grid_peaks_report import extract
from .grid_runtime_check import read


def verify(path,expected):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for part in iter(lambda:stream.read(1<<20),b""):
            sha.update(part)
    cpu.require(sha.hexdigest()==expected)


def points(layer):
    h,core = next((level[0],level[1]) for level in reversed(layer["levels"]) if level[1])
    cells = np.asarray(core)[np.linspace(0,len(core)-1,min(24,len(core)),dtype=int)]
    # Exercise changed origins as well as identical rays.
    a,b = (cells+h*np.array([x,.47,.53]) for x in (.41,.44))
    return np.vstack((a,b,a)).astype("f")


def commands(name,case,records,*,queries):
    setup = rt.commands(name,"routes",{name:[]})
    args = ["r_lightSceneInfo "+" ".join("%.9g"%x for x in p) for p in queries[name]]
    return setup[:setup.index("r_lightSceneGridTrace 1")]+[
        "echo START_PROBES","r_lightSceneGridTrace 1",*args,
        "r_lightSceneGridTrace 0","echo STOP_PROBES","r_lightSceneInfo","echo END_"+name]


def install(maps,home,names,case,*,archives):
    # Read-only mounts via NTFS links in this run's temporary home. Never
    # open the releases for writing. Newer map overrides sort last.
    for i,path in enumerate(archives):
        os.link(path,home/("zz_occlusion%d.pk3"%i))


def summarize(log,name,queries,meta):
    segment = log.split("BEGIN_"+name+"\n")[0].rsplit("Server Initialization",1)[-1]
    ready = re.findall(r"GridOcclusion ready triangles=(\d+) boxes=(\d+)",segment)
    cpu.require(ready and int(ready[-1][0])==meta["triangles"] and
                "ObjectDirect split loaded" in segment and "GridOcclusion fallback" not in segment)
    if name=="t3_rift":
        cpu.require("GridRect ready" in segment)
    dc,levels = extract(log,name,dict(p=queries),np.arange(len(queries)))
    n = len(dc)//3
    np.testing.assert_allclose(dc[:n],dc[-n:],atol=1e-6,rtol=0,equal_nan=True)
    np.testing.assert_array_equal(levels[:n],levels[-n:])
    active = np.isfinite(dc)&(levels>0)
    cpu.require(active[:n].any() and active[n:2*n].any())
    return dict(map=name,**meta,boxes=int(ready[-1][1]),queries=len(dc),
                accepted=int(np.isfinite(dc).sum()),refined=int(active.sum()),step=float(levels[active].min()))


def run(base,rift,overlay,assets,binaries,output,batch,names,coverage=None,neighbors=8,recovery=False):
    cpu.require(Path("build").resolve() in output.resolve().parents and 1<=batch<=8)
    output.mkdir(parents=True,exist_ok=True)
    verify(base,"8fb64aa5359ac167eba3ba56e23231682a8dbc571edce25035f3f4aa14fe2223")
    verify(rift,"767ac805744624d0d336aa0d3c82206ccbf0c4a32e35fac8b58df80ee016bc2d")
    archives = [base,rift,overlay]
    with ZipFile(overlay) as oc:
        meta = json.loads(oc.read("receipts/occlusion.json"))["maps"]
        cpu.require(len(meta)==34 and oc.testzip() is None)
        for name,item in meta.items():
            cpu.require(cpu.sha(oc.read("maps/"+name+"/lighting/grid.oc1"))==item["sha256"])
    patches = {}
    cpu.require(1<=neighbors<=26)
    if coverage:
        with ZipFile(coverage) as patch:
            report = json.loads(patch.read("receipts/campaign.json"))
            cpu.require(patch.testzip() is None and report["scope"]=="rooms5-od02-patch")
            patches = report["maps"]
            cpu.require(patches and set(patches)<=set(meta))
            for m,record in patches.items():
                folder = "maps/"+m+"/lighting/"
                sh = patch.read(folder+"grid.sh1")
                data = json.loads(sh)
                cpu.require(data["settings"].get("coverage")==1 and cpu.sha(sh)==record["layer"] and
                            cpu.sha(patch.read(folder+"grid.od2"))==record["sha256"] and
                            all(data["inputs"][k]==meta[m][k] for k in ("scene","bsp")))
        archives.append(coverage)
    names = names or sorted(meta)
    counts = {}
    queries = {}
    for name in names:
        with ZipFile(rift if name=="t3_rift" else base) as z:
            layer = json.loads(z.read("maps/"+name+"/lighting/grid.sh1"))
            cpu.require(all(meta[name][k]==layer["inputs"][k] for k in ("bsp","scene")))
            queries[name] = points(layer)
            if coverage:
                counts[name] = len(queries[name])//3
                queries[name] = coverage_routes.candidates(layer,queries[name],neighbors)
    cfg = settings("od2")
    cfg.update(r_lightSceneGridRecovery=int(recovery),r_lightSceneGridGuard=0,r_lightSceneGridOcclusion=1,r_lightSceneGridDetail=1,
               r_lightSceneGridHalf=1,r_lightSceneGridRect=1,r_lightSceneObjectDirectCampaign=1)
    for i in range(0,len(names),batch):
        group = names[i:i+batch]
        case = "oc"+group[0]
        with TemporaryDirectory(dir=output.resolve()) as folder:
            root = Path(folder)
            rt.run(None,root,case,map_names=group,executable_dir=binaries,basepath=assets.resolve(),
                   install=partial(install,archives=archives),overrides=cfg,
                   make_commands=partial(commands,queries=queries))
            log = read(root,case)
            (output/(case+".log")).write_text(log,encoding="utf8")
            for name in group:
                row = summarize(log,name,queries[name],meta[name])
                if name in patches:
                    startup = log.split("BEGIN_"+name+"\n")[0].rsplit("Server Initialization",1)[-1]
                    record = patches[name]
                    cpu.require(f'GridRefine ready nodes={record["extra"]} ' in startup and
                                f'{record["base"]+record["extra"]} nodes, OD02' in startup)
                if coverage:
                    row.update(coverage_routes.audit(log,name,queries[name],counts[name]))
                    print(name,"routes",row["originalSolid"],row["originalUnsupported"],row["liveAccepted"],flush=True)
                print(name,row["accepted"],row["refined"],row["step"],flush=True)
                (output/(name+".json")).write_bytes(cpu.encode(row))
    rows = [json.loads((output/(m+".json")).read_bytes()) for m in sorted(meta)
            if (output/(m+".json")).exists()]
    with (output/"campaign.csv").open("w",newline="") as stream:
        writer = csv.DictWriter(stream,fieldnames=rows[0],lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("base","rift","overlay","assets","binaries","output"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--recovery",action="store_true")
    parser.add_argument("--coverage",type=Path,help="verified ObjectDirect overlay and collision-aware routes")
    parser.add_argument("--neighbors",type=int,default=8,help="nearby candidate cells per control with --coverage")
    parser.add_argument("--batch",type=int,default=4)
    parser.add_argument("--names",nargs="+")
    run(**vars(parser.parse_args()))
