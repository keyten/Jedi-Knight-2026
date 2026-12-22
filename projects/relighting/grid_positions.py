"""Geometric validation of RBSP grid origins. No lighting inputs."""
import numpy as np

from tools.rend2.relight_probe import bspdata as bsp

POSITION = np.dtype([("delta", "<f4", 3), ("reason", "<u4")])
AXES = np.vstack((np.eye(3), -np.eye(3)))


class Space:
    def __init__(self, lumps, flags):
        def table(i, width):
            return np.frombuffer(lumps[i], "<i4").reshape(-1, width)

        self.planes = np.frombuffer(lumps[2], "<f4").reshape(-1, 4).astype(float)
        self.nodes = table(3, 9)
        self.leaves = table(4, 12)
        self.refs = table(6, 1).ravel()
        sides = table(9, 3)[:, 0]
        self.brushes = [self.planes[sides[i:i+n]] if flags[s] & bsp.CONTENTS_SOLID else None
                        for i, n, s in table(8, 3)]

    def leaf(self, p):
        i = 0
        while i >= 0:
            plane, front, back = self.nodes[i, :3]
            v = self.planes[plane]
            i = front if v[:3] @ p >= v[3] else back
        return self.leaves[~i]

    def nearby(self, p, radius):
        # Visit both children on a split, including brushes outside the origin leaf.
        stack, refs = [0], set()
        while stack:
            i = stack.pop()
            if i < 0:
                first, count = self.leaves[~i, 10:]
                refs.update(self.refs[first:first+count])
                continue
            plane, front, back = self.nodes[i, :3]
            v = self.planes[plane]
            distance = v[:3] @ p - v[3]
            if distance >= -radius:
                stack.append(front)
            if distance <= radius:
                stack.append(back)
        for i in sorted(refs):
            planes = self.brushes[i]
            if planes is not None:
                yield planes[:, :3], planes[:, :3] @ p - planes[:, 3]


def open_segment(brushes, delta):
    # Clip the open segment against each convex solid. An endpoint-only
    # test misses a partition thinner than the displacement.
    for normals, distance in brushes:
        slope = normals @ delta
        if np.any((distance > 0) & (distance+slope > 0)):
            continue
        lo, hi = 0., 1.
        for a, b in zip(distance, slope):
            if b > 0:
                hi = min(hi, -a/b)
            elif b < 0:
                lo = max(lo, -a/b)
        if hi > 1e-6 and lo <= hi:
            return False
    return True


def place(space, geometry, points, *, reasons=None):
    keep = np.zeros(len(points), bool)
    records = np.zeros(len(points), POSITION)
    # Reverse rays also catch tessellated faces without a matching brush.
    p = np.repeat(points, 6, axis=0)
    axes = np.tile(AXES, (len(points), 1))
    hits, t = geometry.trace(p+axes, -axes)
    contacts = (abs(t-1) <= .01).reshape(-1, 6)
    for j, point in enumerate(points):
        brushes = list(space.nearby(point, 2.01))
        if any(d.max() < -1e-6 for _, d in brushes):
            if reasons is not None:
                reasons[j] = "inside-solid-brush"
            continue
        normals = [n[d.argmax()] for n, d in brushes if d.max() <= .01]
        for hit in hits.reshape(-1, 6)[j, contacts[j]]:
            normals.extend((geometry.normal[hit], -geometry.normal[hit]))
        cluster, area = space.leaf(point)[:2]
        if not normals:
            keep[j] = cluster >= 0 and area >= 0
            if reasons is not None:
                reasons[j] = "free" if keep[j] else "invalid-leaf"
            continue
        # A valid direction must lead into open space for two units. Never
        # choose between opposing free sides of a sheet by light or clearance.
        directions = np.vstack((normals, AXES))
        directions = directions[np.linalg.norm(directions, axis=1) > .99]
        directions = directions[np.sort(np.unique(directions.round(6), axis=0, return_index=True)[1])]
        _, back = geometry.trace(point+2*directions, -directions)
        _, forward = geometry.trace(point+.01*directions, directions)
        candidates = []
        for v, a, b in zip(directions, back, forward):
            if a < 1.999 or b < 1.99 or not open_segment(brushes, 2*v):
                continue
            if not any(n @ v > .01 for n in normals):
                continue
            far = space.leaf(point+2*v)
            if far[0] < 0 or far[1] < 0:
                continue
            for length in (1., .5):
                q = point+length*v
                leaf = space.leaf(q)
                if leaf[0] >= 0 and leaf[1] == far[1] and all(
                        (d+n@(length*v)).max() > .125 for n, d in brushes):
                    candidates.append((v, length, leaf[1]))
                    break
        if not candidates or len({c[2] for c in candidates}) != 1:
            if reasons is not None:
                reasons[j] = "no-connected-displacement" if not candidates else "ambiguous-area"
            continue
        if cluster >= 0 and area != candidates[0][2]:
            if reasons is not None:
                reasons[j] = "changed-area"
            continue
        vectors = np.array([c[0] for c in candidates])
        if (vectors @ vectors.T < -1e-5).any():
            if reasons is not None:
                reasons[j] = "ambiguous-side"
            continue
        v, length, _ = candidates[0]
        records[j] = (v*length, 1 if any(n @ v > .99999 for n in normals) else 2)
        keep[j] = True
        if reasons is not None:
            reasons[j] = "relocated"
    return keep, records
