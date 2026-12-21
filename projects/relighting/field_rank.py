"""Measure ranking quality on a different point per cell and validate RX01 remapping."""
import json
import sys

import numpy as np

from .field_grid import BASE, ROOT, MAPS, TIERS, open_scene, residual, score, ag, cpu, rect_grid
from .field_audit import extend, table
from .rect_audit import corrected


def ranking(n):
    scene, reader, data, _, _ = open_scene(n)
    scores = json.loads((ROOT/(n+".scores")).read_bytes())
    tiers = json.loads((ROOT/(n+".cost")).read_bytes())["tiers"]
    order = {key: [tuple(r["cell"]) for r in sorted(scores, key=lambda r: (-r[key],r["cell"]))]
             for key in ("span","mask","interior")}
    cells = sorted({c for seq in order.values() for c in seq[:tiers[-1]["cells"]]})
    points = np.array(cells)+[5.75, 13.25, 5.5]
    pairs = [(c, p, v) for c,p in zip(cells,points) if (v:=reader.sample(p)) is not None]
    keys, points, values = zip(*pairs)
    truth = scene.trace(np.array(points))
    err = score(abs(residual(np.array(values),reader.sun)-residual(truth,reader.sun)))
    lookup = dict(zip(keys,err))
    rows = []
    for tier in tiers:
        for key, seq in order.items():
            e = [lookup[c] for c in seq[:tier["cells"]] if c in lookup]
            rows.append(dict(map=n, tier=tier["tier"], method=key, accepted=len(e),
                             mean=float(np.mean(e)), large=sum(v>.025 for v in e)))
    table(ROOT/(n+".rank.csv"),rows)
    if (BASE/"maps"/n/"lighting/grid.rx1").exists():
        p = np.array(data["levels"][7][1][:128])+[.32,.14,.27]
        result = []
        ref = ag.metrics(scene.trace(p))[:,:10]
        for variant in ("base",*TIERS):
            if variant != "base":
                extend(reader,n,data,variant)
            folder = ROOT/str(variant)/"maps"/n/"lighting"
            layer = json.loads((folder/"grid.sh1").read_bytes())
            nodes = list(scene.coarse)+sorted(tuple(v[:3]) for v in layer["nodes"])
            meta,_,records = rect_grid.decode((folder/"grid.rx1").read_bytes(),scene.identity,
                                              layer["sha256"],len(nodes))
            source = scene.scene["sources"][meta["index"]]
            rows = {nodes[i]:a.astype(float) for i,a in records}
            fixed = corrected(reader,scene,source,rows,p)
            before = np.array([ag.metrics(v)[0] if (v:=reader.sample(q)) is not None else np.nan for q in p])
            result.append(dict(variant=variant, count=int(np.isfinite(before).sum()),
                               before=np.nanmean(abs(before-ref[:,0])), after=np.nanmean(abs(fixed[:,0]-ref[:,0]))))
            if variant=="base":
                target = fixed
            else:
                np.testing.assert_allclose(target,fixed,atol=1e-8)
        table(ROOT/"rx.csv",result)


if __name__ == "__main__":
    for name in sys.argv[1:] or MAPS:
        ranking(name)
        print(name, flush=True)
