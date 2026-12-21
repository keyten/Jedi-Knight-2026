"""Rebake and verify the selected connected placement without installing any files."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

import numpy as np

from .field_grid import ROOT, MAPS, TIERS, bg, cpu, cp, ag, bake, open_scene
from .field_motion import halo
from .field_blocks_cache import OUT
from .field_audit import table
from .physical_audit import load


def run(name, output=OUT, method="bridge", verify_routes=False, retain=True):
    scene,_,data,_,manifest = open_scene(name)
    plans = json.loads((output/(name+".plan")).read_bytes())
    costs = json.loads((ROOT/(name+".cost")).read_bytes())["tiers"]
    reports = []
    for tier, cap in zip(TIERS,costs):
        cells = list(map(tuple,plans[str(tier)][method]))
        cpu.require(0<len(cells)<=cap["cells"])
        with TemporaryDirectory(dir=output.resolve()) as tmp:
            result = bake(name,scene,data,manifest,cells,tier,output=Path(tmp))
            actual = sum(result["bytes"].values())
            limit = sum(cap["bytes"].values())
            cpu.require(result["cells"]==len(cells) and actual<=limit)
            root = Path(tmp)/str(tier)
            reader = scene.reader(load(scene,root,name))
            suffix = ".routes.npz" if verify_routes else ".npz"
            with np.load(output/(name+suffix)) as a:
                p,b,f,r = a["p"].reshape(-1,3),a["b"][:,0],a["f"][:,0],a["r"]
            dist = bg.cKDTree(np.asarray(cells)+8).query(p,p=np.inf)[0]
            ids = np.flatnonzero((dist<24)&np.isfinite(b))
            estimated = b[ids]+halo(dist[ids])*r[ids]*(f[ids]-b[ids])
            replay = np.array([ag.metrics(reader.sample(p[i]))[0] for i in ids])
            np.testing.assert_allclose(estimated,replay,atol=1e-8,rtol=0)
            del reader
            folder = root/"maps"/name/"lighting"
            dest = output/"layers"/str(tier)/"maps"/name/"lighting"/"field"
            if retain:
                dest.mkdir(parents=True)
            hashes = {}
            for ext in ("sh1","od2","rx1"):
                path = folder/("grid."+ext)
                hashes[ext] = ""
                if path.exists():
                    hashes[ext] = cp.digest(path)
                    if retain:
                        shutil.copyfile(path,dest/path.name)
                        cpu.require(cp.digest(dest/path.name)==hashes[ext])
            meta = output/"layers"/str(tier)/"receipts"/name
            meta.mkdir(parents=True)
            for path in (root/name/"full.json",root/"split"/name/"od.json",root/"rect"/name/"rect.json"):
                if path.exists():
                    shutil.copyfile(path,meta/path.name)
            reports.append(dict(map=name,tier=tier,cells=len(cells),nodes=result["nodes"],bytes=actual,
                                cap=limit,seconds=round(result["totalSeconds"],3),checked=len(ids),
                                maxError=max(abs(estimated-replay)),**hashes))
            print(name,tier,actual,len(ids),flush=True)
            table(output/(name+".bake.csv"),reports)


if __name__=="__main__":
    for name in sys.argv[1:] or MAPS:
        if name not in MAPS:
            raise ValueError(name)
        run(name)
