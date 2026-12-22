"""Bake an optional RX01 local rectangle split from a verified SH1 layer."""
import argparse
import json
from pathlib import Path
import struct
import time

import numpy as np

from .campaign_points import ag, bg, cpu, digest, write
from .object_campaign import arrays

ROW = np.dtype([("index","<u4"),("sh","<f4",27)])


def distance(e,p):
    n,r = np.array(e["direction"]),np.array(e["right"])
    u = np.cross(n,r)
    w,h = np.array(e["size"])/2
    v = p-e["center"]
    return np.linalg.norm(v-np.clip(v@r,-w,w)[...,None]*r-np.clip(v@u,-h,h)[...,None]*u,axis=-1)


def choose(sources, points):
    scores = []
    for i,s in enumerate(sources):
        e,c = s["emitter"],s["channels"]
        if e["kind"]!="rect" or not (c["objects"] and c["direct"]):
            continue
        count = int((distance(e,points)<8).sum())
        if count:
            scores.append((-count*e["luminanceNits"],s["id"],i))
    if not scores:
        raise ValueError("no active nearby rectangle")
    return min(scores)[2]


def direct(scene,source,p):
    isolated = dict(scene.scene,sources=[source],environment=dict(directional=None,dome=None))
    return bg.illuminate(scene.g,isolated,{},p)[:,:9].reshape(-1,27)


def triangles(tri,e):
    n,r = np.array(e["direction"]),np.array(e["right"])
    u = np.cross(n,r)
    extent = abs(r)*e["size"][0]/2+abs(u)*e["size"][1]/2+8.01
    return tri[np.all((tri.max(1)>=e["center"]-extent)&(tri.min(1)<=e["center"]+extent),axis=1)]


def encode(meta,tri,rows):
    raw = cpu.encode(meta)
    payload = struct.pack("<I",len(raw))+raw+tri.astype("<f4").tobytes()+rows.tobytes()
    cpu.require(0<len(raw)<=8192 and len(tri)<=512 and len(payload)+68<=16<<20)
    return b"RX01"+cpu.sha(payload).encode()+payload


def decode(blob,identity,layer,count):
    cpu.require(blob[:4]==b"RX01" and 72<=len(blob)<=16<<20 and blob[4:68]==cpu.sha(blob[68:]).encode())
    size, = struct.unpack_from("<I",blob,68)
    cpu.require(0<size<=8192 and 72+size<=len(blob))
    m = json.loads(blob[72:72+size])
    cpu.require(m["inputs"]==identity and m["layer"]==layer and m["count"]==count and
                0<=m["triangles"]<=512 and 0<m["rows"]<=count)
    offset = 72+size+36*m["triangles"]
    cpu.require(len(blob)==offset+ROW.itemsize*m["rows"])
    tri = np.frombuffer(blob,"<f4",offset=72+size,count=9*m["triangles"]).reshape(-1,3,3)
    rows = np.frombuffer(blob,ROW,offset=offset)
    ids = rows["index"]
    cpu.require((ids[1:]>ids[:-1]).all() and ids[-1]<count and
                (abs(tri)<=16777216).all() and (abs(rows["sh"])<=1e10).all())
    return m,tri,rows


def build(args):
    start = time.perf_counter()
    cpu.require(Path("build").resolve() in args.output.resolve().parents)
    fs = bg.bsp.archive_view()
    manifest = ag.verify(args.root,fs)
    name = args.map
    cpu.require(len(manifest)==34 and name in manifest)
    maps = args.source/"maps"
    scene = ag.Scene(name,args.root,maps,fs,None,manifest)
    write_layer(scene, name, args.source, args.output, start)


def write_layer(scene, name, root, output, start=None):
    if start is None:
        start = time.perf_counter()
    folder = root/'maps'/name/'lighting'
    path = folder/"grid.sh1"
    data = json.loads(path.read_bytes())
    sha = data.pop("sha256")
    receipt = json.loads((root/name/"full.json").read_bytes())
    cpu.require(sha==cpu.sha(cpu.encode(data)) and digest(path)==receipt["layer"] and
                data["inputs"]==scene.identity and data["settings"]["half"]==1)
    cpu.require(data["settings"].get("alphaVisibility")==scene.alpha_hash)
    target = output/name
    target.mkdir(parents=True)
    emit(scene, folder, data, sha, target, start)


def emit(scene, folder, data, sha, target, start):
    from .strip_policy import SIGNATURE
    if getattr(scene, "strip_signature", None) or data["settings"].get("rectIntegral") == SIGNATURE:
        cpu.require(getattr(scene, "strip_signature", None) == data["settings"].get("rectIntegral"))
    points = np.array(data["levels"][7][1])+.25
    i = choose(scene.scene["sources"],points)
    source = scene.scene["sources"][i]
    e = source["emitter"]
    if getattr(scene, "strip_signature", None):
        # RX01 evaluates area4 at runtime. Its selected lamp must use that rule.
        from .strip_policy import RULE
        cpu.require(max(e["size"]) <= RULE["aspectGreaterThan"]*min(e["size"]))
    _,p,_ = arrays(folder,json.loads((folder/"grid.json").read_bytes()),data)
    # Only the direct, occluded SH contribution. Bounce stays in the residual.
    ids = np.flatnonzero(distance(e,p)<12)
    values = direct(scene,source,p[ids]).astype("<f4")
    keep = values.any(1)
    rows = np.empty(keep.sum(),ROW)
    rows["index"],rows["sh"] = ids[keep],values[keep]
    tri = triangles(scene.g.tri,e)
    meta = dict(inputs=scene.identity,layer=sha,index=i,key=source["id"],count=len(p),
                rows=len(rows),triangles=len(tri),params=[*e["center"],*e["direction"],*e["right"],
                *source["colorY1"],*e["size"],e["luminanceNits"],source["rangeWorld"]])
    blob = encode(meta,tri,rows)
    decode(blob,scene.identity,sha,len(p))
    write(target/"grid.rx1",blob)
    if not start:
        return
    meta.update(sha256=cpu.sha(blob),bytes=len(blob),seconds=round(time.perf_counter()-start,2))
    write(target/"rect.json",cpu.encode(meta))
    print(meta)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root","source","output"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--map",required=True)
    build(parser.parse_args())
