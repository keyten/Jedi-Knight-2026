"""Fixed-anchor radius A/B and 07C replay, with the same base and scene."""
import argparse
import json
from pathlib import Path
import shutil
import time

import numpy as np

from . import adaptive_validate as av, campaign_bake as cb
from .campaign_points import ag, bg, cpu, digest
from .grid_08d import windows
from .sh_review import load_rows

NAME = "t3_hevil"


def measure(root, archive, out, pilot):
    files = bg.bsp.archive_view()
    manifest = ag.verify(root,files)
    meta = cb.checked(archive/NAME,manifest)
    src = archive/"maps"
    scene = ag.Scene(NAME,root,src,files,None,manifest)
    lighting = src/NAME/"lighting"
    old = json.loads((lighting/"grid.sh1").read_bytes())
    cfg = old["settings"]
    data = load_rows(archive/NAME)
    route = (data["labels"][:,0] == 5)
    points = data["points"][route]
    labels = data["labels"][route,2]
    truth = ag.metrics(data["ref"][route])[:,0]
    zones = json.loads((pilot/NAME/"lighting/routes.json").read_bytes())
    out.mkdir(parents=True)
    records = dict(inputs=scene.identity, baseFiles={k:v for k,v in meta["files"].items() if k != "grid.sh1"},
                   anchors=cfg["targets"],pilotAnchors=ag.PILOTS[NAME],cases={})
    for zone in zones:
        zone["points"] = np.asarray(zone["points"],dtype=np.float32).astype(float)
    for tag in ("r0","r12","r12edge"):
        start = time.perf_counter()
        folder = out/tag/"maps"
        dest = folder/NAME/"lighting"
        dest.mkdir(parents=True)
        for k in records["baseFiles"]:
            shutil.copyfile(lighting/k,dest/k)
        filename = NAME+".lightscene.json"
        shutil.copyfile(src/filename,folder/filename)
        settings = dict(cfg)
        if tag != "r0":
            settings["neighborhoods"] = ag.PILOTS[NAME]
        if tag == "r12edge":
            settings["sunEdges"] = True
        path = dest/"grid.sh1"
        reader, stats = ag.build(scene,path,settings)
        (dest/"build.json").write_bytes(cpu.encode(dict(settings=cpu.sha(cpu.encode(settings)),sidecar=digest(path))))
        if tag == "r0" and digest(path) != meta["files"]["grid.sh1"]:
            raise ValueError("historical control layer did not match")
        rows = []
        for zone in zones:
            p = zone["points"]
            ref = ag.metrics(scene.trace(p))[:,:10]
            v = av.sample_metrics(reader,p)
            error = abs(v-ref)
            if not np.isfinite(error).all() or error[0,0] > .002:
                raise ValueError("07C anchor regression "+tag)
            rows.append(dict(center=p[0].tolist(),ref=float(ref[0,0]),dc=float(v[0,0]),n=len(p),
                             dc95=float(np.percentile(error[:,0],95)),
                             rgb95=float(np.percentile(error[:,1:4].max(1),95)),
                             normal95=float(np.percentile(error[:,4:10].max(1),95))))
        route_dc = av.sample_metrics(reader,points)[:,0]
        counters = dict(up=0,down=0,spike=0,switches=0)
        for route_id in np.unique(labels):
            keep = labels == route_id
            signs, spikes, na = windows(route_dc[keep],truth[keep])
            counters["up"] += int((signs > 0).sum())
            counters["down"] += int((signs < 0).sum())
            counters["spike"] += int(spikes.sum())
            counters["switches"] += int((na[1:] != na[:-1]).sum())
        records["cases"][tag] = dict(controls=rows,routes=counters,stats=stats,
                                     sha=digest(path),seconds=time.perf_counter()-start)
        (out/"results.json").write_bytes(cpu.encode(records))
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root","archive","output","pilot"):
        parser.add_argument(key,type=Path)
    args = parser.parse_args()
    measure(args.root,args.archive,args.output,args.pilot)
