"""Rebuild rooms5 campaign pilot layers on SHA-matched bases and verify full-disk data."""
import argparse
import concurrent.futures
import csv
import json
from pathlib import Path
import shutil
import subprocess
import time
import zipfile

import numpy as np

from projects.relighting import campaign_bake as cb
from projects.relighting.campaign_points import ag, cpu, digest, write
from .sun_report import dense_disk


def refresh(payload):
    name, args, manifest = payload
    start = time.perf_counter()
    previous = args.archive/name
    old = cb.checked(previous, manifest)
    dest = args.output/name
    dest.mkdir(exist_ok=True)
    params = dict(source=digest(previous/"bake.json"), code=digest(Path(__file__)))
    if (dest/"bake.json").exists():
        cb.checked(dest, manifest, params)
        return name, "verified"
    files = ag.bg.bsp.archive_view()
    folder = args.output/"maps"/name/"lighting"
    folder.mkdir(parents=True, exist_ok=True)
    src = args.archive/"maps"/name/"lighting"
    for f in ("points.npz","points.json"):
        shutil.copyfile(previous/f, dest/f)
    for f in old["files"]:
        if f != "grid.sh1":
            shutil.copyfile(src/f, folder/f)
    scene_file = name+".lightscene.json"
    shutil.copyfile(args.root/"maps"/scene_file, args.output/"maps"/scene_file)
    settings, stats = None, []
    if old["settings"]:
        scene = ag.Scene(name, args.root, args.output/"maps", files, None, manifest)
        cfg = json.loads((src/"grid.sh1").read_bytes())["settings"]
        cfg.update(neighborhoods=ag.PILOTS.get(name, []), sunEdges=True)
        settings = cpu.sha(cpu.encode(cfg))
        _, stats = ag.build(scene, folder/"grid.sh1", cfg)
    receipt = dict(old, parameters=params,
                   stats=stats, settings=settings, files={k:digest(folder/k) for k in old["files"]},
                   seconds=time.perf_counter()-start)
    write(dest/"bake.json", cpu.encode(receipt))
    return name, "rebuilt", receipt["seconds"]


def verify(payload):
    name, args, manifest = payload
    dest = args.output/name
    meta = cb.checked(dest, manifest)
    folder = args.output/"maps"/name/"lighting"
    info = json.loads((args.output/"maps"/(name+".lightscene.json")).read_bytes())
    bsp, scene_sha = info["bspSha256"], manifest[name]["sha256"]
    if digest(args.output/"maps"/(name+".lightscene.json")) != scene_sha:
        raise ValueError(name+" scene")
    layout, nodes, identity = cpu.base(folder, bsp, scene_sha)
    row = dict(map=name, bsp=bsp, scene=scene_sha, base=identity["base"], baseNodes=len(nodes),
               seconds=round(meta["seconds"],2), axes=" ".join(map(str,layout[1])), status="base")
    if not meta["settings"]:
        if not (layout[1]%64).any() or (folder/"grid.sh1").exists():
            raise ValueError(name+" unexpected fallback")
        return row
    path = folder/"grid.sh1"
    layer = cpu.load(path,identity,layout,nodes,meta["settings"])
    if layer is None:
        raise ValueError(name+" SHA or layer")
    data = json.loads(path.read_bytes())
    row.update(status="no disk" if not info["environment"]["directional"] else "no fine core",
               nodes=len(data["nodes"]), bytes=path.stat().st_size, settings=meta["settings"], layer=digest(path))
    if not info["environment"]["directional"] or not data["levels"][-1][1]:
        return row
    edge = data["edge"]
    if len(edge["cone"]) != 9:
        raise ValueError(name+" missing cone")
    s = ag.Scene(name,args.root,args.output/"maps",ag.bg.bsp.archive_view(),None,manifest)
    keys = np.repeat([c[:3] for c in edge["cells"]],4,axis=0)
    xyz = (keys+np.random.default_rng(2026).uniform(.01,7.99,keys.shape)).astype("f").astype(float)
    masks = s.disk(xyz) @ [1,2,4,8]
    cases = dest/"coverage.txt"
    with cases.open("w") as f:
        print(bsp, scene_sha, len(nodes), len(keys), file=f)
        for axis in zip(*layout):
            print(*axis, file=f)
        for start in range(0,len(keys),64):
            coverage,_ = dense_disk(s,xyz[start:start+64],4096)
            for i,v in enumerate(coverage,start):
                print(*keys[i], *xyz[i], masks[i], v, file=f)
    result = subprocess.run([str(args.fixture),str(folder),str(cases),"area"], capture_output=True,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),timeout=120)
    write(dest/"native.txt",result.stdout)
    result.check_returncode()
    outputs = np.loadtxt(dest/"native.txt")
    np.testing.assert_array_equal(outputs[:,0], np.arange(len(keys)))
    error = abs(outputs[:,1]-outputs[:,2])
    row.update(status="area", cells=len(edge["cells"]), triangles=len(edge["triangles"]),
               checks=len(keys), partial=int(((outputs[:,1]>.00001)&(outputs[:,1]<.99999)).sum()),
               p95=round(float(np.percentile(error,95)),8), maximum=round(float(error.max()),8))
    return row


def main(args):
    files = ag.bg.bsp.archive_view()
    manifest = ag.verify(args.root,files)
    original = ag.verify(args.rooms4,files)
    if manifest.keys()!=original.keys() or len(manifest)!=34:
        raise ValueError("expected all 34 maps")
    args.output.mkdir(exist_ok=True,parents=True)
    names = sorted(manifest)
    if args.stage=="refresh":
        names = [n for n in names if original[n]["sha256"]==manifest[n]["sha256"]]
    worker = refresh if args.stage=="refresh" else verify
    with concurrent.futures.ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(worker,[(n,args,manifest) for n in names]))
    if worker is refresh:
        print(rows)
        return
    report = args.output/"layers.csv"
    with report.open("w",newline="") as f:
        csvout = csv.DictWriter(f, sorted(set().union(*(r.keys() for r in rows))),lineterminator="\n")
        csvout.writeheader()
        csvout.writerows(rows)
    allowed = set()
    for row in rows:
        name = row["map"]
        allowed.add(args.output/"maps"/(name+".lightscene.json"))
        extensions = ["bin", "json", "rho", "pos"]
        if row["status"] != "base":
            extensions.append("sh1")
        allowed.update(args.output/"maps"/name/"lighting"/("grid."+ext) for ext in extensions)
    with zipfile.ZipFile(args.output/"rooms5-pilots.zip","x") as archive:
        for path in [report]+sorted(allowed):
            item = zipfile.ZipInfo(path.relative_to(args.output).as_posix())
            archive.writestr(item,path.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(args.output/"rooms5-pilots.zip") as archive:
        if archive.testzip():
            raise ValueError("corrupt package")
    print(digest(args.output/"rooms5-pilots.zip"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["refresh","verify"])
    for key in ("rooms4","root","archive","output"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--fixture",type=Path,default=Path("build/msvc/Release/rend2_grid_fixture.exe"))
    parser.add_argument("--workers",type=int,default=2)
    main(parser.parse_args())
