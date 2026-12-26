"""Independent area integral on the verified panels. No production angular weights."""
from functools import lru_cache

import numpy as np

from . import bake_grid as bg


@lru_cache(None)
def gauss(n):
    return np.polynomial.legendre.leggauss(n)


def area(g, wall, source, p, normals, *, nx=6, nz=64):
    e = source["emitter"]
    axis = wall.axis
    delta = p-e["start"]
    height = delta@axis
    dist = np.linalg.norm(delta-height.clip(0, wall.length)[:, None]*axis, axis=1)
    falloff = np.maximum(0, 1-(dist/source["rangeWorld"])**4)**2
    out = np.zeros((len(p), 3) if normals is not None else (len(p), 15, 3))
    # Product Gauss quadrature in stretched plane coordinates. The sinh
    # substitution concentrates area samples around the nearest point.
    gx, wx = gauss(nx)
    gz, wz = gauss(nz)
    depth = delta@wall.normal.T-bg.dot(wall.vertices, wall.normal)
    rows, cols = np.nonzero((depth > 0) & (falloff[:, None] > 0))
    batch = max(1, 32768//(nx*nz))
    for start in range(0, len(rows), batch):
        i, k = rows[start:start+batch], cols[start:start+batch]
        h = depth[i, k, None]
        left = bg.dot(wall.vertices[k]-delta[i], wall.tangent[k])[:, None]
        a, b = np.arcsinh(left/h), np.arcsinh((left+wall.width[k, None])/h)
        u = (a+b)/2+(b-a)/2*gx
        x = h*np.sinh(u)
        dx = h*np.cosh(u)*(b-a)/2*wx
        r = np.hypot(h, x)
        c, d = np.arcsinh(-height[i, None]/r), np.arcsinh((wall.length-height[i, None])/r)
        v = (c+d)[..., None]/2+(d-c)[..., None]/2*gz
        z = r[..., None]*np.sinh(v)
        dz = r[..., None]*np.cosh(v)*(d-c)[..., None]/2*wz
        flat = x[..., None]*wall.tangent[k, None]-h[..., None]*wall.normal[k, None]
        rays = (flat[:, :, None]+z[..., None]*axis).reshape(-1, 3)
        length = np.linalg.norm(rays, axis=1)
        rays /= length[:, None]
        q = np.repeat(i, nx*nz)
        hit, t = g.trace(p[q], rays)
        visible = ((hit >= wall.first) & (hit < wall.first+len(wall.facets)) &
                   (abs(t-length) < 2e-5*(length+1)))
        weight = (dx[..., None]*dz*h[..., None]).ravel()/length**3*visible
        if getattr(g, "filter", None):
            weight *= g.filter.transmission(p[q], rays, length)
        if normals is None:
            values = (bg.kernel(rays)*weight[:, None])[:, :, None]
        else:
            values = (weight*np.maximum(0, bg.dot(normals[q], rays))/np.pi)[:, None]
        energy = values.reshape(len(i), nx*nz, *values.shape[1:]).sum(1)
        rgb = (falloff[i]*wall.scale*e["luminanceNits"])[:, None]*source["colorY1"]
        np.add.at(out, i, energy*(rgb if normals is not None else rgb[:, None]))
    return out
