"""Bake motion-ranked cells with native halo and check the independent CPU replay."""
import json
import sys

import numpy as np

from .field_grid import ROOT, MAPS, TIERS, ag, cpu, cp, bake, open_scene
from .field_motion_cache import OUT
from .field_motion import plan, halo
from .physical_audit import load
from .field_audit import table


def run(name):
    scene, _, data, _, manifest = open_scene(name)
    with np.load(OUT/(name+".npz")) as raw:
        d = dict(raw)
    plans,_ = plan(d,name)
    test = slice(int(d["trained"]),int(d["tested"]))
    p = d["points"][test]
    costs = json.loads((ROOT/(name+".cost")).read_bytes())["tiers"]
    reports = []
    for tier, old in zip(TIERS,costs):
        cells = d["cells"][plans[tier]]
        root = OUT/"layers"/str(tier)
        result = bake(name,scene,data,manifest,list(map(tuple,cells.tolist())),tier,output=OUT/"layers")
        actual = sum(result["bytes"].values())
        cap = sum(old["bytes"].values())
        cpu.require(actual<=cap and result["cells"]==len(cells))
        reader = scene.reader(load(scene,root,name))
        base = d["base"][test,0]
        fine = d["fine"][test,0]
        dist = ag.bg.cKDTree(cells+8).query(p,p=np.inf)[0]
        predicted = base+halo(dist)*d["ramp"][test]*(fine-base)
        accepted = np.flatnonzero(np.isfinite(base))
        replay = np.array([ag.metrics(reader.sample(p[i]))[0] for i in accepted])
        np.testing.assert_allclose(replay,predicted[accepted],atol=1e-8,rtol=0)
        folder = root/"maps"/name/"lighting"
        hashes = {ext:cp.digest(folder/("grid."+ext)) if (folder/("grid."+ext)).is_file() else ""
                  for ext in ("sh1","od2","rx1")}
        reports.append(dict(map=name,tier=tier,cells=len(cells),nodes=result["nodes"],bytes=actual,
                            cap=cap,seconds=round(result["totalSeconds"],3),checked=len(replay),
                            maxError=max(abs(replay-predicted[accepted])),**hashes))
        print(name,tier,actual,cap,len(replay),flush=True)
        del reader
    table(OUT/(name+".bake.csv"),reports)


if __name__ == "__main__":
    for name in sys.argv[1:] or MAPS:
        if name not in MAPS:
            raise ValueError(name)
        run(name)
