"""Separate likely play space, then test local contrast around spatial outliers."""
import json
import time
import numpy as np
from .rooms8_field import OUT, ROOT, LAYERS, cp, ag, bg, cpu, digest

NEAR = OUT/"near"


def neighborhood(name, manifest):
    src = OUT/(name+".npz")
    key = json.loads(src.with_suffix(".json").read_bytes())
    cpu.require(key["data"] == digest(src))
    data = np.load(src)
    files = bg.bsp.archive_view()
    scene = ag.Scene(name, ROOT, LAYERS/"maps", files, None, manifest)
    cpu.require(scene.identity == key["scene"])
    anchors = cp.anchors(bg.bsp.Bsp(name,files), scene.space)
    p, group = data["p"], data["group"]
    # Both heights refer to the same body. Keep edges and controls separate.
    body = p.copy()
    body[group==1,2] -= 32
    clear = group < 2
    for axis in bg.AXES[[0,1,3,4]]:
        for dz in (0,24):
            origin = body+[0,0,dz]
            clear &= scene.g.trace(origin,np.broadcast_to(axis,p.shape))[1] > 14
            clear &= cp.available(scene.space,origin+14*axis)
    near = np.zeros(len(p),bool)
    if len(anchors):
        _, idx = bg.cKDTree(anchors).query(body,k=min(8,len(anchors)))
        for col in idx.reshape(len(p),-1).T:
            v = anchors[col]-body
            dist = np.linalg.norm(v,axis=1)
            use = np.flatnonzero(clear & ~near & (dist<=384) & (abs(v[:,2])<=128))
            near[use] = scene.g.trace(body[use],bg.unit(v[use]))[1]>=dist[use]
    truth, final = data["truth"][:,0], data["final"][:,0]
    error = abs(truth-final)
    # Deterministic sample per map, separately for high and low error.
    high = cp.limit(np.flatnonzero(clear & (error>.05)), 64, 992)
    low = cp.limit(np.flatnonzero(clear & (error<=.05)), 64, 993)
    ids = np.r_[high,low]
    q = p[ids]
    offsets = np.vstack([np.zeros(3),bg.AXES*8])
    coords = (q[:,None]+offsets).reshape(-1,3)
    values = np.full((len(ids),7),np.nan)
    disk = np.full((len(ids),7,4),np.nan)
    if len(q):
        ok = cp.available(scene.space,coords).reshape(-1,7)
        for j,axis in enumerate(bg.AXES,1):
            ok[:,j] &= scene.g.trace(q,np.broadcast_to(axis,q.shape))[1]>=8
        cpu.require(ok[:,0].all())
        ref = ag.metrics(scene.trace(coords[ok.ravel()]))
        values[ok] = ref[:,0]
        disk[ok] = ref[:,10:]
        np.testing.assert_allclose(values[:,0],truth[ids],atol=1e-7,rtol=1e-8)
    cp.save(NEAR/src.name,clear=clear,near=near,anchors=len(anchors),ids=ids,
            values=values,disk=disk,data=key["data"])
    print(name,len(p),clear.sum(),near.sum(),len(high),len(low),flush=True)


if __name__ == "__main__":
    NEAR.mkdir(exist_ok=True)
    manifest = json.loads((ROOT/"manifest.json").read_bytes())
    todo = {name for name in manifest if not (NEAR/(name+".npz")).exists()}
    while todo:
        ready = [n for n in sorted(todo) if (OUT/(n+".json")).exists()]
        if not ready:
            time.sleep(10)
        for name in ready:
            neighborhood(name,manifest)
            todo.remove(name)
