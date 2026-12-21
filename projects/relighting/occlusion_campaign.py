"""Build an OC01-only overlay for the verified rooms campaign."""
import argparse
import json
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

from .grid_occlusion import ag, bg, cpu, generate


def check(overlay,fixture):
    total = hits = 0
    with ZipFile(overlay) as archive, TemporaryDirectory(dir="build") as temp:
        rows = json.loads(archive.read("receipts/occlusion.json"))["maps"]
        cpu.require(len(rows)==34)
        path = Path(temp)/"grid.oc1"
        for name,row in sorted(rows.items()):
            data = archive.read("maps/"+name+"/lighting/grid.oc1")
            cpu.require(cpu.sha(data)==row["sha256"])
            path.write_bytes(data)
            result = subprocess.check_output([fixture,"--occlusion",path,row["bsp"]],text=True)
            tested,blocked = map(int,result.split())
            print(name,tested,blocked,flush=True)
            total += tested
            hits += blocked
    print("checked",total,hits)


def build(root,output):
    cpu.require(Path("build").resolve() in output.resolve().parents)
    files = bg.bsp.archive_view()
    manifest = ag.verify(root,files)
    cpu.require(len(manifest)==34)
    output.parent.mkdir(parents=True,exist_ok=True)
    rows = {}
    with ZipFile(output,"x") as archive:
        for name in sorted(manifest):
            start = perf_counter()
            data = generate(files,name)
            key = "maps/"+name+"/lighting/grid.oc1"
            archive.writestr(ZipInfo(key),data,compress_type=ZIP_DEFLATED)
            rows[name] = dict(bsp=data[68:132].decode(),bytes=len(data),triangles=(len(data)-132)//36,
                              sha256=cpu.sha(data),scene=manifest[name]["sha256"])
            print(name,len(data),round(perf_counter()-start,2),flush=True)
        receipt = dict(manifest=cpu.sha((root/"manifest.json").read_bytes()),maps=rows)
        archive.writestr(ZipInfo("receipts/occlusion.json"),cpu.encode(receipt))
    with ZipFile(output) as archive:
        cpu.require(archive.testzip() is None)
    print("OC01",len(rows),sum(v["bytes"] for v in rows.values()),output.stat().st_size,cpu.sha(output.read_bytes()))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--check-only",type=Path,metavar="FIXTURE")
    args = parser.parse_args()
    if args.check_only:
        check(args.output,args.check_only)
    else:
        build(args.root,args.output)
