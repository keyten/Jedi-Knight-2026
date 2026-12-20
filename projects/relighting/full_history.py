"""Explain unavailable 08C positions from the original, hash-checked chunks."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from .campaign_points import bg, digest, cpu, ag


def classify(root, archive):
    files = bg.bsp.archive_view()
    manifest = ag.verify(root,files)
    records = {}
    for name in sorted(manifest):
        folder = archive/name
        meta = json.loads((folder/"audit.json").read_bytes())
        grid = archive/"maps"/name/"lighting"
        scene = (archive/"maps"/(name+".lightscene.json"))
        cpu.require(digest(scene)==manifest[name]["sha256"])
        for k,v in meta["identity"]["files"].items():
            cpu.require(digest(grid/k)==v)
        raw = bg.bsp.read_member(files,"maps/"+name+".bsp")
        layout, nodes, _ = cpu.base(grid,bg.sha(raw),digest(scene))
        origin, step, dims = layout
        lumps = bg.bsp.bsp_lumps(raw)
        style = np.frombuffer(lumps[15],"u1").reshape(-1,30)[np.frombuffer(lumps[17],"<u2"),24:28]
        style = np.where(style[:,0]==255,0,np.where((style==[0,255,255,255]).all(1),1,-1))
        present = np.zeros(len(style),bool)
        present[np.fromfile(grid/"grid.bin",dtype=[("id","<u4"),("sh","<f4",27)])["id"]] = True
        counts = Counter()
        for key, sha in sorted(meta["chunks"].items()):
            path = folder/"chunks"/key
            cpu.require(digest(path)==sha)
            with np.load(path) as data:
                unavailable = np.isnan(data["grid"][:,1,0])
                p = data["points"][unavailable]
                x = (p-origin)/step
                inside = np.all((x>=0)&(x<=dims-1),axis=1)
                counts["outside"] += int((~inside).sum())
                coords = x[inside]
                cell = np.minimum(coords.astype(int),dims-2)
                ids = np.ravel_multi_index((cell[:,None]+cpu.CORNERS).T[::-1],dims[::-1]).T
                f = coords-cell
                used = (np.where(cpu.CORNERS,f[:,None],1-f[:,None])>0).all(2)
                styles = (used & (style[ids]<0)).any(1)
                available = (used & present[ids]).any(1)
                any_static = (used & (style[ids]==1)).any(1)
                logs = data["weights"][unavailable][inside,0]
                for s,a,t,(_,n,b,_) in zip(styles,available,any_static,logs):
                    reason = ("style" if s else "empty" if not t else "no_node" if not a else
                              "weak" if n else "blocked" if b else "invalid")
                    counts[reason] += 1
        records[name] = dict(counts)
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    rows = classify(args.root,args.archive)
    print(json.dumps(dict(maps=rows, total=dict(sum((Counter(r) for r in rows.values()),Counter()))),indent=2))
