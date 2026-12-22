"""Bake one source per rooms5 map using the published OD02 binary layout."""
import argparse
import io
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image

from . import campaign_points as cp
from .campaign_points import ag, bg, cpu, digest, write
from .object_direct_adaptive import MAP_SOURCES, encode_adaptive

CAMPAIGN_LIMIT = 192 << 20


def candidates(name, scene):
    disk = scene["environment"]["directional"]
    if disk:
        cpu.require(disk["kind"] in ("moon","sun"))
        yield -1, disk["kind"], dict(scene, sources=[], environment=dict(directional=disk,dome=None))
    selected = []
    for i, source in enumerate(scene["sources"]):
        c = source["channels"]
        e = source["emitter"]
        if not (c["objects"] and c["direct"]):
            continue
        if e["kind"] == "spot" and c["shadows"]:
            power = e["peakCandela"]*(1-e["cosOuter"])
        elif e["kind"] == "rect":
            power = e["luminanceNits"]*np.prod(e["size"])
        else:
            continue
        key = source["id"]
        selected.append((key != MAP_SOURCES.get(name), e["kind"] != "spot", -power, key, i))
    for _, _, _, key, i in sorted(selected):
        yield i, key, dict(scene, sources=[scene["sources"][i]], environment=dict(directional=None,dome=None))


def arrays(folder, meta, data):
    base = np.fromfile(folder/"grid.bin", [("idx","<u4"),("sh","<f4",27)])
    offsets = np.fromfile(folder/"grid.pos", [("delta","<f4",3),("reason","<u4")])
    cpu.require(len(base)==len(offsets) and np.all(base["idx"][1:]>base["idx"][:-1]))
    xyz = np.array(np.unravel_index(base["idx"], meta["dimensions"][::-1]))[::-1].T
    p = xyz*meta["step"]+meta["origin"]+offsets["delta"]
    extra = np.array(sorted(data["nodes"],key=lambda v:v[:3]))
    return len(base), np.vstack([p,extra[:,:3]+extra[:,3:6]]), np.vstack([base["sh"],extra[:,6:33]])


def build(payload):
    name, args, manifest = payload
    start = time.perf_counter()
    folder = args.source/"maps"/name/"lighting"
    src = args.source/name
    record = json.loads((src/"full.json").read_bytes())
    cpu.require(record["layer"] == digest(folder/"grid.sh1"))
    meta = json.loads((folder/"grid.json").read_bytes())
    data = json.loads((folder/"grid.sh1").read_bytes())
    sha = data.pop("sha256")
    cpu.require(cpu.sha(cpu.encode(data))==sha and data["inputs"]["base"]==digest(folder/"grid.json"))
    for ext, tag in (("bin","array"),("pos","placement"),("rho","material")):
        cpu.require(digest(folder/("grid."+ext))==meta[tag+"Sha256"])
    raw = (args.source/"maps"/(name+".lightscene.json")).read_bytes()
    files = bg.bsp.archive_view()
    cpu.require(cpu.sha(raw)==manifest[name]["sha256"]==meta["sceneSha256"]==data["inputs"]["scene"]
                and meta["bspSha256"]==data["inputs"]["bsp"]==bg.sha(bg.bsp.read_member(files,"maps/"+name+".bsp")))
    scene = bg.load_scene(raw)
    g = bg.Geometry(bg.bsp.Bsp(name,files), np.fromfile(folder/"grid.rho","<f4").reshape(32,3).astype(float))
    from .alpha_visibility import restore
    restore(g, files, folder, data["settings"].get("alphaVisibility"))
    cpu.require(getattr(getattr(g, "masks", None), "signature", None)==data["settings"].get("alphaVisibility"))
    if "rectIntegral" in data["settings"] or meta["generator"].startswith("offline-rect-"):
        from . import rect_integral, strip_policy
        policy = strip_policy.signature(meta)
        if policy:
            cpu.require(data["settings"].get("rectIntegral") == policy)
            g.rect_correction = strip_policy.correction
        else:
            rect_integral.configure(g,meta,data)
    count, p, full = arrays(folder,meta,data)
    pairs = np.empty((len(p),2,9,3),dtype="<f4")
    for index, key, direct in candidates(name, scene):
        cookies = {}
        for s in direct["sources"]:
            cookie = s["emitter"].get("cookie")
            if cookie:
                path = cookie["path"]
                b = bg.bsp.read_member(files,path.lower())
                cookies[path] = np.asarray(Image.open(io.BytesIO(b)).convert("RGB"))/255
        for j in range(0,len(p),16384):
            batch = slice(j,j+16384)
            pairs[batch,1] = bg.illuminate(g,direct,cookies,p[batch])[:,:9]
        if np.any(pairs[:,1]):
            break
    else:
        raise ValueError("no lit OD02 source for "+name)
    # SH1 includes visibility-constrained corrections. They belong to the
    # residual, not the independently projected light.
    pairs[:,0] = full.reshape(-1,9,3)-pairs[:,1]
    error = abs(pairs.sum(1).reshape(-1,27)-full)
    cpu.require(np.isfinite(pairs).all() and np.all(error<=2e-5*(1+abs(pairs).sum(1).reshape(-1,27))))
    lit = np.flatnonzero(np.any(pairs[:,1,0],axis=1))
    ids = np.unique(np.r_[np.linspace(0,count-1,96,dtype=int),
                          np.linspace(count,len(p)-1,96,dtype=int),
                          lit[np.linspace(0,len(lit)-1,32,dtype=int)]])
    check = bg.illuminate(g,direct,cookies,p[ids])[:,:9]
    np.testing.assert_allclose(check,pairs[ids,1],rtol=2e-5,atol=1e-5)
    blob = encode_adaptive(data["inputs"]["base"],sha,key,index,count,pairs,budget=CAMPAIGN_LIMIT)
    target = args.output/name
    target.mkdir(exist_ok=False)
    write(target/"grid.od2",blob)
    report = dict(map=name, key=key, index=index, kind=key if index<0 else direct["sources"][0]["emitter"]["kind"],
                  base=count, extra=len(p)-count, lit=len(lit), audited=len(ids), closure=float(error.max()*1e-4),
                  bytes=len(blob), layer=record["layer"], sha256=digest(target/"grid.od2"),
                  seconds=round(time.perf_counter()-start,2))
    write(target/"od.json",cpu.encode(report))
    return name, key, len(lit), report["seconds"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("root","source","output"):
        parser.add_argument("--"+k,type=Path,required=True)
    parser.add_argument("--workers",type=int,default=2)
    parser.add_argument("--maps",nargs="+",required=True)
    args = parser.parse_args()
    cpu.require(Path("build").resolve() in args.output.resolve().parents and len(set(args.maps))==len(args.maps))
    cp.dispatch(build,args)
