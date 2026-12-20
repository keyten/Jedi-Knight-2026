"""Replay rooms5 08D samples using full grids; preserve missing samples and route breaks."""
import json
from pathlib import Path

import numpy as np

from . import campaign_points as cp, campaign_bake as cb, sh_review
from .campaign_points import ag, bg, cpu, digest, write


def events(labels, error):
    out = dict(up=0, down=0, spike=0, routes=0)
    for route in np.unique(labels[labels[:,0]==5,2]):
        ids = (labels[:,0]==5)&(labels[:,2]==route)
        d = np.diff(error[ids])
        signs = (d > .025).astype(int) - (d < -.025).astype(int)
        out["up"] += int((signs > 0).sum())
        out["down"] += int((signs < 0).sum())
        out["spike"] += int((signs[1:]*signs[:-1]==-1).sum())
        out["routes"] += 1
    return out


def summary(estimate, truth, labels):
    errors = estimate[:,:10]-truth[:,:10]
    dc = errors[:,0]
    stats = events(labels,dc)
    stats["missing"] = int(np.isnan(dc).sum())
    stats["abs"] = np.nanpercentile(np.column_stack([abs(dc),abs(errors[:,1:4]).max(1),
                                                    abs(errors[:,4:]).max(1)]),[50,95,100],axis=0).tolist()
    return stats


def changed_corners(scene, points, pilot, full):
    # Reuse an 08D base observation only if its eight v2 records (including
    # rejected nodes) and offsets still match byte for byte.
    origin, step, dims = scene.layout
    count = int(np.prod(dims))
    def arrays(folder):
        b = np.fromfile(folder/"grid.bin",dtype=[("idx","<u4"),("sh","V108")])
        indices = np.full(count,-1)
        indices[b["idx"]] = np.arange(len(b))
        return indices,b["sh"],np.fromfile(folder/"grid.pos","V16")
    ia, a, pa = arrays(pilot)
    ib, b, pb = arrays(full)
    diff = (ia<0)!=(ib<0)
    ids = np.flatnonzero((ia>=0)&(ib>=0))
    diff[ids] = (a[ia[ids]]!=b[ib[ids]]) | (pa[ia[ids]]!=pb[ib[ids]])
    cell = np.clip(np.floor((points-origin)/step).astype(int),0,dims-2)
    grid = np.ravel_multi_index((cell[:,None]+cpu.CORNERS).T[::-1],dims[::-1]).T
    return diff[grid].any(1)


def active(layout, layer, points):
    origin, step, dims = layout
    inside = np.all((points>=origin)&(points<=origin+step*(dims-1)),axis=1)
    selected = np.zeros(len(points),bool)
    for h, lookup in layer[0]:
        if not lookup:
            continue
        q = origin + h*np.minimum(np.floor((points-origin)/h).astype(int),(dims-1)*step//h-1)
        selected |= np.fromiter((tuple(v) in lookup for v in q), bool)
    return inside & selected


def audit(payload):
    name,args,manifest = payload
    folder = args.output/"maps"/name/"lighting"
    dest = args.output/name
    record = json.loads((dest/"full.json").read_bytes())
    archive = args.changed if (args.changed/name/"audit.json").exists() else args.original
    cb.checked(archive/name,manifest)
    rows = sh_review.load_rows(archive/name)
    p = rows["points"]
    files = bg.bsp.archive_view()
    scene = ag.Scene(name,args.root,args.output/"maps",files,None,manifest)
    layer = cpu.load(folder/"grid.sh1",scene.identity,scene.layout,scene.coarse,record["settings"])
    cpu.require(layer is not None and digest(folder/"grid.sh1")==record["layer"])
    hit = active(scene.layout, layer, p)
    changed = changed_corners(scene,p,archive/"maps"/name/"lighting",folder)
    base, old = ag.metrics(rows["grid"]).transpose(1,0,2)
    truth = ag.metrics(rows["ref"])
    # Only instantiate the extra lookup once. Coarse values already include disk masks.
    reader = scene.reader(layer)
    for i in np.flatnonzero(changed):
        v = reader.sample(p[i], depth=0)
        base[i] = np.nan if v is None else ag.metrics(v)
    new = base.copy()
    for i in np.flatnonzero(hit):
        v = reader.sample(p[i])
        new[i] = np.nan if v is None else ag.metrics(v)
    dc = abs(new[:,0]-truth[:,0])-abs(base[:,0]-truth[:,0])
    result = dict(map=name, layer=record["layer"], audit=digest(archive/name/"audit.json"),
                  n=len(p), changed=int(changed.sum()), checked=int(hit.sum()),
                  better=int((dc < -1e-6).sum()), worse=int((dc > 1e-6).sum()))
    for key, field in (("v2",base),("pilot",old),("full",new)):
        result[key] = summary(field,truth,rows["labels"])
    write(dest/"motion.json",cpu.encode(result))
    return name,len(p),result["full"]


if __name__ == "__main__":
    parser = cp.options()
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--changed", type=Path, required=True)
    cp.dispatch(audit,parser.parse_args())
