"""Replay 08C, screen SH1 cores and audit their motion against unchanged scenes."""
import argparse
import csv
import gzip
import json
from pathlib import Path
import time

import numpy as np
from scipy.spatial import cKDTree

from . import adaptive_validate as av, campaign_bake as cb, campaign_measure as cm
from . import campaign_points as cp, sh_review as sr
from .campaign_points import ag, bg, cpu, digest


def windows(estimate, reference, threshold=av.THRESHOLD):
    error = np.diff(estimate-reference)
    sign = (error > threshold).astype(int)-(error < -threshold).astype(int)
    bad = ~np.isfinite(estimate)
    return sign, sign[1:]*sign[:-1] == -1, bad


def runs(mask):
    boundaries = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return boundaries.reshape(-1,2).tolist()  # half-open frame ranges


def route_rows(name, labels, points, fields):
    for route in np.unique(labels[labels[:, 0] == 5, 2]):
        ids = np.flatnonzero((labels[:, 0] == 5) & (labels[:, 2] == route))
        key = dict(map=name, route=int(route))
        for frame, i in enumerate(ids):
            yield dict(key, frame=frame, row=int(i), xyz=sr.xyz(points[i]),
                       **{v:float(f[i,0]) if np.isfinite(f[i,0]) else None for v,f in fields.items()})


def events(estimate, truth, route, ids, p):
    signs, spikes, unavailable = windows(estimate[ids,0], truth[ids,0])
    result = {}
    for kind, flags, length in (("up",signs > 0,2), ("down",signs < 0,2), ("spike",spikes,3)):
        for j in np.flatnonzero(flags):
            use = ids[j:j+length]
            result[(kind,int(route),int(j))] = dict(rows=use.tolist(), xyz=p[use].tolist(),
                                                   error=np.diff(estimate[use,0]-truth[use,0]).tolist())
    for j,k in runs(unavailable):
        use = ids[j:k]
        result[("unavailable",int(route),j)] = dict(rows=use.tolist(), xyz=p[use].tolist(), end=k)
    return result


def match_route(data, fields):
    labels, p = data["labels"], data["points"]
    by_method = {m:{} for m in fields if m != "ref"}
    for route in np.unique(labels[labels[:,0] == 5,2]):
        ids = np.flatnonzero((labels[:,0] == 5) & (labels[:,2] == route))
        for m in by_method:
            by_method[m].update(events(fields[m],fields["ref"],route,ids,p))
    return by_method


def nearest_lamps(scene, points):
    static = [s for s in scene.scene["sources"] if s["channels"]["objects"] and s["channels"]["direct"]]
    if not static:
        return [None]*len(points)
    centers = [s["emitter"].get("center") if s["emitter"]["kind"] != "tube" else
               np.add(s["emitter"]["start"],s["emitter"]["end"])*.5 for s in static]
    distance, ids = cKDTree(centers).query(points)
    lights = [None]*len(points)
    for i in np.unique(ids):
        s = static[i]
        ii = np.flatnonzero(ids == i)
        isolated = dict(scene.scene, sources=[s], environment=dict(directional=None,dome=None))
        v = bg.illuminate(scene.g,isolated,scene.cookies,points[ii])[:,0]@ag.Y*.2820947918e-4
        for j, dc in zip(ii,v):
            lights[j] = dict(id=s["id"], distance=float(distance[j]), dc=float(dc))
    return lights


def receiving_corners(record):
    return {(s["level"], s.get("visibleMask"), s.get("withBase"))
            for s in record["trace"]["levels"] if s.get("mix",0) > 0}


def heldout(scene, readers, data):
    p, labels = data["points"], data["labels"]
    results = []
    for route in np.unique(labels[labels[:,0] == 5,2]):
        q = p[(labels[:,0] == 5) & (labels[:,2] == route)]
        axis = bg.unit(q[-1]-q[0])
        across = np.cross([0,0,1],axis)
        for phase in (1,-1):
            shifted = q+phase*(2.75*axis+3.25*across)+[0,0,1.75]
            ok = np.array([scene.valid(x) for x in shifted])
            joined = np.array([clear and scene.visible(a,b) for a,b,clear in zip(shifted[:-1],shifted[1:],ok[:-1]&ok[1:])])
            for lo, hi in runs(joined):
                if hi-lo >= 2:
                    results.append((int(route), phase, lo, shifted[lo:hi+1]))
    if not results:
        return [], {}
    all_points = np.vstack([p for _,_,_,p in results])
    truth = ag.metrics(scene.trace(all_points))[:, :10]
    values = {name:av.sample_metrics(reader,all_points) for name,reader in readers.items()}
    rows = []
    offset = 0
    totals = {name:dict(up=0,down=0,spike=0,switches=0) for name in values}
    for route,phase,lo,points in results:
        selection = slice(offset,offset+len(points))
        offset += len(points)
        row = dict(route=route,phase=phase,firstFrame=lo,points=points.tolist(),
                   reference=truth[selection,0].tolist(), fields={})
        for name, field in values.items():
            dc = field[selection,0]
            signs, spikes, na = windows(dc,truth[selection,0])
            totals[name]["up"] += int((signs > 0).sum())
            totals[name]["down"] += int((signs < 0).sum())
            totals[name]["spike"] += int(spikes.sum())
            totals[name]["switches"] += int((na[1:] != na[:-1]).sum())
            row["fields"][name] = [float(x) if np.isfinite(x) else None for x in dc]
        rows.append(row)
    return rows, totals


def audit(payload):
    name, args, manifest = payload
    start = time.perf_counter()
    files = bg.bsp.archive_view()
    dest = args.output/name
    dest.mkdir(exist_ok=True)
    archive = args.archive
    if args.rebaked and (args.rebaked/name/"audit.json").exists():
        archive = args.rebaked
    meta = cb.checked(archive/name,manifest)
    data = sr.load_rows(archive/name)
    scene = ag.Scene(name,args.root,archive/"maps",files,None,manifest)
    sidecar = archive/"maps"/name/"lighting/grid.sh1"
    layer = cpu.load(sidecar,scene.identity,scene.layout,scene.coarse,meta["settings"]) if meta["settings"] else None
    if meta["settings"] and layer is None:
        raise ValueError("bad layer "+name)
    reader = scene.reader(layer)
    fields = dict(zip(("base","fine"),ag.metrics(data["grid"]).transpose(1,0,2)))
    fields["ref"] = ag.metrics(data["ref"])
    p = data["points"]
    delta = abs(fields["fine"][:,:10]-fields["ref"][:,:10])-abs(fields["base"][:,:10]-fields["ref"][:,:10])
    worse = np.flatnonzero(delta[:,0] > 1e-6)
    groups = {}
    for tag, sl in (("DC",slice(0,1)),("RGB",slice(1,4)),("normals",slice(4,10))):
        base = abs(fields["base"][:,sl]-fields["ref"][:,sl]).max(1)
        fine = abs(fields["fine"][:,sl]-fields["ref"][:,sl]).max(1)
        degradation = fine-base
        groups[tag] = [dict(row=int(i),xyz=p[i].tolist(),base=float(base[i]),fine=float(fine[i]),
                            delta=float(degradation[i])) for i in
                       np.argsort(np.nan_to_num(degradation,nan=-np.inf))[-10:][::-1] if degradation[i] > 1e-6]
    route = match_route(data,fields)
    events_out = []
    for key in sorted(route["base"].keys() | route["fine"].keys()):
        base, fine = route["base"].get(key),route["fine"].get(key)
        status = "matched" if base and fine else "new" if fine else "removed"
        if base and fine and base.get("end") != fine.get("end"):
            status = "resized"
        chosen = fine or base
        events_out.append(dict(kind=key[0],route=key[1],frame=key[2],status=status,base=base,fine=fine,
                               rows=chosen["rows"],xyz=chosen["xyz"]))
    to_trace = [i for ev in events_out for i in ev["rows"]]
    to_trace.extend(r["row"] for group in groups.values() for r in group)
    ix = np.unique(np.r_[worse,np.array(to_trace,int)])
    lamps = nearest_lamps(scene,p[ix])
    dense = {}
    for i in range(0,len(ix),64):
        batch = ix[i:i+64]
        values, disk = av.dense_reference(scene,p[batch])
        dense.update(zip(batch,zip(values,disk)))
    selected = []
    for i,lamp in zip(ix, lamps):
        trace = {}
        val = reader.sample(p[i],details=trace)
        expect = data["grid"][i,1]
        np.testing.assert_allclose(np.full(31,np.nan) if val is None else val[:27],
                                   expect if val is None else expect[:27], rtol=1e-9, atol=1e-7)
        steps = trace["levels"]
        level = max((s["level"] for s in steps if s.get("mix",0) > 0),default=-1)
        dense_value, disk = dense[i]
        selected.append(dict(row=int(i),xyz=p[i].tolist(),label=data["labels"][i].tolist(),
                             dcWorse=bool(delta[i,0] > 1e-6),
                             values={k:f[i,:10].tolist() if np.isfinite(f[i,0]) else None for k,f in fields.items()},
                             disk4=fields["ref"][i,10:].tolist(),parts=data["parts"][i].tolist(),
                             dense=dense_value.tolist(),diskDense=float(disk),nearest=lamp,selected=level,trace=trace))
    with gzip.open(dest/"frames.jsonl.gz","wt",encoding="utf-8") as f:
        for frame in selected:
            f.write(cpu.encode(frame).decode()+"\n")
    frames = dict(zip(ix, selected))
    for ev in events_out:
        if ev["kind"] == "unavailable":
            continue
        records = [frames[i] for i in ev["rows"]]
        ref = np.array([r["values"]["ref"][0] for r in records])
        dense_dc = np.array([r["dense"][0] for r in records])
        ev["referenceStep"] = np.diff(ref).tolist()
        ev["denseStep"] = np.diff(dense_dc).tolist()
        ev["denseDiskStep"] = np.diff([r["diskDense"] for r in records]).tolist()
        ev["supportChange"] = any(receiving_corners(r) != receiving_corners(records[0])
                                  for r in records[1:])
    (dest/"events.json").write_bytes(cpu.encode(events_out))
    with (dest/"routes.csv").open("w",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=["map","route","frame","row","xyz","base","fine","ref"])
        writer.writeheader()
        writer.writerows(route_rows(name,data["labels"],p,fields))
    summary = dict(inputs=scene.identity, files=meta["files"], audit=digest(archive/name/"audit.json"),
                   points=len(p),dcWorse=len(worse),dense=len(ix),counts={})
    for method, values in route.items():
        summary["counts"][method] = {kind:sum(k[0] == kind for k in values)
                                     for kind in ("up","down","spike","unavailable")}
        summary["counts"][method]["switches"] = sum(int(key[2] > 0)+
             int(ev["end"] < (data["labels"][:,2] == key[1]).sum())
             for key,ev in values.items() if key[0] == "unavailable")
    summary["worst"] = groups
    if args.screen and layer:
        obj = json.loads(sidecar.read_bytes())
        obj.pop("sha256")
        path = dest/"screened.sh1"
        trial = scene.reader(cpu.load(sidecar,scene.identity,scene.layout,scene.coarse,meta["settings"]))
        stamp = time.perf_counter()
        rejected = av.screen(scene,trial,obj,ag.PILOTS.get(name,[]))
        path.write_bytes(ag.pack(obj))
        filtered = cpu.load(path,scene.identity,scene.layout,scene.coarse,meta["settings"])
        if filtered is None:
            raise ValueError("screened layer did not validate")
        candidate = scene.reader(filtered)
        summary["screen"] = dict(rejected=rejected,seconds=time.perf_counter()-stamp,sha=digest(path),
                                 before=sidecar.stat().st_size,after=path.stat().st_size)
        if rejected:
            vals = ag.metrics(cm.samples(scene,candidate,p,cm.Packet(scene,args.dll))[0][:,1])
        else:
            vals = fields["fine"]
        paired = abs(vals[:,0]-fields["ref"][:,0])-abs(fields["base"][:,0]-fields["ref"][:,0])
        summary["screen"].update(dcWorse=int((paired>1e-6).sum()),dcBetter=int((paired< -1e-6).sum()),
                                 supported=int(np.isfinite(vals[:,0]).sum()))
        found = match_route(data,dict(screened=vals,ref=fields["ref"]))["screened"]
        summary["screen"]["counts"] = {kind:sum(k[0] == kind for k in found)
                                       for kind in ("up","down","spike","unavailable")}
        summary["screen"]["changedSpikes"] = [list(key[1:]) for key in
              sorted(found.keys() ^ route["fine"].keys()) if key[0] == "spike"]
        base_reader = scene.reader(None)
        tracks, shifted = heldout(scene,dict(base=base_reader,fine=reader,screened=candidate),data)
        (dest/"shifted.json").write_bytes(cpu.encode(tracks))
        summary["shifted"] = dict(tracks=len(tracks),points=sum(len(t["points"]) for t in tracks),counts=shifted)
    summary["seconds"] = time.perf_counter()-start
    (dest/"summary.json").write_bytes(cpu.encode(summary))
    return name,summary["dcWorse"],summary["counts"],round(summary["seconds"],2)


if __name__ == "__main__":
    parser = cp.options()
    parser.add_argument("--archive",type=Path,required=True)
    parser.add_argument("--rebaked",type=Path)
    parser.add_argument("--screen",action="store_true")
    parser.add_argument("--dll",type=Path)
    args = parser.parse_args()
    if (args.screen and not args.dll) or args.output.exists():
        parser.error("use a fresh output; screening requires the 08C segments DLL")
    cp.dispatch(audit,args)
