"""Select support-refinement cells from standing receivers, independent of audit routes."""
from collections import Counter

import numpy as np

from . import adaptive_sun, campaign_points as cp, full_cones
from .campaign_points import ag, cpu
from .motion_repair import bake_vertices

MIN_SUPPORT = .25
STEPS = (64, 32, 16, 8)
PLAYER_MINS = np.array([-16., -16., -24.])
PLAYER_MAXS = np.array([16., 16., 40.])


def standing(space, point):
    """Conservative overlap with static solid BSP brushes, including bevel planes."""
    radius = np.linalg.norm(np.maximum(-PLAYER_MINS, PLAYER_MAXS))
    for normals, distances in space.nearby(point, radius):
        closest = np.where(normals < 0, PLAYER_MAXS, PLAYER_MINS)
        if np.max(distances + np.sum(normals * closest, axis=1)) <= 0:
            return False
    return True


def floor_receivers(world, scene, *, stride, phase, limit, seed):
    """Shared geometric inputs for support and within-cell light error ranking."""
    floor, _ = cp.floors(world, scene.g, scene.space, stride, phase, limit, seed)
    heads = floor + [0, 0, 24.25]
    return np.asarray([p for p in heads if standing(scene.space, p)]).reshape(-1, 3)


def cell_key(scene, point, h):
    origin, step, dims = scene.layout
    return tuple((origin + h * np.minimum(((point - origin) // h).astype(int),
                                          (step * (dims - 1)) // h - 1)).tolist())


def candidate_votes(scene, reader, points, max_step):
    """Assign a vote only where an actual regular stencil can restore support."""
    misses = []
    classes = Counter()
    for point in points:
        details = {}
        reader.sample(point, details=details)
        reason = details["result"]
        classes[reason] += 1
        if reason == "support":
            misses.append(point)
    if not misses:
        return {}, classes
    misses = np.array(misses)
    pending = np.arange(len(misses))
    votes = {}
    for h in STEPS:
        if h > max_step or not len(pending) or np.any(scene.layout[1] % h):
            continue
        keys = np.array([cell_key(scene, p, h) for p in misses[pending]])
        xyz, ids = np.unique((keys[:, None] + h * cpu.CORNERS).reshape(-1, 3),
                             axis=0, return_inverse=True)
        ids = ids.reshape(-1, 8)
        end = xyz.astype(float)
        keep = np.zeros(len(xyz), bool)
        fresh = []
        origin, step, _ = scene.layout
        for i, q in enumerate(xyz):
            node = reader.nodes.get(tuple(q))
            if node is not None:
                end[i], keep[i] = node[0], True
            elif np.any((q - origin) % step):
                fresh.append(i)
        if fresh:
            keep[fresh], offsets = ag.place(scene.space, scene.g, xyz[fresh])
            end[fresh] += offsets["delta"]
        unassigned = []
        for idx, key, slots in zip(pending, keys, ids):
            point = misses[idx]
            f = (point - key) / h
            weights = np.prod(np.where(cpu.CORNERS, f, 1 - f), axis=1)
            support = sum(weight for weight, slot in zip(weights, slots)
                          if weight > 0 and keep[slot] and scene.visible(point, end[slot]))
            if support >= MIN_SUPPORT:
                votes.setdefault((h, tuple(key.tolist())), []).append((idx, float(support)))
            else:
                unassigned.append(idx)
        pending = unassigned
    return votes, classes


def add_support(scene, data, votes, counts, budget, node_cap):
    """Append regular cells and guard stencils within an incremental byte budget."""
    cfg = data["settings"]
    original_cores = {h: set(map(tuple, cells)) for h, cells in data["levels"]}
    origin, step, dims = scene.layout
    end = origin + step * (dims - 1)
    known = {tuple(row[:3]) for row in data["nodes"]}
    initial_nodes = len(known)
    native = 160 * initial_nodes + 2048 * sum(map(len, original_cores.values()))
    available = min(budget, cfg["memory"] - native)
    chosen = {h: [] for h in STEPS}
    spent = 0
    ranked = sorted(votes, key=lambda k: (-len(votes[k]), -sum(s for _, s in votes[k]), k))
    if "edge" in data:
        fine = [q for h, q in ranked if h == 8 and q not in original_cores[8]]
        # The same complete sun occluder list is required in every new halo cell.
        rejected = set(full_cones.oversized(scene, fine)[0]) if fine else set()
    else:
        rejected = set()
    for h, key in ranked:
        if key in original_cores[h] or (h == 8 and key in rejected):
            continue
        extra = {tuple(q) for q in key + h * ag.STENCIL
                 if np.all(q >= origin) and np.all(q <= end) and np.any((q - origin) % step)}
        extra -= known
        charge = 2048 + 1024 * len(extra)
        if spent + charge > available or len(known) + len(extra) > node_cap:
            continue
        spent += charge
        known.update(extra)
        chosen[h].append(key)
    if not any(chosen.values()):
        return dict(classes=dict(counts), candidates=len(votes), cores=[], charge=0)
    if chosen[8] and "edge" in data:
        edge = adaptive_sun.edge_data(scene, sorted(original_cores[8].union(chosen[8])))
        cpu.require(edge is not None)
        data["edge"] = edge
    for level in data["levels"]:
        h = level[0]
        if chosen.get(h):
            bake_vertices(scene, data, chosen[h], h)
            level[1] = sorted(original_cores[h].union(chosen[h]))
    cfg["nodes"] = max(cfg["nodes"], len(data["nodes"]))
    return dict(classes=dict(counts), candidates=len(votes), charge=spent, nodes=len(data["nodes"])-initial_nodes,
                cores=[[h, key] for h in STEPS for key in chosen[h]],
                rejectedSun=len(rejected))
