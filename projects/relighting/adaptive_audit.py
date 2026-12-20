"""Independent holdouts and seam pairs for the 08A pilot."""
import argparse
from functools import partial
import json
from pathlib import Path
from unittest.mock import patch

import numpy as np

from .adaptive_grid import Scene, bg, cpu, metrics, verify


def quantiles(values):
    if not len(values):
        return None
    return np.percentile(values, [50, 95, 100], axis=0).round(8).tolist()


def errors(diff):
    return quantiles(np.column_stack([diff[:, 0], diff[:, 1:4], diff[:, 4:10],
                                      diff[:, 10:].mean(axis=1)]))


def seams(reader, depth, target):
    h, lookup = reader.levels[depth-1]
    pairs = []
    for key in sorted(lookup):
        q = np.array(key)
        if np.max(abs(q+h*.5-target)) > 12+2*h:
            continue
        for axis in bg.AXES:
            if tuple(q+h*axis) not in lookup:
                pairs.append((q+h*(.5+.5*axis), axis))
    diffs, residuals, single = [], [], 0
    for p, n in pairs[::max(1, len(pairs)//24)]:
        a = reader.sample(p-.001*n, depth)
        b = reader.sample(p+.001*n, depth)
        c = reader.sample(p-.001*n, depth-1)
        single += (a is None) != (b is None)
        if a is not None and b is not None:
            diffs.append(abs(metrics(a)[0]-metrics(b)[0]))
            if c is not None:
                residuals.append(abs(metrics(a)[0]-metrics(c)[0]))
    return dict(pairs=len(diffs), single=single, jump=quantiles(diffs), residual=quantiles(residuals))


def disk64(scene, p):
    sun = scene.scene["environment"]["directional"]
    if not sun:
        return np.zeros(len(p))
    axis = bg.unit(np.array(sun["toEmitter"]))
    u = bg.unit(np.cross(axis, [1, 0, 0] if abs(axis[0]) < .9 else [0, 1, 0]))
    v = np.cross(axis, u)
    i = np.arange(64)+.5
    a = i*2.399963229728653
    r = np.sqrt(i/64)*np.tan(np.radians(sun["diameterDegrees"]*.5))
    rays = bg.unit(axis+np.outer(r*np.cos(a), u)+np.outer(r*np.sin(a), v))
    hits, _ = scene.g.trace(np.repeat(p, 64, axis=0), np.tile(rays, (len(p), 1)))
    return scene.g.sky[hits].reshape(-1, 64).mean(axis=1)


def audit(scene, reader, target):
    target = np.array(target)
    points = [target]+list(target+np.random.default_rng(807).uniform(-12, 12, (64, 3)))
    p = np.array([q for q in points if scene.valid(q)], float)
    if not len(p):
        raise ValueError("empty pilot")
    truth = metrics(scene.trace(p))
    with patch.object(bg, "RAYS", 128), patch.object(bg, "samples", partial(bg.samples, rect_steps=4)):
        dense = metrics(scene.trace(p))
    disk_error = abs(truth[:, 10:].mean(axis=1)-disk64(scene, p))
    rows = []
    route = []
    for depth in range(len(reader.levels)+1):
        samples = [reader.sample(q, depth) for q in p]
        route.append([None if v is None else metrics(v).tolist() for v in samples])
        ok = np.array([v is not None for v in samples])
        diff = np.array([abs(metrics(v)-t) for v, t in zip(samples, truth) if v is not None])
        rows.append(dict(coverage=int(ok.sum()), error=errors(diff) if len(diff) else None,
                         target=metrics(samples[0]).tolist() if samples[0] is not None
                         and np.array_equal(p[0], target) else None,
                         seams=seams(reader, depth, target) if depth else None))
    return dict(center=target.tolist(), valid=len(p), quadrature=errors(abs(truth-dense)),
                diskQuadrature=quantiles(disk_error), points=p.tolist(),
                truth=truth.tolist(), samples=route,
                reference=truth[0].tolist() if np.array_equal(p[0], target) else None, rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--root", type=Path, default=Path("build/relighting/rooms4"))
    args = parser.parse_args()
    files = bg.bsp.archive_view()
    manifest = verify(args.root, files)
    for path in sorted(args.output.glob("*/lighting/grid.sh1")):
        name = path.parents[1].name
        summary = json.loads((path.parent/"build.json").read_bytes())
        scene = Scene(name, args.root, args.output, files, None, manifest)
        layer = cpu.load(path, scene.identity, scene.layout, scene.coarse, summary["settings"])
        if layer is None or bg.sha(path.read_bytes()) != summary["sidecar"]:
            raise ValueError("sidecar mismatch")
        reader = scene.reader(layer)
        summary["grid"] = scene.layout[1].tolist()
        summary["zones"] = [audit(scene, reader, p)
                            for p in json.loads(path.read_bytes())["settings"]["targets"]]
        routes = [{k: z.pop(k) for k in ("points", "truth", "samples")} for z in summary["zones"]]
        (path.parent/"routes.json").write_bytes(cpu.encode(routes))
        (path.parent/"audit.json").write_bytes(cpu.encode(summary))
        print(name, summary["seconds"], flush=True)


if __name__ == "__main__":
    main()
