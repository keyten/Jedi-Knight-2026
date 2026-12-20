"""Aggregate paired GridSunEdge SP captures and offline campaign comparisons."""
import argparse
import csv
import json
from pathlib import Path
import re

import numpy as np

from projects.relighting.adaptive_audit import disk64
from projects.relighting.campaign_points import ag, cpu, digest, write
from .grid_runtime_check import check, profile, read


def quant(values):
    return np.nanpercentile(values, [50, 95, 99, 100]).round(7).tolist()


def crossing(text):
    body = text.split("CROSS_BEGIN")[1].split("CROSS_END")[0]
    meters = {int(k):float(y) for k,y in re.findall(r"SceneMeter (\d+) 81 (\S+)", body)}
    rows = []
    for block in body.split("GridStart ")[1:]:
        frame, _, model, x, y, z = block.splitlines()[0].split()
        if model != "0" or x != "512":
            continue
        level = re.search(r"RefineSelected (-?\d+)", block)
        dc = re.search(r"GridSum \S+ (\S+)", block)
        check(level and dc, "unsupported player")
        rows.append([int(frame), float(x), float(y), float(z), int(level[1]), float(dc[1]), meters[int(frame)]])
    a = np.array(rows)
    check(len(rows) == len(meters) and (np.diff(a[:,0])==1).all(), "missing or duplicate frames")
    return a


def dense_disk(scene, points, n=256):
    sun = scene.scene["environment"]["directional"]
    axis = ag.bg.unit(np.array(sun["toEmitter"]))
    u = ag.bg.unit(np.cross(axis, [1, 0, 0] if abs(axis[0]) < .9 else [0, 1, 0]))
    v = np.cross(axis, u)
    i = np.arange(n)+.5
    phi = i*2.399963229728653
    radius = np.sqrt(i/n)*np.tan(np.radians(sun["diameterDegrees"]*.5))
    directions = ag.bg.unit(axis+np.outer(radius*np.cos(phi), u)+np.outer(radius*np.sin(phi), v))
    hit, _ = scene.g.trace(np.repeat(points, n, axis=0), np.tile(directions, (len(points), 1)))
    mask = scene.g.sky[hit].reshape(len(points), n)
    return mask.mean(1), (mask/(directions@axis)).mean(1)


def motion(root, rooms, campaign):
    a,b = [crossing(read(root/"crossing", case)) for case in ("cross","cross-edge")]
    np.testing.assert_array_equal(a[:,:5], b[:,:5])
    files = ag.bg.bsp.archive_view()
    manifest = ag.verify(rooms, files)
    scene = ag.Scene("t3_hevil", rooms, campaign/"maps", files, None, manifest)
    p = a[:,1:4]
    ref = ag.metrics(scene.trace(p))
    disk = ref[:,10:].mean(1)
    dense = disk64(scene, p)
    visibility, weighted = dense_disk(scene, p)
    sun = scene.scene["environment"]["directional"]
    # Y00 appears once in projection and once in DC reconstruction.
    dc = .2820947918**2*np.dot(sun["colorY1"], ag.Y)*sun["directNormalLux"]*1e-4
    cosine = 1/np.sqrt(1+np.tan(np.radians(sun["diameterDegrees"]*.5))**2/2)
    # Reuse all non-disk coefficients from the reference, including bounced sun.
    disk_only = dict(scene.scene, sources=[], environment=dict(directional=sun, dome=None))
    direct = ag.bg.illuminate(scene.g, disk_only, {}, p)[:,0]@ag.Y*.2820947918e-4
    np.testing.assert_allclose(direct, dc*disk/cosine, atol=1e-7)
    ref256 = ref[:,0]+dc*weighted-direct
    check(disk.min()==0 and disk.max()==1 and disk[-1]==0, "incomplete crossing")
    np.savetxt(root/"motion.csv", np.column_stack((a, b[:,5:], ref[:,0], disk, dense, visibility, ref256)), delimiter=",",
               header="frame,x,y,z,step,dcOff,hdrOff,dcOn,hdrOn,refDC,disk4,disk64,disk256,dc256", comments="", fmt="%.9g")
    result = dict(frames=len(a), minY=p[:,1].min(), maxY=p[:,1].max(), steps=np.unique(a[:,4]).tolist())
    result["visibilityJump"] = [quant(abs(np.diff(v))) for v in (disk,dense,visibility)]
    result["denseDCJump"] = quant(abs(np.diff(ref256)))
    for label, samples in zip(("off","on"),(a,b)):
        dc = samples[:,5]
        delta = abs(np.diff(np.log2(samples[:,6])))
        k = int(delta.argmax())
        result[label] = dict(jumpEV=quant(delta), maxFrame=int(a[k+1,0]), maxY=a[k+1,2],
                             jumpDC=quant(abs(np.diff(dc))), errorDC=quant(abs(dc-ref[:,0])), denseErrorDC=quant(abs(dc-ref256)),
                             deltaError=quant(abs(np.diff(dc-ref[:,0]))),
                             direction=[quant(v) for v in np.split(delta, [np.argmax(a[:,2])])])
    return result


def campaign_summary(folder, rows):
    random, lines = [], []
    for row in rows:
        if row["state"] != "active":
            continue
        path = folder/row["rooms"]/row["map"]/"samples.npz"
        with np.load(path) as d:
            n = int(row["free"])
            g = np.column_stack([d["ref"][:,0], d["off"][:,0], d["on"][:,0], d["dense"],
                                 *[d[k][:,10:].mean(1) for k in ("ref","off","on")]])
            random.append(g[:n][d["valid"][:n]])
            lines.extend(g[n:].reshape(-1,32,7))
    result = dict(routes=len(lines), jump64=quant(abs(np.diff(np.array(lines)[:,:,3],axis=1))))
    for sample, values in (("interior", np.vstack(random)), ("crossings", np.vstack(lines))):
        info = dict(n=len(values), supported=int(np.isfinite(values[:,1]).sum()))
        for i,label in enumerate(("ref","off","on")):
            info[label] = dict(dc=quant(abs(values[:,i]-values[:,0])),
                               denseError=quant(abs(values[:,i+4]-values[:,3])))
            if sample=="crossings":
                line = np.array(lines)
                # Separate real jumps from errors in increments. Never cross a route boundary.
                info[label].update(jump=quant(abs(np.diff(line[:,:,i],axis=1))),
                                   deltaError=quant(abs(np.diff(line[:,:,i]-line[:,:,0],axis=1))),
                                   diskJump=quant(abs(np.diff(line[:,:,i+4],axis=1))))
        result[sample] = info
    return result


def main(root, rooms, campaign):
    result = dict(sp=[],motion=motion(root, rooms, campaign))
    for i in range(1,4):
        pair = {}
        for case in ("fine","edge"):
            folder = root/f"run{i}"
            record = profile(folder, case)
            check(record["active"] and record["frames"]==240, "no active timing")
            record["log"] = digest(folder/case/"home/base/qconsole.log")
            record["bytes"] = int(re.search(r"GridRefine ready nodes=2690 bytes=(\d+)", read(folder,case))[1])
            pair[case] = record
        check(pair["edge"]["bytes"] > pair["fine"]["bytes"], "missing edge lists")
        result["sp"].append(pair)
    folder = root/"sun"
    with (folder/"maps.csv").open() as f:
        rows = list(csv.DictReader(f))
    for v in (4,5):
        selected = {r["map"]:r for r in rows if int(r["rooms"])<=v}
        check(len(selected)==34, "missing map")
        result[str(v)] = campaign_summary(folder, list(selected.values()))
    write(root/"sun.json",cpu.encode(result))
    print(json.dumps(result["motion"], indent=1), json.dumps(result["5"], indent=1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("root","rooms","campaign"):
        parser.add_argument(arg, type=Path)
    main(**vars(parser.parse_args()))
