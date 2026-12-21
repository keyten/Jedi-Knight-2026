"""Independent support and DC audit on the refined footprint and its surroundings."""
import argparse
import json
from pathlib import Path

import numpy as np

from .physical_audit import ag, bg, cpu, errors, load


def audit(root,previous,current,name,seed,output=None):
    files = bg.bsp.archive_view()
    scene = ag.Scene(name,root,current/"maps",files,None,ag.verify(root,files))
    old,new = (scene.reader(load(scene,path,name)) for path in (previous,current))
    data = json.loads((current/"maps"/name/"lighting/grid.sh1").read_bytes())
    rng = np.random.default_rng(seed)
    groups = []
    for h,cells in (data["levels"][-1],data["levels"][3]):
        pts = []
        for i in rng.permutation(len(cells)):
            p = (cells[i]+rng.random(3)*h).astype("f").astype(float)
            if scene.valid(p):
                pts.append(p)
            if len(pts)==512:
                break
        cpu.require(len(pts)==512)
        p = np.array(pts)
        truth = ag.metrics(scene.trace(p))
        a,b = (errors(reader,p,truth)[:,0] for reader in (old,new))
        groups.append(np.column_stack((p,truth[:,0],a,b)))
        ok = np.isfinite(a)&np.isfinite(b)
        print(h,"valid",len(p),"supported",np.isfinite(a).sum(),np.isfinite(b).sum(),
              "lost",sum(np.isfinite(a)&~np.isfinite(b)),"shared",ok.sum(),
              "MAE",a[ok].mean(),b[ok].mean(),"p95",np.percentile([a[ok],b[ok]],95,axis=1),
              "worse>.025",sum(b-a>.025),flush=True)


    if output:
        cpu.require(Path("build").resolve() in output.resolve().parents)
        with output.open("xb") as stream:
            np.save(stream,np.vstack(groups))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root","previous","current"):
        parser.add_argument(key,type=Path)
    parser.add_argument("name")
    parser.add_argument("--seed",type=int,required=True)
    parser.add_argument("--output",type=Path)
    audit(**vars(parser.parse_args()))
