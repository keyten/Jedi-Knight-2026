"""Opt-in transport for verified convex, extruded BSP tube walls."""
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import bake_grid as bg


def settings(ids, glass=None):
    return dict(algorithm="facet-solid-angle-v1", ids=sorted(ids),
                glass=glass,
                code=bg.sha(Path(__file__).read_bytes()), baker=bg.sha(Path(bg.__file__).read_bytes()))


@dataclass
class Wall:
    axis: np.ndarray
    length: float
    vertices: np.ndarray
    tangent: np.ndarray
    normal: np.ndarray
    width: np.ndarray
    first: int
    facets: np.ndarray
    scale: float


def bind(g, source):
    """Require a closed convex prism with exactly two triangles per panel per band."""
    e, o = source["emitter"], source["origin"]
    face = g.faces.get(o.get("surface"))
    if e["kind"] != "tube" or not face or face[2] != o.get("shader"):
        return None
    first, stop, _ = face
    axis = np.subtract(e["end"], e["start"])
    length = np.linalg.norm(axis)
    if length <= 0:
        return None
    axis = axis/length
    t = g.tri[first:stop].astype(float)-e["start"]
    h = t@axis
    radial = t-h[..., None]*axis
    # Cluster only float32 roundoff in the cross-section and axial levels.
    eps = max(1e-6, np.spacing(np.abs(g.tri[first:stop]).max())*3)
    if eps > .002*e["radius"]:
        return None

    def cluster(a):
        centers, labels = [], []
        for x in a.reshape(-1, a.shape[-1]):
            j = next((i for i, c in enumerate(centers) if np.linalg.norm(c-x) <= eps), len(centers))
            if j == len(centers):
                centers.append(x)
            labels.append(j)
        return np.array(centers), np.reshape(labels, h.shape)

    v, idx = cluster(radial)
    z, band = cluster(h[..., None])
    count = len(v)
    radii = np.linalg.norm(v, axis=1)
    if (count < 8 or count > 64 or radii.min() < .75*e["radius"] or
            radii.max() > 1.5*e["radius"] or radii.max() > 1.12*radii.min() or
            z.min() > eps or z.max() < length-eps or len(t) != 2*count*(len(z)-1)):
        return None
    order = np.argsort(np.arctan2(v@np.cross(axis, v[0]), v@v[0]))
    v, idx = v[order], np.argsort(order)[idx]
    band = np.argsort(np.argsort(z[:, 0]))[band]
    edge = np.roll(v, -1, axis=0)-v
    width = np.linalg.norm(edge, axis=1)
    tangent = edge/width[:, None]
    normal = np.cross(tangent, axis)
    if (width.max() > radii.min() or
            np.any(bg.dot(v, normal) <= 0) or
            np.any(bg.dot(np.roll(tangent, -1, axis=0), normal) >= 0)):
        return None
    panels = {}
    facets = []
    for corners, levels in zip(idx, band):
        a, b = np.unique(corners), np.unique(levels)
        if len(a) != 2 or len(b) != 2 or b[1]-b[0] != 1:
            return None
        k = a[1] if a[1]-a[0] == count-1 else a[0]
        if (k+1) % count not in a:
            return None
        facets.append(k)
        tri = set(zip(corners, levels))
        if len(tri) != 3:
            return None
        panels.setdefault((k, b[0]), []).append(tri)
    for pair in panels.values():
        if len(pair) != 2:
            return None
        diagonal = pair[0] & pair[1]
        if len(diagonal) != 2 or any(len(set(x)) != 2 for x in zip(*diagonal)):
            return None
    # Conserve authored lateral power. Mean far-field projected width is perimeter/pi.
    return Wall(axis, length, v, tangent, normal, width, first, np.array(facets),
                2*np.pi*e["radius"]/width.sum())


class Filter:
    """Additional shadow geometry omitted from the legacy solid BVH."""
    def __init__(self, world, glass):
        groups = [[], []]
        self.materials = {}
        for i in range(world.world_first, world.world_first+world.world_surface_count):
            s = world.surfs[i]
            j = s["shader"]
            if (world.shader_sflags[j] & (bg.bsp.SURF_SKY | 0x200000) or
                    not world.shader_cflags[j] & bg.bsp.CONTENTS_TRANSLUCENT):
                continue
            idx = world.surface_triangles(i)
            t = world.patch_triangles(i) if s["type"] == 2 else (
                world.verts["xyz"][idx] if idx is not None else None)
            if t is None or not len(t):
                continue
            name = world.shader_names[j]
            groups[int(bool(glass) and name == glass["shader"])].append(t)
            self.materials[i] = name
        self.layers = []
        for index, group in enumerate(groups):
            if group:
                geo = bg.Geometry.__new__(bg.Geometry)
                geo.tri = np.concatenate(group).astype("f")
                geo.scene = bg.EmbreeScene()
                geo.mesh = bg.TriangleMesh(geo.scene, geo.tri)
                a, b, c = geo.tri.transpose(1, 0, 2)
                geo.normal = bg.unit(np.cross(b-a, c-a))
                self.layers.append((geo, glass["transmission"] if index else 0.))

    def transmission(self, p, d, dist):
        value = np.ones(len(p))
        for geo, factor in self.layers:
            hit, t = geo.trace(p, d)
            value[(hit >= 0) & (t < dist)] *= factor
        return value


def configure(g, scene, config):
    if config != settings(config["ids"], config["glass"]):
        raise ValueError("stale tube transport settings")
    g.filter = Filter(g.world, config["glass"])
    sources = {s["id"]: s for s in scene["sources"]}
    g.walls = {}
    for key in config["ids"]:
        wall = bind(g, sources[key])
        if wall is None:
            raise ValueError("unverified migrated tube "+key)
        g.walls[key] = wall


def integrate(g, wall, source, p, normals, *, fixed=None):
    """Integrate dOmega = d(azimuth) d(sin elevation) on front-facing panels."""
    bounce = normals is not None
    out = np.zeros((len(p), 3) if bounce else (len(p), 15, 3))
    e = source["emitter"]
    v = p-e["start"]
    z = v@wall.axis
    radial = v-z[:, None]*wall.axis
    near = np.linalg.norm(v-np.clip(z, 0, wall.length)[:, None]*wall.axis, axis=1)
    gain = e["luminanceNits"]*wall.scale*np.maximum(0, 1-(near/source["rangeWorld"])**4)**2
    gap = radial@wall.normal.T-bg.dot(wall.vertices, wall.normal)
    rows, faces = np.nonzero((gap > 0) & (gain[:, None] > 0))
    # More samples when a facet or the axial interval spans a large angle.
    for begin in range(0, len(rows), 1024):
        i, k = rows[begin:begin+1024], faces[begin:begin+1024]
        a = gap[i, k]
        x = bg.dot(wall.vertices[k]-radial[i], wall.tangent[k])
        lo = np.arctan2(x, a)
        span = np.arctan2(x+wall.width[k], a)-lo
        r = np.hypot(a, np.maximum(x, -x-wall.width[k]).clip(0))
        angle = np.arctan2(wall.length-z[i], r)+np.arctan2(z[i], r)
        nx = np.clip(np.ceil(span*5), 1, 16).astype(int)
        ny = np.clip(np.ceil(angle*7), 4, 24).astype(int)
        if fixed:
            nx[:], ny[:] = fixed
        n = nx*ny
        j = np.repeat(np.arange(len(n)), n)
        u = np.arange(len(j))-np.repeat(np.cumsum(n)-n, n)
        f, q = k[j], i[j]
        phi = lo[j]+span[j]*((u//ny[j]+.5)/nx[j])
        horizontal = a[j]/np.cos(phi)
        bottom, top = -z[q], wall.length-z[q]
        low = bottom/np.hypot(horizontal, bottom)
        ds = top/np.hypot(horizontal, top)-low
        # Stagger adjacent strips so a horizontal shadow edge does not cross
        # every stratum at once. Keep the two end strata centered.
        phase = ((f*5+u//ny[j]*3) % 8-3.5)/8
        row = u%ny[j]
        shift = np.where((row > 0) & (row < ny[j]-1), phase, 0.) if not fixed else 0.
        sine = low+ds*((row+.5+shift)/ny[j])
        flat = np.sin(phi)[:, None]*wall.tangent[f]-np.cos(phi)[:, None]*wall.normal[f]
        d = flat*np.sqrt(np.maximum(0, 1-sine*sine))[:, None]+sine[:, None]*wall.axis
        # No endpoint bias. Only the actual first triangle on this same planar
        # strip can be the target. The verified prism intersects its plane once.
        hit, distance = bg.visibility(g, p[q], d)
        local = hit-wall.first
        ok = ((local >= 0) & (local < len(wall.facets)) &
              (wall.facets[local.clip(0, len(wall.facets)-1)] == f))
        weight = span[j]*ds/n[j]*gain[q]*ok
        if getattr(g, "filter", None):
            weight[ok] *= g.filter.transmission(p[q[ok]], d[ok], distance[ok])
        if bounce:
            values = (weight*np.maximum(0, bg.dot(normals[q], d))/np.pi)[:, None]
        else:
            values = (bg.kernel(d)*weight[:, None])[:, :, None]
        np.add.at(out, i, np.add.reduceat(values, np.cumsum(n)-n)*source["colorY1"])
    return out
