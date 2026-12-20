"""Screen generated SH1 cores against local, unobstructed validation segments."""
from functools import partial
from unittest.mock import patch

import numpy as np

from . import adaptive_grid as ag
from . import adaptive_sun

THRESHOLD = .025


def dense_reference(scene, points, rays=128):
    """Denser single-bounce, sky and rectangle quadrature, with a separate disk check."""
    bg = ag.bg
    with patch.object(bg, "RAYS", rays), patch.object(bg, "samples", partial(bg.samples, rect_steps=4)):
        values = scene.trace(points)
    sun = scene.scene["environment"]["directional"]
    disk = np.zeros(len(points))
    if sun:
        axis, u, v = adaptive_sun.cone(sun)
        i = np.arange(rays)+.5
        r = np.sqrt(i/rays)
        a = 2.399963229728653*i
        directions = bg.unit(axis+np.outer(r*np.cos(a), u)+np.outer(r*np.sin(a), v))
        p = np.repeat(points, rays, axis=0)
        hit, _ = scene.g.trace(p, np.tile(directions, (len(points), 1)))
        masks = scene.g.sky[hit].reshape(-1, rays)
        disk = masks.mean(1)
        old = adaptive_sun.rays(sun)
        flux = np.asarray(sun["colorY1"])*sun["directNormalLux"]
        old_sh = (bg.kernel(old)[:, :9].T/(4*(old@axis)))[:, :, None]*flux
        new_sh = (bg.kernel(directions)[:, :9].T/(rays*(directions@axis)))[:, :, None]*flux
        # Re-evaluate positive directional irradiance after replacing only the direct disk.
        sh = values[:, :27].reshape(-1,9,3)
        sh += np.einsum("pr,krj->pkj", masks, new_sh)-np.einsum("pr,krj->pkj", values[:, 27:], old_sh)
    return ag.metrics(values)[:, :10], disk


def segments(scene, key, h):
    """Three phases per axis through the core and its one-cell halo."""
    origin, step, dims = scene.layout
    end = origin+step*(dims-1)
    coords = []
    for j, axis in enumerate(np.eye(3)):
        across = np.eye(3)[[(j+1)%3, (j+2)%3]]
        for phase in ((.33,.67), (.67,.33), (.5,.5)):
            p = key+h*(np.array(phase)@across)+np.arange(-.875*h, 1.875*h+.01, h/4)[:,None]*axis
            for a,b in zip(p[:-1], p[1:]):
                if (np.all(a >= origin) and np.all(b <= end)
                        and scene.visible(a,b)):
                    coords.append([a,b])
    if not coords:
        return np.empty((0, 3)), np.empty((0, 2), int)
    points, inv = np.unique(np.reshape(coords, (-1,3)), axis=0, return_inverse=True)
    return points, inv.reshape(-1,2)


def sample_metrics(reader, points):
    vectors = [reader.sample(p) for p in points]
    return ag.metrics(np.array([np.full(31, np.nan) if v is None else v for v in vectors]))[:, :10]


def rejects(before, after, reference, edges, threshold=THRESHOLD):
    """Require a shorter error step, preserve support and bound the error tradeoff."""
    supported = np.isfinite(before[:, 0])
    if not np.array_equal(supported, np.isfinite(after[:, 0])):
        return False
    b, a = abs(before-reference), abs(after-reference)
    i, j = edges.T
    both = supported[i] & supported[j]
    i, j = i[both], j[both]
    if not len(i):
        return False
    def error_steps(values):
        residual = values[:, 0]-reference[:, 0]
        return abs(residual[j]-residual[i])
    eb, ea = error_steps(before), error_steps(after)
    return (np.any((eb > threshold) & (ea <= threshold)) and
            not np.any((eb <= threshold) & (ea > threshold)) and
            np.max(ea) + threshold/4 < np.max(eb) and
            np.all(np.nanmax(a, axis=0) <= np.nanmax(b, axis=0)+threshold/4) and
            np.nanmean(a[:, 0]) <= np.nanmean(b[:, 0])+threshold/8)


def screen(scene, reader, data, protected=()):
    """Greedy leave-one-core-out checks on local probes, finest first."""
    rejected = []
    for level in range(len(data["levels"])-1, -1, -1):
        h, cores = data["levels"][level]
        lookup = reader.levels[level][1]
        for core in list(cores):
            key = np.array(core)
            if any(np.max(abs(np.asarray(p)-key-h*.5)) < h*1.5 for p in protected):
                continue
            p, edges = segments(scene, key, h)
            if not len(p):
                continue
            before = sample_metrics(reader, p)
            saved = {}
            for q in key+h*ag.cpu.RING:
                q = tuple(q)
                saved[q] = lookup[q]
                lookup[q] = [c for c in saved[q] if not np.array_equal(c,key)]
            after = sample_metrics(reader, p)
            if np.allclose(before, after, atol=1e-6, rtol=0, equal_nan=True):
                lookup.update(saved)
                continue
            reference = ag.metrics(scene.trace(p))[:, :10]
            if rejects(before, after, reference, edges):
                dense, _ = dense_reference(scene, p)
                if rejects(before, after, dense, edges):
                    cores.remove(core)
                    rejected.append([h, core])
                    continue
            lookup.update(saved)
    if rejected:
        # Restrict payloads to the union of the retained stencils, as required by grid.sh1.
        stencil = {tuple(q) for h, cores in data["levels"] for c in cores
                   for q in np.array(c)+h*ag.STENCIL}
        data["nodes"] = [row for row in data["nodes"] if tuple(row[:3]) in stencil]
        if "edge" in data:
            edge = adaptive_sun.edge_data(scene, data["levels"][3][1])
            if edge is None:
                del data["edge"]
            else:
                data["edge"] = edge
    return rejected
