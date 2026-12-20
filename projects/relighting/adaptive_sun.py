"""Conservative local triangle lists for the full directional disk."""
import numpy as np
from scipy.spatial import cKDTree

from . import bake_grid as bg, adaptive_reader as cpu


def cone(sun):
    axis = bg.unit(np.array(sun["toEmitter"]))
    u = bg.unit(np.cross(axis, [1, 0, 0] if abs(axis[0]) < .9 else [0, 1, 0]))
    v = np.cross(axis, u)
    r = np.tan(np.radians(sun["diameterDegrees"]*.5))
    return np.array([axis, r*u, r*v])


def rays(sun):
    axis, u, v = cone(sun)
    return bg.unit(axis+np.array([u, -u, v, -v])/np.sqrt(2))


def candidates(tri, centers, direction, radius=0.):
    # Project both AABBs onto axes perpendicular to the ray. A forward hit
    # requires overlap on both axes and nonnegative relative depth.
    u = bg.unit(np.cross(direction, [1, 0, 0] if abs(direction[0]) < .9 else [0, 1, 0]))
    axes = np.array([u, np.cross(direction, u), direction])
    p = centers @ axes.T
    half = 4*abs(axes).sum(1)+.01
    vertices = tri @ axes.T
    low = vertices.min(1)-half
    high = vertices.max(1)+half
    # A disk ray diverges at most slope * forward distance. Bound the latter
    # separately for every triangle using the backmost cell in the batch.
    near = p[:, 2].min()
    pad = radius*np.maximum(0., high[:, 2]-near)
    low[:, :2] -= pad[:, None]
    high[:, :2] += pad[:, None]
    mid = (low[:, :2]+high[:, :2])*.5
    search_radius = (high[:, :2]-low[:, :2]).max(1)*.5
    tree = cKDTree(p[:, :2])
    for i, group in enumerate(tree.query_ball_point(mid, search_radius+.001, p=np.inf)):
        for j in group:
            x, y, z = p[j]
            trim = radius*(z-near)
            if (low[i, 0]+trim <= x <= high[i, 0]-trim and low[i, 1]+trim <= y <= high[i, 1]-trim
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
    frame = cone(sun)
    for j, i in candidates(tri, centers, frame[0], np.linalg.norm(frame[1])+1e-6):
        groups[j].add(i)
    # Keep the entire ring or retain normal SH interpolation. Never truncate
    # a list of occluders or introduce a seam between adjacent cells.
    if max(map(len, groups)) > cpu.MAX_TRIANGLES:
        return None
    ids = sorted(set().union(*groups))
    index = {t:i for i,t in enumerate(ids)}
    return dict(version=1, cone=frame.ravel().tolist(), rays=np.hstack((directions, sh)).astype("f").tolist(),
                triangles=[tri[t].ravel().tolist()+[int(scene.g.sky[t])] for t in ids],
                cells=[list(q)+[index[t] for t in sorted(group)] for q, group in zip(cells, groups)])
