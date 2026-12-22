"""Verify all 34 SH1/OD02 bindings and create a single complete handoff."""
import argparse
import csv
import json
from pathlib import Path
import struct
import zipfile

import numpy as np

from .campaign_points import ag, bg, cpu, digest, write
from .object_campaign import arrays, candidates, CAMPAIGN_LIMIT
from .motion_repair import peaks


def verify(name, root, layers, split, manifest):
    folder = layers/"maps"/name/"lighting"
    dest = layers/name
    record = json.loads((dest/"full.json").read_bytes())
    base = json.loads((dest/"full-base.json").read_bytes())
    od = split/name
    receipt = json.loads((od/"od.json").read_bytes())
    source = layers/"maps"/(name+".lightscene.json")
    cpu.require(base["identity"]["scope"]=="full-v2" and record["map"]==receipt["map"]==name
                and digest(dest/"full-base.json")==record["source"]
                and digest(source)==manifest[name]["sha256"]==base["inputs"]["scene"])
    for ext in ("json","bin","pos","rho"):
        cpu.require(digest(folder/("grid."+ext))==base["files"][ext])
    path = folder/"grid.sh1"
    cpu.require(digest(path)==record["layer"]==receipt["layer"])
    data = json.loads(path.read_bytes())
    ag.verify_alpha(folder,base,data)
    sha = data.pop("sha256")
    cpu.require(data["inputs"]==base["inputs"] and cpu.sha(cpu.encode(data))==sha
                and cpu.sha(cpu.encode(data["settings"]))==record["settings"])
    meta = json.loads((folder/"grid.json").read_bytes())
    count, _, full = arrays(folder,meta,data)
    blob = (od/"grid.od2").read_bytes()
    cpu.require(len(blob)==272+216*len(full)<=CAMPAIGN_LIMIT and digest(od/"grid.od2")==receipt["sha256"])
    cpu.require(blob[:132]==b"OD02"+data["inputs"]["base"].encode()+sha.encode()
                and blob[132:196]==cpu.sha(memoryview(blob)[196:]).encode())
    index, n, m = struct.unpack_from("<iII",blob,196)
    cpu.require((index,receipt["key"]) in {(i,k) for i,k,_ in candidates(name,bg.load_scene(source.read_bytes()))}
                and index==receipt["index"] and count==n and len(full)==n+m
                and blob[208:272]==cpu.sha(receipt["key"].encode()).encode())
    pairs = np.frombuffer(blob,"<f4",offset=272).reshape(-1,2,27)
    for j in range(0,len(full),16384):
        part = pairs[j:j+16384]
        cpu.require(np.all(np.abs(part)<=1e10) and np.all(
            abs(part.sum(1)-full[j:j+len(part)])<=2e-5*(1+abs(part).sum(1))))
    if record["scope"] in ("physical-v1","detail-v1"):
        if record["scope"]=="detail-v1":
            depths = (8,9) if data["settings"].get("half")==1 else (5,6,7) if data["settings"].get("interiors") in (1,2) else (7,)
            cpu.require(len(data["levels"]) in depths and data["settings"]["detail"]==1 and
                        data["settings"]["depth"]==len(data["levels"]) and
                        record["detail"]==[len(c) for h,c in data["levels"][4:]])
        cpu.require(data["settings"]["physical"] == 1 and "motion" not in data["settings"]
                    and record["nodes"] == m and record["native"]["checked"] > 0
                    and record["cells"] == len(data["levels"][3][1]) >= record["original"])
        return dict(**receipt, shBytes=path.stat().st_size, native=record["native"]["checked"],
                    cores=record["cells"], previousCores=record["original"],
                    bakeSeconds=record["seconds"], footprint=record["footprint"])
    d = np.load(dest/"validation.npz")
    mask = np.isfinite(d["original"][:,0]+d["before"][:,0])
    before, after, original = [d[k][mask,0] for k in ("before","after","original")]
    cpu.require(np.isfinite(after).all() and np.all(after<=np.minimum(original,before)+1e-6))
    p = np.load(dest/"probes.npz")
    final = np.load(dest/"result.npz")["final"]
    dc = final[:,0]-p["truth"][:,0]
    cpu.require(not peaks(p["labels"],dc).any() and not (abs(dc)>abs(p["base"][:,0]-p["truth"][:,0])+1e-6).any()
                and not (np.isfinite(p["new"][:,0]) & ~np.isfinite(dc)).any())
    test = d["testAfter"][:,0]-d["testBefore"][:,0]
    if "blind" in d.files:
        valid = np.isfinite(d["testBefore"][:,0])
        cpu.require(np.array_equal(valid,np.isfinite(d["testAfter"][:,0])) and
                    np.all(test[valid]<=1e-6))
        cpu.require(np.array_equal(np.isfinite(d["before"][:,0]),np.isfinite(d["after"][:,0])) and
                    not (d["after"][:,0]>d["before"][:,0]+1e-6).any())
    return dict(**receipt, calibrated=int(mask.sum()), fixed=int((before>original+1e-6).sum()),
                changed=record["calibration"]["changed"], shBytes=path.stat().st_size,
                test=int(np.isfinite(test).sum()), better=int((test < -1e-6).sum()),
                worse=int((test > 1e-6).sum()), native=record["native"]["checked"])


def package(root,layers,split,output,previous=None,map_name=None,patch_maps=None):
    source, pairs = layers, split
    manifest = ag.verify(root,bg.bsp.archive_view())
    cpu.require(len(manifest)==34 and Path("build").resolve() in output.resolve().parents)
    cpu.require(not (map_name and patch_maps))
    names = sorted(set(patch_maps)) if patch_maps else sorted(manifest) if map_name is None else [map_name]
    if patch_maps:
        map_name = "interiors"
    cpu.require(set(names).issubset(manifest))
    output.mkdir(exist_ok=False,parents=True)
    alpha_count = 0
    table = []
    with zipfile.ZipFile(output/"data.partial","x",compression=zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        for name in names:
            layers,split = source,pairs
            if previous and not (layers/name).exists() and not (split/name).exists():
                layers,split = previous/"physical",previous/"split"
            row = verify(name,root,layers,split,manifest)
            table.append(row)
            print(name,row["kind"],row["bytes"],flush=True)
            scene = "maps/"+name+".lightscene.json"
            z.write(layers/scene,scene)
            for ext in ("json","bin","rho","pos","sh1","od2"):
                rel = "maps/"+name+"/lighting/grid."+ext
                z.write(split/name/"grid.od2" if ext=="od2" else layers/rel,rel)
            proof = "maps/"+name+"/lighting/grid.alpha.json"
            if (layers/proof).is_file():
                z.write(layers/proof,proof)
                alpha_count += 1
            for file in ("full-base.json","full.json","od.json"):
                z.write((split if file=="od.json" else layers)/name/file,"receipts/"+name+"/"+file)
        with (output/"campaign.csv").open("w",newline="") as f:
            writer = csv.DictWriter(f,fieldnames=list(table[0]))
            writer.writeheader()
            writer.writerows(table)
        write(output/"campaign.json",cpu.encode(dict(scope="rooms5-od02" if map_name is None else "rooms5-od02-patch",manifest=digest(root/"manifest.json"),
                                                     maps={r["map"]:r for r in table})))
        z.write(root/"manifest.json","manifest.json")
        z.write(output/"campaign.json","receipts/campaign.json")
        z.write(output/"campaign.csv","receipts/campaign.csv")
    with zipfile.ZipFile(output/"data.partial") as z:
        cpu.require(len(z.namelist())==10*len(names)+3+alpha_count and z.testzip() is None)
    target = output/("rooms5-object-direct.zip" if map_name is None else map_name+"-object-direct.zip")
    (output/"data.partial").replace(target)
    print(target,target.stat().st_size,digest(target))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("root","layers","split","output"):
        parser.add_argument(k,type=Path)
    parser.add_argument("--previous",type=Path,help="verified physical campaign for unchanged maps")
    parser.add_argument("--map-name",help="pack only the selected map as a verified overlay")
    parser.add_argument("--patch-maps",nargs="+",help="pack a verified subset in a single overlay")
    package(**vars(parser.parse_args()))
