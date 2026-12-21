"""Local collision-only search around the original solid control segments."""
import argparse
from functools import partial
from itertools import product
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from .coverage_report import read_logs
from .coverage_routes import choose
from .occlusion_campaign import commands,extract,install,points,read,rt,settings
from .occlusion_report import check,probes,require,solid


def local(base,overlay,patch,assets,binaries,previous,output,name):
    require(Path("build").resolve() in output.resolve().parents,"use private output")
    with ZipFile(base) as z:
        layer = json.loads(z.read("maps/"+name+"/lighting/grid.sh1"))
    original = points(layer)
    a,b,_ = np.split(original,3)
    rows = read_logs(previous)[name]
    n = len(rows)//3
    ids = [i for i in range(len(a)) if any(solid(rows[i+j*n]) for j in range(3))]
    require(bool(ids),"no blocked segments")
    axes = np.asarray([q for q in product((-1,0,1),repeat=3) if any(q)],float)
    offsets = np.vstack([np.zeros((1,3))]+[axes*r for r in (.5,1,2,4,8,16,32)])
    def expand(x):
        return (x[ids]+offsets[:,None,:]).reshape(-1,3)
    p = np.vstack((expand(a),expand(b),expand(a))).astype("f")
    cfg = settings("od2")
    cfg.update(r_lightSceneGridRecovery=1,r_lightSceneGridGuard=0,r_lightSceneGridOcclusion=1,
               r_lightSceneGridDetail=1,r_lightSceneGridHalf=1,r_lightSceneObjectDirectCampaign=1)
    rt.run(None,output.resolve(),"local",map_names=[name],executable_dir=binaries,
           basepath=assets.resolve(),install=partial(install,archives=[base,overlay,patch]),overrides=cfg,
           make_commands=partial(commands,queries={name:p}))
    log = read(output,"local")
    dc,steps = extract(log,name,dict(p=p),np.arange(len(p)))
    rows = probes(log,name)
    skipped,blocked = check(rows)
    print("total",len(rows),"solid",blocked,"other",skipped-blocked)
    for i,k in enumerate(choose(p,rows,len(ids))):
        require(solid(rows[i]) and k>=len(ids),"changed original collision")
        j = k+len(rows)//3
        print(ids[i],p[i],p[k],np.linalg.norm(p[k]-p[i]),dc[k],dc[j],steps[k],steps[j])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("base","overlay","patch","assets","binaries","previous","output"):
        parser.add_argument(key,type=Path)
    parser.add_argument("name")
    local(**vars(parser.parse_args()))
