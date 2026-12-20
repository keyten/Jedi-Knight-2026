"""Validate the proposed disk child selection on campaign and shifted routes."""
import json
from pathlib import Path
import shutil
import time

import numpy as np

from . import campaign_bake as cb, campaign_measure as cm, campaign_points as cp
from . import grid_08d as audit, sh_review as sr
from .campaign_points import ag, bg, cpu, digest


def evaluate(payload):
    name,args,manifest = payload
    start = time.perf_counter()
    archive = args.rebaked if args.rebaked and (args.rebaked/name/"audit.json").exists() else args.archive
    meta = cb.checked(archive/name,manifest)
    if not meta["settings"]:
        return name,"unsupported layout"
    old_maps = archive/"maps"
    files = bg.bsp.archive_view()
    scene = ag.Scene(name,args.root,old_maps,files,None,manifest)
    old_path = old_maps/name/"lighting/grid.sh1"
    historical = cpu.load(old_path,scene.identity,scene.layout,scene.coarse,meta["settings"])
    if historical is None:
        raise ValueError("bad control")
    if not scene.scene["environment"]["directional"]:
        return name,"no directional disk"
    data = sr.load_rows(archive/name)
    maps = args.output/"maps"
    folder = maps/name/"lighting"
    folder.mkdir(parents=True)
    cfg = dict(json.loads(old_path.read_bytes())["settings"],sunEdges=True)
    if not args.edge_only:
        cfg["shadowChildren"] = True
    if name in ag.PILOTS:
        cfg["neighborhoods"] = ag.PILOTS[name]
    out_file = folder/"grid.sh1"
    reader, levels = ag.build(scene,out_file,cfg)
    if levels[-1]["sunCells"] == 0:
        return name,"disk data unavailable within budget"
    for ext in ("bin","rho","pos","json"):
        src = old_maps/name/"lighting"/("grid."+ext)
        shutil.copyfile(src,folder/src.name)
    source = old_maps/(name+".lightscene.json")
    shutil.copyfile(source,maps/source.name)
    p = data["points"]
    ref = ag.metrics(data["ref"])
    values = ag.metrics(cm.samples(scene,reader,p,cm.Packet(scene,args.dll))[0][:,1])
    old_values = ag.metrics(data["grid"][:,1])
    base_values = ag.metrics(data["grid"][:,0])
    events = audit.match_route(data,dict(ref=ref,base=base_values,control=old_values,selected=values))
    old_events, selected_events = events["control"], events["selected"]
    changes = [dict(kind=k[0],route=k[1],frame=k[2],control=old_events.get(k),selected=selected_events.get(k))
               for k in sorted(old_events.keys() ^ selected_events.keys())]
    path = args.output/name
    path.mkdir(exist_ok=True)
    (path/"changed-events.json").write_bytes(cpu.encode(changes))
    tracks, shifted = audit.heldout(scene,dict(base=scene.reader(None), control=scene.reader(historical),
                                              selected=reader),data)
    (path/"shifted.json").write_bytes(cpu.encode(tracks))
    error = abs(values[:,:10]-ref[:,:10])
    prev = abs(old_values[:,:10]-ref[:,:10])
    baseline = abs(base_values[:,0]-ref[:,0])
    counts = {}
    for tag,field in (("control",prev),("selected",error)):
        subset = np.isfinite(prev[:,0]) & np.isfinite(error[:,0])
        counts[tag] = dict(supported=int(np.isfinite(field[:,0]).sum()),
                           worseThanBase=int((field[:,0] > baseline+1e-6).sum()),
                           p95=np.percentile(field[subset],[95],axis=0)[0].tolist())
    summary = dict(files=meta["files"],settings=cfg,sha=digest(out_file),levels=levels,points=len(p),
                   routes={k:{t:sum(e[0] == t for e in v) for t in ("up","down","spike","unavailable")}
                           for k,v in events.items()},
                   shifted=shifted,shiftedTracks=len(tracks), errors=counts,
                   bytes=out_file.stat().st_size,seconds=time.perf_counter()-start)
    (path/"summary.json").write_bytes(cpu.encode(summary))
    return name,summary["routes"],shifted,round(summary["seconds"],2)


if __name__ == "__main__":
    parser = cp.options()
    parser.add_argument("--archive",type=Path,required=True)
    parser.add_argument("--rebaked",type=Path)
    parser.add_argument("--dll",type=Path,required=True)
    parser.add_argument("--edge-only",action="store_true")
    opts = parser.parse_args()
    if opts.output.exists():
        parser.error("use a fresh output")
    cp.dispatch(evaluate,opts)
