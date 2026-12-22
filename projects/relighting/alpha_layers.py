"""Local SH1 readback, OC01 invariance and rectangle split closure."""
import csv
import json
from pathlib import Path
import sys

import numpy as np

from . import adaptive_grid as ag, grid_occlusion, rect_grid
from .object_campaign import arrays
from .object_direct_adaptive import encode_adaptive


def run(root, out):
    name = "t2_rancor"
    files = ag.bg.bsp.archive_view()
    manifest = json.loads((root/"after/manifest.json").read_bytes())
    points = [[-1464,y,1504] for y in (3346,3118,2506)]
    with (out/(name+".csv")).open() as f:
        rows = list(csv.DictReader(f))
    oc = grid_occlusion.generate(files,name)
    for mode in ("opaque","point","bilinear"):
        maps = out/mode/"maps"
        folder = maps/name/"lighting"
        scene = ag.Scene(name,root/"after",maps,files,None,manifest)
        assert grid_occlusion.pack(scene.identity["bsp"],scene.g.tri)==oc
        target = out/"layers"/mode
        target.mkdir(parents=True,exist_ok=True)
        cfg = dict(targets=points,radius=0,depth=4,error=.025,disk=.25,nodes=4096,
                   memory=16<<20,generator="rooms4-adaptive-1",sparseLevels=True)
        path = target/"grid.sh1"
        reader, stats = ag.build(scene,path,cfg)
        data = json.loads(path.read_bytes())
        assert data["settings"].get("alphaVisibility")==scene.alpha_hash
        for r in rows:
            p = np.array([float(r[k]) for k in "xyz"])
            for k, depth in (("base",0),("adaptive",4)):
                value = reader.sample(p,depth=depth)
                r[mode+"_"+k] = None if value is None else float(ag.metrics(value)[0]*1e4)
        count, pos, full = arrays(folder,json.loads((folder/"grid.json").read_bytes()),data)
        index, source = next((i,s) for i,s in enumerate(scene.scene["sources"]) if s["id"]=="fixture-11438")
        direct = rect_grid.direct(scene,source,pos)
        pairs = np.stack((full-direct,direct),axis=1).reshape(-1,2,9,3).astype("<f4")
        error = abs(pairs.sum(1).reshape(-1,27)-full)
        assert np.all(error<=2e-5*(1+abs(pairs).sum(1).reshape(-1,27)))
        od = encode_adaptive(scene.identity["base"],data["sha256"],source["id"],index,count,pairs)
        (target/"grid.od2").write_bytes(od)
        proof = dict(settings=ag.cpu.sha(ag.cpu.encode(cfg)),base=scene.identity["base"],
                     oc01=ag.bg.sha(oc),od02=ag.bg.sha(od),sh1=ag.bg.sha(path.read_bytes()),
                     nodes=len(pos),lit=int(direct.any(1).sum()),closure=float(error.max()),
                     stats=dict(scene.g.masks.stats) if scene.alpha_hash else {})
        print(mode,proof,flush=True)
        (target/"check.json").write_text(json.dumps(proof,indent=2))
    with (out/"interpolation.csv").open("w",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


if __name__=="__main__":
    run(*map(Path,sys.argv[1:]))
