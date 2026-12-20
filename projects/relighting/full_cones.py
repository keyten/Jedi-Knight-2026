"""Keep complete SunArea rings when a dense patch exceeds the SH1 limit."""
import json
from unittest.mock import patch

import numpy as np

from . import adaptive_sun as sun
from .campaign_points import ag, cpu


def oversized(scene, cores):
    origin, step, dims = scene.layout
    end = origin+step*(dims-1)
    cells = sorted({tuple(q) for c in cores for q in c+cpu.RING*8
                    if np.all(q >= origin) and np.all(q+8 <= end)})
    frame = sun.cone(scene.scene["environment"]["directional"])
    counts = np.zeros(len(cells), int)
    for j, _ in sun.candidates(scene.g.tri.astype(float), np.array(cells)+4, frame[0],
                               np.linalg.norm(frame[1])+1e-6):
        counts[j] += 1
    bad = {q for q, n in zip(cells, counts) if n > cpu.MAX_TRIANGLES}
    return [c for c in cores if any(tuple(q) in bad for q in c+cpu.RING*8)], int(counts.max())


def rebuild(scene, temp, cfg, reader, stats):
    if (stats[-1]["sunCells"] or not stats[-1]["accepted"]
            or not scene.scene["environment"]["directional"]):
        return reader, stats
    data = json.loads(temp.read_bytes())
    rejected, peak = oversized(scene, data["levels"][-1][1])
    if not rejected:
        raise ValueError("increase memory budget for the full sun cone")
    # Replay the accepted cores only. Rebuilding their stencils removes all
    # orphan vertices without removing shared nodes or truncating a ray list.
    admitted = {h:[tuple(q) for q in cells if h!=8 or q not in rejected]
                for h,cells in data["levels"]}
    cfg["peakCandidates"] = peak
    cfg["omittedSunCores"] = rejected
    def replay_cores(scene,reader,candidates,h,cfg):
        if h != 8 or not cfg.get('shadowChildren'):
            cpu.require(set(admitted[h]).issubset(candidates))
        return admitted[h], {}

    with patch.object(ag,"select",replay_cores):
        reader, rebuilt = ag.build(scene,temp,cfg,allow_shadow_children=False)
    cpu.require(not admitted[8] or rebuilt[-1]["sunCells"] > 0)
    for old, new in zip(stats, rebuilt):
        cpu.require(len(admitted[new["step"]])==new["accepted"])
        for key in ("accepted","sunCells","nodes","bytes"):
            old[key] = new[key]
    return reader, stats
