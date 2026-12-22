"""Check support classification and old refinement candidate reach across SH8."""
import argparse
import csv
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from .campaign_points import ag, bg, cpu, digest
from .sh8_support_pilot import verify_archive


def inspect(package, checkpoint, name, files):
    source = checkpoint / f"{name}.npz"
    check = json.loads(source.with_suffix(".json").read_bytes())
    field = np.load(source)
    near = np.load(checkpoint / "near" / source.name)
    layer = package.read(f"maps/{name}/lighting/grid.sh1")
    bsp = bg.bsp.read_member(files, f"maps/{name}.bsp")
    meta = json.loads(package.read(f"maps/{name}/lighting/grid.json"))
    cpu.require(cpu.sha(bsp)==check["scene"]["bsp"] and cpu.sha(layer)==check["layer"]
                and str(near["data"])==check["data"]==digest(source))
    origin, step, dims = [np.asarray(meta[k]) for k in ("origin", "step", "dimensions")]
    points = field["p"][near["clear"]]
    status = field["status"][near["clear"]]
    x = (points-origin)/step
    inside = ((x>=0) & (x<=dims-1)).all(axis=1)
    np.testing.assert_array_equal(status=="outside", ~inside)
    lumps = bg.bsp.bsp_lumps(bsp)
    styles = np.frombuffer(lumps[15], "u1").reshape(-1,30)[np.frombuffer(lumps[17], "<u2"),24:28]
    cell = np.minimum(x[inside].astype(int), dims-2)
    weights = np.prod(np.where(cpu.CORNERS, (x[inside]-cell)[:,None,:], 1-(x[inside]-cell)[:,None,:]), axis=-1)
    corners = cell[:,None,:]+cpu.CORNERS
    index = np.ravel_multi_index(corners[...,::-1].transpose(2,0,1), dims[::-1])
    gathered = styles[index]
    style = ((gathered[...,0] != 255) & (gathered != [0,255,255,255]).any(axis=-1) & (weights>0)).any(axis=1)
    np.testing.assert_array_equal(style, status[inside]=="style")
    missing = points[status=="support"]
    row = dict(map=name, clear=len(points), accepted=int((status=="ok").sum()),
               support=len(missing), style=int(style.sum()), outside=int((~inside).sum()))
    levels = dict(json.loads(layer)["levels"])
    for h in (8,4):
        core = set(map(tuple, levels.get(h, [])))
        ring = {tuple(q+h*d) for q in map(np.asarray,core) for d in cpu.RING}
        keys = [tuple(q) for q in origin+h*np.minimum((missing-origin)//h, step*(dims-1)//h-1)]
        row[f"core{h}"] = sum(k in core for k in keys)
        row[f"coreHalo{h}"] = sum(k in ring for k in keys)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("archive","checkpoint","output"):
        parser.add_argument("--"+key, type=Path, required=True)
    args = parser.parse_args()
    verify_archive(args.archive)
    files = ag.bg.bsp.archive_view()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with ZipFile(args.archive) as package, args.output.open("x",newline="") as out:
        manifest = json.loads(package.read("manifest.json"))
        cpu.require(len(manifest)==34)
        writer = None
        for name in sorted(manifest):
            row = inspect(package,args.checkpoint,name,files)
            if writer is None:
                writer = csv.DictWriter(out,fieldnames=row)
                writer.writeheader()
            writer.writerow(row)
            out.flush()
            print(row,flush=True)


if __name__=="__main__":
    main()
