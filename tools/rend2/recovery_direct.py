"""Evaluate recovered values and changes against the same scene and fixed probes."""
import argparse
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from projects.relighting.campaign_points import ag,bg,cpu
from .coverage_routes import candidates
from .occlusion_campaign import points
from .recovery_report import dc,read_logs


def compare(root,source,archive,previous,current):
    files = bg.bsp.archive_view()
    manifest = ag.verify(root,files)
    old = read_logs(previous/"play")
    expanded = read_logs(previous/"near")
    old.update(expanded)
    for name,rows in read_logs(current).items():
        a,b = (np.array(list(map(dc,r))) for r in (old[name],rows))
        indices = np.flatnonzero(np.isfinite(b)&(~np.isfinite(a)|(abs(a-b)>1e-6)))
        if not len(indices):
            continue
        with ZipFile(archive) as z:
            layer = json.loads(z.read("maps/"+name+"/lighting/grid.sh1"))
        p = candidates(layer,points(layer),26 if name in expanded else 8)
        cpu.require(len(p)==len(rows))
        xyz = np.array([rows[i].splitlines()[0].split()[-3:] for i in indices],float)
        np.testing.assert_allclose(xyz,p[indices],rtol=6e-6,atol=.0005)
        scene = ag.Scene(name,root,source/"maps",files,None,manifest)
        truth = ag.metrics(scene.trace(p[indices].astype(float)))[:,0]
        before,after = (abs(v[indices]-truth) for v in (a,b))
        for key,mask in (("recovered",~np.isfinite(before)),("changed",np.isfinite(before))):
            if mask.any():
                print(name,key,sum(mask),"MAE",before[mask].mean(),after[mask].mean(),
                      "max",after[mask].max(),"worse>.025",sum((after-before)[mask]>.025),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root","source","archive","previous","current"):
        parser.add_argument(key,type=Path)
    compare(**vars(parser.parse_args()))
