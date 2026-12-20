"""Fresh-process reproduction of 08C stratified validation on each map."""
import json
import time

import numpy as np

from . import campaign_points as cp, campaign_measure as cm, campaign_bake as cb
from .campaign_points import ag, bg, cpu, digest, write
from .sh_review import load_rows


def repeat(payload):
    name, args, manifest = payload
    start = time.perf_counter()
    dest = args.output/name
    meta = cb.checked(dest,manifest)
    index = json.loads((dest/"audit.json").read_bytes())
    if index["identity"]["files"] != meta["files"] or index["identity"]["points"] != meta["points"]:
        raise ValueError(name+" stale data")
    data = load_rows(dest)
    files = bg.bsp.archive_view()
    scene = ag.Scene(name,args.root,args.output/"maps",files,None,manifest)
    layer = None
    if meta["settings"]:
        layer = cpu.load(args.output/"maps"/name/"lighting/grid.sh1", scene.identity, scene.layout,
                         scene.coarse, meta["settings"])
        if layer is None:
            raise ValueError(name+" invalid layer")
    subset = np.flatnonzero(data["independent"])[::-1]
    points = data["points"][subset]
    grids, weights, levels = cm.samples(scene,scene.reader(layer),points,None)
    ref, parts = cm.irradiance(scene,points)
    arrays = dict(grid=grids,weights=weights,level=levels,ref=ref,parts=parts)
    errors = {}
    for k,value in arrays.items():
        old = data[k][subset]
        np.testing.assert_allclose(value,old,atol=1e-7,rtol=1e-9,equal_nan=True)
        errors[k] = float(np.max(np.nan_to_num(abs(value-old))))
    receipt = dict(n=len(points),errors=errors,seconds=round(time.perf_counter()-start,2),
                   audit=digest(dest/"audit.json"))
    write(dest/"repeat.json",cpu.encode(receipt))
    return name, len(points), max(errors.values()), receipt["seconds"]


if __name__ == "__main__":
    cp.dispatch(repeat, cp.options().parse_args())
