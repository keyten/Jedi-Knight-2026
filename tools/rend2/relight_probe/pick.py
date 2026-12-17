"""Pick static world surfaces from an uncropped fxcam screenshot. See projects/relighting."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from .bspdata import Bsp


def ray(size, pixel, yaw, pitch, fov_x):
    width, height = size
    x, y = pixel
    if not (0 <= x < width and 0 <= y < height and 0 < fov_x < 180):
        raise ValueError("pixel outside screenshot or invalid horizontal FOV")
    y_rad, p = np.radians([yaw, pitch])
    forward = np.array([np.cos(y_rad)*np.cos(p), np.sin(y_rad)*np.cos(p), -np.sin(p)])
    right = np.array([np.sin(y_rad), -np.cos(y_rad), 0])
    up = np.cross(right, forward)
    scale = np.tan(np.radians(fov_x / 2)) / width
    d = forward + scale * ((2*x+1-width)*right + (height-2*y-1)*up)
    return d / np.linalg.norm(d)


def world_mesh(bsp):
    triangles, surfaces = [], []
    for i in range(bsp.world_first, bsp.world_first + bsp.world_surface_count):
        s = bsp.surfs[i]
        shader = s["shader"]
        if bsp.shader_sflags[shader] & 0x200000 or bsp.shader_nodraw(shader):
            continue
        indices = bsp.surface_triangles(i)
        if indices is not None:
            tri = bsp.verts["xyz"][indices]
        elif s["type"] == 2:
            tri = bsp.patch_triangles(i)
        else:
            continue
        if tri is not None and len(tri):
            triangles.append(tri)
            surfaces.append(np.full(len(tri), i))
    if not triangles:
        raise ValueError("no drawable world triangles")
    return np.concatenate(triangles).astype(float), np.concatenate(surfaces)


def hits(mesh, origin, direction, limit):
    # Double-sided Moller-Trumbore. Keep layers behind glass and glow geometry.
    tri, ids = mesh
    a = tri[:, 0]
    e1, e2 = tri[:, 1] - a, tri[:, 2] - a
    p = np.cross(direction, e2)
    det = np.einsum("ij,ij->i", e1, p)
    inv = np.divide(1., det, out=np.zeros_like(det), where=np.abs(det) > 1e-10)
    offset = origin - a
    u = inv * np.einsum("ij,ij->i", offset, p)
    q = np.cross(offset, e1)
    v = inv * np.einsum("ij,j->i", q, direction)
    t = inv * np.einsum("ij,ij->i", e2, q)
    valid = np.flatnonzero((t > 1e-5) & (u >= -1e-8) & (v >= -1e-8) & (u+v <= 1+1e-8))
    seen = set()
    for j in valid[np.argsort(t[valid])]:
        key = int(ids[j]), round(float(t[j]), 5)
        if key in seen:
            continue
        seen.add(key)
        normal = np.cross(e1[j], e2[j])
        normal /= np.linalg.norm(normal)
        if normal @ direction > 0:
            normal *= -1
        yield dict(surface=key[0], distance=key[1], xyz=(origin+t[j]*direction).round(4).tolist(),
                   normal_to_camera=normal.round(6).tolist())
        if len(seen) >= limit:
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("map", help="stock map name, e.g. t1_rail or mp/duel8")
    parser.add_argument("image", type=Path)
    parser.add_argument("--bsp", type=Path, help="override stock BSP")
    parser.add_argument("--camera", required=True, type=float, nargs=5, metavar=("X","Y","Z","YAW","PITCH"))
    parser.add_argument("--fov-x", required=True, type=float, help="effective horizontal degrees")
    parser.add_argument("--pixel", required=True, type=int, nargs=2, action="append", metavar=("X","Y"))
    parser.add_argument("--layers", type=int, default=1)
    args = parser.parse_args()
    with Image.open(args.image) as im:
        size = im.size
    if args.layers < 1 or not np.isfinite(args.camera).all():
        parser.error("expected a finite camera pose and positive layer count")
    try:
        rays = [ray(size, xy, *args.camera[3:], args.fov_x) for xy in args.pixel]
    except ValueError as error:
        parser.error(str(error))
    bsp = Bsp(args.map, path=args.bsp)
    mesh = world_mesh(bsp)
    picks = []
    for pixel, direction in zip(args.pixel, rays):
        layers = list(hits(mesh, np.array(args.camera[:3]), direction, args.layers))
        for hit in layers:
            s = bsp.surfs[hit["surface"]]
            hit.update(shader=bsp.shader_names[s["shader"]], patch=bool(s["type"] == 2))
        picks.append(dict(pixel=pixel, hits=layers))
    print(json.dumps(dict(map=args.map, image=str(args.image), size=size, camera=args.camera,
                          fov_x=args.fov_x, picks=picks), indent=2))


if __name__ == "__main__":
    main()
