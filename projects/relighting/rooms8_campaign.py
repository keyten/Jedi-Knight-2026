"""Build the game-compatible physical SH1 and OD02 after the full_grid survey.
Run from the checkout with OMP_NUM_THREADS=OPENBLAS_NUM_THREADS=1.
Only the isolated sh8 build is written. Never install into the game."""
import argparse
import hashlib
import os
from unittest.mock import patch
import traceback
import csv
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
import time
import zipfile
from tempfile import TemporaryDirectory

from . import physical_grid, detail_grid, object_campaign, object_package
from .campaign_points import ag, bg, cpu, digest, write

WORK = Path("build/relighting/sh8")
BASE = WORK/"release"
ROOT = WORK/"input"
OLD = Path.home()/".codex/worktrees/sh-peaks/OpenJK-rend2/build/patch"
FOOTPRINT = {r["map"]:r["footprint"] for r in csv.DictReader(Path("docs/grid-motion/physical-layers.csv").open())}
DETAIL = {r["map"] for r in csv.DictReader(Path("docs/grid-motion/detail-maps.csv").open())}


def stages(name):
    yield "physical", physical_grid, {}
    if name == "t1_fatal":
        yield "contrast", physical_grid, {"contrast":4}
    if name == "yavin1":
        yield "coverage", detail_grid, {"coverage":True}
    if name in ("academy6","t3_stamp","yavin1"):
        yield "interior", detail_grid, {"interiors":5 if name=="t3_stamp" else 2}
    if name in DETAIL:
        yield "detail", detail_grid, {}
    if name == "t2_dpred":
        yield "extended", detail_grid, {"extend":True}
    if name == "t3_rift":
        yield "half", detail_grid, {"half":True}
        yield "quarter", detail_grid, {"half":True}


def bake(name, manifest, fixture):
    source = WORK/"full"
    original = physical_grid.bake
    def include_verified(scene, levels, path, *, expanded):
        cpu.require(not expanded)
        old = OLD/"maps"/name/"lighting/grid.sh1"
        cpu.require(digest(old)==FOOTPRINT[name])
        prior = json.loads(old.read_bytes())
        cpu.require(prior["inputs"]["bsp"]==scene.identity["bsp"])
        cpu.require([v[0] for v in prior["levels"]]==[64,32,16,8])
        combined = [[h, sorted(set(map(tuple,a))|set(map(tuple,b)))]
                    for (h,a),(_,b) in zip(levels,prior["levels"])]
        write(BASE/"physical"/name/"coverage.json",cpu.encode(dict(previous=FOOTPRINT[name],levels=combined)))
        return original(scene,combined,path,expanded=False)
    for label, module, flags in stages(name):
        output = BASE/label
        output.mkdir(exist_ok=True)
        args = SimpleNamespace(root=ROOT, source=source, output=output, fixture=fixture,
                              **dict(dict(contrast=0,extend=False,half=False,coverage=False), **flags))
        receipt = output/name/"full.json"
        if not receipt.exists():
            print(time.ctime(), name, label, flush=True)
            with patch.object(shutil,"copyfile",os.link), patch.object(physical_grid,"bake",include_verified):
                module.build((name,args,manifest))
        rec = json.loads(receipt.read_bytes())
        src = source/"maps"/name/"lighting"
        cpu.require(rec.get("parent",rec["footprint"])==digest(src/"grid.sh1"))
        cpu.require(rec["layer"]==digest(output/"maps"/name/"lighting/grid.sh1"))
        source = output
    split = BASE/"split"
    split.mkdir(exist_ok=True)
    if not (split/name/"od.json").exists():
        args = SimpleNamespace(root=ROOT, source=source, output=split)
        print(object_campaign.build((name,args,manifest)),flush=True)
    row = object_package.verify(name,ROOT,source,split,manifest)
    write(split/name/"verified.json",cpu.encode(dict(row,stage=source.name)))
    print(time.ctime(),"VERIFIED",name,flush=True)


def package(manifest):
    rows = []
    target = BASE/"rooms8-tube11-sh.zip"
    with zipfile.ZipFile(WORK/"oc01.zip") as oc, zipfile.ZipFile(target.with_suffix(".partial"),"w",zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        proof = json.loads(oc.read("receipts/occlusion.json"))
        cpu.require(proof["manifest"]==digest(ROOT/"manifest.json"))
        z.writestr("receipts/occlusion.json",oc.read("receipts/occlusion.json"))
        z.write(ROOT/"manifest.json","manifest.json")
        for name in sorted(manifest):
            split = BASE/"split"/name
            row = json.loads((split/"verified.json").read_bytes())
            source = BASE/row["stage"]
            cpu.require(row["stage"]==list(stages(name))[-1][0])

            scene = "maps/"+name+".lightscene.json"
            z.write(source/scene,scene)
            rel = "maps/"+name+"/lighting/"
            for ext in ("json","bin","rho","pos","sh1"):
                z.write(source/(rel+"grid."+ext),rel+"grid."+ext)
            # An intermediate OD02 may have been pruned after final interiors delivery.
            with TemporaryDirectory(dir=BASE) as tmp:
                layer = split/"grid.od2"
                if not layer.exists():
                    args = SimpleNamespace(root=ROOT, source=source, output=Path(tmp))
                    object_campaign.build((name,args,manifest))
                    layer = Path(tmp)/name/"grid.od2"
                    cpu.require(digest(layer)==row["sha256"])
                    shutil.copyfile(split/"od.json",layer.with_name("od.json"))
                check = object_package.verify(name,ROOT,source,layer.parent.parent,manifest)
                cpu.require(row==dict(check,stage=source.name))
                z.write(layer,rel+"grid.od2")
            key = rel+"grid.oc1"
            data = oc.read(key)
            info = proof["maps"][name]
            cpu.require(info["sha256"]==cpu.sha(data) and info["scene"]==manifest[name]["sha256"]
                        and info["bsp"]==json.loads((source/scene).read_bytes())["bspSha256"])
            z.writestr(key,data)
            for key in ("full-base.json","full.json","od.json"):
                z.write((split if key=="od.json" else source/name)/key,"receipts/"+name+"/"+key)
            if "tubeTransport" in manifest[name]:
                f = source/(rel+"grid.transport.json")
                cpu.require(json.loads(f.read_bytes())==dict(base=digest(source/(rel+"grid.json")),transport=manifest[name]["tubeTransport"]))
                z.write(f,"receipts/"+name+"/grid.transport.json")
            z.write(BASE/"physical"/name/"coverage.json","receipts/"+name+"/coverage.json")
            rows.append(row)
        with (BASE/"campaign.csv").open("w",newline="") as f:
            w = csv.DictWriter(f,fieldnames=sorted(set().union(*(r.keys() for r in rows))))
            w.writeheader()
            w.writerows(rows)
        z.write(BASE/"campaign.csv","receipts/campaign.csv")
    with zipfile.ZipFile(target.with_suffix(".partial")) as z:
        cpu.require(len(rows)==34 and len(z.namelist())==len(set(z.namelist())) and not z.testzip())
    target.with_suffix(".partial").replace(target)
    with target.open("rb") as f:
        print(target,target.stat().st_size,hashlib.file_digest(f,"sha256").hexdigest(),flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fixture",type=Path,required=True)
    p.add_argument("--preview-archive",action="store_true",help="also package the intermediate layers before interiors")
    p.add_argument("--watch",action="store_true")
    p.add_argument("--maps",nargs="+")
    p.add_argument("--workers",type=int,default=2)
    args = p.parse_args()
    BASE.mkdir(exist_ok=True)
    manifest = ag.verify(ROOT,bg.bsp.archive_view())
    cpu.require(len(manifest)==34 and args.fixture.is_file())
    pending = set(args.maps or manifest)
    cpu.require(pending<=manifest.keys())
    from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
    failures=[]
    with ProcessPoolExecutor(args.workers) as pool:
        running={}
        while pending or running:
            ready=sorted((n for n in pending if (WORK/"full"/n/"full.json").is_file()),
                         key=lambda n:(n not in ("hoth2","t3_hevil","t1_fatal","t3_stamp"),n))
            for name in ready:
                if len(running)>=args.workers: break
                if not (BASE/"split"/name/"verified.json").is_file():
                    cpu.require(shutil.disk_usage(BASE).free > 1<<30)
                    running[pool.submit(bake,name,manifest,args.fixture)]=name
                pending.remove(name)
            if running:
                for task in wait(running,timeout=25,return_when=FIRST_COMPLETED).done:
                    name=running.pop(task)
                    try: task.result()
                    except Exception:
                        traceback.print_exc()
                        failures.append(name)
                        print("FAILED",name,flush=True)
            elif pending:
                if not args.watch: raise ValueError(sorted(pending))
                time.sleep(25)
    if failures: raise ValueError(failures)
    if not args.maps and args.watch:
        while not (WORK/"full/campaign.json").exists(): time.sleep(30)
    if not args.maps and args.preview_archive:
        package(manifest)


if __name__=="__main__":
    main()
