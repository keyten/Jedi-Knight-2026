"""Replay prior independent yavin1 positions against the rebuilt interior release."""
import argparse
from functools import partial
from pathlib import Path

import numpy as np

from .interior_replay import commands,install,probes,read,require,rt,settings,solid
from .occlusion_campaign import extract


def run(assets,binaries,output,oc,layers,split,previous,holdouts):
    require(Path("build").resolve() in output.resolve().parents,"isolated build")
    name="yavin1"
    cfg=settings("od2")
    cfg.update(r_lightSceneGridGuard=0,r_lightSceneGridRecovery=1,r_lightSceneGridOcclusion=1,
               r_lightSceneGridDetail=1,r_lightSceneGridHalf=1,r_lightSceneObjectDirectCampaign=1)
    data=[np.load(hold) for hold in holdouts]
    require(all(a.shape==(1024,6) for a in data),"wrong sample set")
    positions=np.vstack(data)[:,:3]
    rt.run(None,output.resolve(),"interior",map_names=[name],executable_dir=binaries,
           basepath=assets.resolve(),install=partial(install,layers=layers,split=split,rect=None,oc=oc),
           overrides=cfg,make_commands=partial(commands,queries={name:positions}))
    log=read(output,"interior")
    require("GridOcclusion ready" in log and "ObjectDirect split loaded" in log,"missing layers")
    now,_=extract(log,name,dict(p=positions),np.arange(len(positions)))
    for old,a,current in zip(previous,data,np.split(now,len(data))):
        before=read(old,"after")
        ref,_=extract(before,name,dict(p=a[:,:3]),np.arange(len(a)))
        good=np.isfinite(ref+current)
        e,f=(abs(x[good]-a[good,3]) for x in (ref,current))
        print(old.name,good.sum(),"lost",sum(np.isfinite(ref)&~np.isfinite(current)),
              "gained",sum(~np.isfinite(ref)&np.isfinite(current)),
              "MAE",e.mean(),f.mean(),"worse>.025",sum(f-e>.025),"max increase",max(f-e))
    print("solid",sum(map(solid,probes(log,name))))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("assets","binaries","output","oc","layers","split"):
        parser.add_argument(key,type=Path)
    for key in ("previous","holdouts"):
        parser.add_argument("--"+key,nargs=2,type=Path,required=True)
    run(**vars(parser.parse_args()))
