"""Compare baseline and refined coverage on identical holdouts in hidden SP."""
import argparse
from functools import partial
from pathlib import Path
import re

import numpy as np

from .occlusion_campaign import commands,extract,install,read,rt,settings
from .occlusion_report import probes,require,solid


def run(base,overlay,patch,assets,binaries,hold,output,name,recovery=False,previous=None):
    require(Path("build").resolve() in output.resolve().parents,"use isolated build")
    data = np.load(hold)
    require(data.shape==(1024,6),"expected two independent groups")
    p = data[:,:3]
    cfg = settings("od2")
    cfg.update(r_lightSceneGridGuard=0,r_lightSceneGridOcclusion=1,r_lightSceneGridDetail=1,
               r_lightSceneGridHalf=1,r_lightSceneObjectDirectCampaign=1)
    results = []
    for case,archives in (("before",[base,overlay]),("after",[base,overlay,patch])):
        if recovery:
            archives = [base,overlay,previous if previous and case=='before' else patch]
            cfg["r_lightSceneGridRecovery"] = int(case=="after")
        rt.run(None,output.resolve(),case,map_names=[name],executable_dir=binaries,
               basepath=assets.resolve(),install=partial(install,archives=archives),overrides=cfg,
               make_commands=partial(commands,queries={name:p}))
        log = read(output,case)
        require("GridOcclusion ready" in log and "ObjectDirect split loaded" in log,"missing layers")
        print(case,re.findall("GridRefine ready nodes=(\\d+)",log)[-1])
        dc,steps = extract(log,name,dict(p=p),np.arange(len(p)))
        rows = probes(log,name)
        print("solid",sum(map(solid,rows)),"max tier",min(steps[steps>0]))
        results.append(abs(dc-data[:,3]))
    for part in (slice(0,512),slice(512,None)):
        a,b = (x[part] for x in results)
        shared = np.isfinite(a+b)
        print("SP",np.isfinite(a).sum(),np.isfinite(b).sum(),
              "lost",sum(np.isfinite(a)&~np.isfinite(b)),"shared",shared.sum(),
              "MAE",a[shared].mean(),b[shared].mean(),"p95",np.percentile([a[shared],b[shared]],95,axis=1),
              "worse>.025",sum(b-a>.025))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("base","overlay","patch","assets","binaries","hold","output"):
        parser.add_argument(key,type=Path)
    parser.add_argument("name")
    parser.add_argument("--previous",type=Path)
    parser.add_argument("--recovery",action="store_true")
    run(**vars(parser.parse_args()))
