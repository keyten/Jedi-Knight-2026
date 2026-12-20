"""Conservative local triangle lists for the four direct disk rays of bake_grid."""
import numpy as np
from scipy.spatial import cKDTree

from . import bake_grid as bg, adaptive_reader as cpu


def rays(sun):
    axis = bg.unit(np.array(sun["toEmitter"]))
    u = bg.unit(np.cross(axis, [1, 0, 0] if abs(axis[0]) < .9 else [0, 1, 0]))
    v = np.cross(axis, u)
    r = np.tan(np.radians(sun["diameterDegrees"]*.5))/np.sqrt(2)
    return bg.unit(axis+r*np.array([u, -u, v, -v]))


def candidates(tri, centers, direction):
    # Project both AABBs onto axes perpendicular to the ray. A forward hit
    # requires overlap on both axes and nonnegative relative depth.
    u = bg.unit(np.cross(direction, [1, 0, 0] if abs(direction[0]) < .9 else [0, 1, 0]))
    axes = np.array([u, np.cross(direction, u), direction])
    p = centers @ axes.T
    half = 4*abs(axes).sum(1)+.01
    vertices = tri @ axes.T
    low = vertices.min(1)-half
    high = vertices.max(1)+half
    mid = (low[:, :2]+high[:, :2])*.5
    radius = (high[:, :2]-low[:, :2]).max(1)*.5
    tree = cKDTree(p[:, :2])
    for i, group in enumerate(tree.query_ball_point(mid, radius+.001, p=np.inf)):
        for j in group:
            x, y, z = p[j]
            if (low[i, 0] <= x <= high[i, 0] and low[i, 1] <= y <= high[i, 1]
                    and z <= high[i, 2]):
                yield j, i


def edge_data(scene, cores):
    sun = scene.scene["environment"]["directional"]
    if not cores or not sun:
        return None
    origin, step, dims = scene.layout
    end = origin+step*(dims-1)
    cells = sorted({tuple(q.tolist()) for c in cores for q in c+cpu.RING*8
                    if np.all(q >= origin) and np.all(q+8 <= end)})
    centers = np.array(cells)+4
    directions = rays(sun)
    weights = sun["directNormalLux"]/(4*(directions @ bg.unit(np.array(sun["toEmitter"]))))
    flux = weights[:, None]*sun["colorY1"]
    sh = (bg.kernel(directions)[:, :9, None]*flux[:, None, :]).reshape(4, 27)
    groups = [set() for _ in cells]
    tri = scene.g.tri.astype(float)
    for d in directions.astype("f").astype(float):
        for j, i in candidates(tri, centers, bg.unit(d)):
            groups[j].add(i)
    # Keep the entire ring or retain normal SH interpolation. Never truncate
    # a list of occluders or introduce a seam between adjacent cells.
    if max(map(len, groups)) > cpu.MAX_TRIANGLES:
        return None
    ids = sorted(set().union(*groups))
    index = {t:i for i,t in enumerate(ids)}
    return dict(version=1, rays=np.hstack((directions, sh)).astype("f").tolist(),
                triangles=[tri[t].ravel().tolist()+[int(scene.g.sky[t])] for t in ids],
                cells=[list(q)+[index[t] for t in sorted(group)] for q, group in zip(cells, groups)])
