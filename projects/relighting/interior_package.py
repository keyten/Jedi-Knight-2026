"""Assemble verified SH1, OD02, OC01 and any RX01 in a single rooms5 directory."""
import argparse
import csv
import os
import json
from pathlib import Path
from zipfile import ZipFile

from . import rect_grid
from .object_package import ag,bg,cpu,digest,verify,write


def pack(root,layers,split,occlusion,rect,output,children=False,update=None):
    cpu.require(Path("build").resolve() in output.resolve().parents)
    manifest = ag.verify(root,bg.bsp.archive_view())
    sha = digest(root/"manifest.json")
    cpu.require(len(manifest)==34 and digest(occlusion)=="73e2c87619be2270c9b8d0dc302eefed2a823364b627e1e1cb5b5bfa262dcdaa")
    output.mkdir(parents=True,exist_ok=False)
    alpha_count = 0
    table = {}
    receipts = output/"receipts"
    receipts.mkdir()
    with ZipFile(occlusion) as oc:
        geo = json.loads(oc.read("receipts/occlusion.json"))
        cpu.require(geo["manifest"]==sha and geo["maps"].keys()==manifest.keys())
        original = layers,split,rect
        for name in sorted(manifest):
            layers,split,rect = original
            if update and (update/"layers"/name/"full.json").is_file():
                # Repacking a completed pass must never mix an old split
                # or rectangle with a newly generated SH1.
                layers,split,rect = update/"layers",update/"split",update/"rect"
                prior=json.loads((original[0]/name/"full.json").read_bytes())
                cpu.require(prior["parent"]==json.loads((layers/name/"full.json").read_bytes())["parent"])
            folder = "maps/"+name+"/lighting/"
            receipt = "receipts/"+name+"/"
            (output/folder).mkdir(parents=True)
            (output/receipt).mkdir()
            row = verify(name,root,layers,split,manifest)
            layer = json.loads((layers/folder/"grid.sh1").read_bytes())
            cfg = layer["settings"]
            cpu.require(cfg["interiors"]==2)
            scene = "maps/"+name+".lightscene.json"
            os.link(layers/scene,output/scene)
            for ext in ("json","bin","rho","pos","sh1","od2"):
                rel = folder+"grid."+ext
                os.link(split/name/"grid.od2" if ext=="od2" else layers/rel,output/rel)
            if cfg.get("alphaVisibility"):
                os.link(layers/folder/"grid.alpha.json",output/folder/"grid.alpha.json")
                alpha_count += 1
            for file in ("full-base.json","full.json","od.json"):
                os.link((split if file=="od.json" else layers)/name/file,output/receipt/file)
            raw = oc.read(folder+"grid.oc1")
            g = geo["maps"][name]
            cpu.require(cpu.sha(raw)==g["sha256"] and all(layer["inputs"][k]==g[k] for k in ("bsp","scene")))
            write(output/folder/"grid.oc1",raw)
            rx = ""
            if cfg.get("half"):
                path = rect/name
                rect_grid.decode((path/"grid.rx1").read_bytes(),layer["inputs"],layer["sha256"],row["base"]+row["extra"])
                rx = digest(path/"grid.rx1")
                cpu.require(rx==json.loads((path/"rect.json").read_bytes())["sha256"])
                os.link(path/"grid.rx1",output/folder/"grid.rx1")
                os.link(path/"rect.json",output/receipt/"rect.json")
            row.update(eligible=cfg["interiorCandidates"],blocks=cfg["interiorBlocks"],
                       depth=cfg["depth"],settings=cpu.sha(cpu.encode(cfg)),occlusion=g["sha256"],rectangle=rx)
            if children:
                cpu.require(cfg["childCorners"]==5 and 0<=cfg["childBlocks"]<=cfg["childCandidates"])
                row.update(childBlocks=cfg["childBlocks"],childCandidates=cfg["childCandidates"])
            table[name]=row
            print(name,row["blocks"],row["extra"],flush=True)
        write(receipts/"campaign.json",cpu.encode(dict(scope="rooms5-children-v1" if children else "rooms5-interiors-v1",manifest=sha,maps=table)))
        with (receipts/"campaign.csv").open("x",newline="") as f:
            writer = csv.DictWriter(f,fieldnames=list(row),lineterminator="\n")
            writer.writeheader()
            writer.writerows(table.values())
        write(output/"manifest.json",(root/"manifest.json").read_bytes())
        write(receipts/"occlusion.json",oc.read("receipts/occlusion.json"))
    files = sorted(p for p in output.rglob("*") if p.is_file())
    cpu.require(len(files)==11*34+4+2+alpha_count)
    hashes = "".join(f"{digest(p)}  {p.relative_to(output).as_posix()}\n" for p in files)
    write(output/"SHA256SUMS",hashes.encode())
    print(sum(p.stat().st_size for p in files),digest(output/"SHA256SUMS"))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("root","layers","split","occlusion","rect","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--children",action="store_true")
    parser.add_argument("--update",type=Path,help="complete replacement layers, split and rect subtrees for rebuilt maps")
    pack(**vars(parser.parse_args()))
