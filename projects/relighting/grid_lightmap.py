"""05c offline only. Compare alternate diffuse transfer at v2 probes and receivers."""
import csv
import io
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

from . import bake_grid as bg
from .audit_grid import decode
from .grid_positions import Space, place

Y = np.array([.2126, .7152, .0722])
OUT = Path("build/relighting/grid05c")
POINTS = {
    "t3_stamp": [[-7628, -48, 136], [-4836, 1088, 560]],
    "t3_hevil": [[512, -704, -758], [512, 448, 1802], [512, -1408, -758]],
}


def linear_page(rgb):
    x = np.maximum(rgb, .499)
    return decode(np.where(x.sum(-1, keepdims=True) < 12, x.mean(-1, keepdims=True), x))


def bilinear(image, uv, repeat):
    size = np.array(image.shape[1::-1])
    xy = uv*size-.5
    lo = np.floor(xy).astype(int)
    f = xy-lo
    result = np.zeros((len(xy), 3))
    for offset in ((0, 0), (1, 0), (0, 1), (1, 1)):
        index = lo+offset
        x, y = (index % size if repeat else np.clip(index, 0, size-1)).T
        result += image[y, x]*np.prod(np.where(offset, f, 1-f), axis=1)[:, None]
    return result


def base_image(world, shader):
    name = world.shader_names[shader]
    defs = world.shader_defs[shader]
    if defs:
        text = re.sub(r'//[^\n]*', '', defs[-1]['text'].lower())
        maps = re.findall(r'\b(?:map|clampmap)\s+"?((?:textures|models)/[^\s"}]+)', text)
        name = next((m for m in maps if not re.search(r'glow|_glw|_emit', m)), name)
    stem = re.sub(r'\.(jpg|tga|png)$', '', name)
    for ext in ('.tga', '.jpg', '.png'):
        if stem+ext in world._files:
            data = bg.bsp.read_member(world._files, stem+ext)
            with Image.open(io.BytesIO(data)) as im:
                return decode(np.asarray(im.convert("RGB")))
    return None


def attributes(world, g):
    # Match the tracer including its exact patch split and winding.
    ids, coords = [], []
    for i in range(world.world_first, world.world_first+world.world_surface_count):
        s = world.surfs[i]
        shader = s["shader"]
        flags = world.shader_sflags[shader]
        if not flags & bg.bsp.SURF_SKY and (flags & 0x200000 or
                world.shader_cflags[shader] & bg.bsp.CONTENTS_TRANSLUCENT):
            continue
        idx = world.surface_triangles(i)
        if idx is not None:
            v = world.verts[idx]
            xyz, st, lm = v["xyz"], v["st"], v["lm"][:, :, 0]
        elif s["type"] == 2:
            xyz = world.patch_triangles(i)
            if xyz is None:
                continue
            st = world.patch_triangles(i, field="st")
            lm = world.patch_triangles(i, field="lm")[:, :, :2]
        else:
            continue
        if not np.array_equal(xyz, g.tri[len(ids):len(ids)+len(xyz)]):
            raise ValueError("geometry order")
        ids.extend([i]*len(xyz))
        coords.append(np.concatenate((lm, st), axis=2))
    assert len(ids) == len(g.tri)
    return np.array(ids), np.concatenate(coords)


def transfer(world, g, points, count):
    ids, coords = attributes(world, g)
    rays = bg.sphere(count)
    d = np.tile(rays, (len(points), 1))
    origins = np.repeat(points, count, axis=0)
    hit, t = g.trace(origins, d)
    surf = world.surfs[ids[hit]]
    page = surf["lmnum"][:, 0]
    valid = ((hit >= 0) & ~g.sky[hit] & (t > .25) & np.isfinite(t)
             & (page >= 0) & (page < len(world.pages))
             & (surf["lmstyles"] == [0, 255, 255, 255]).all(1))
    h = hit[valid]
    a, b, c = g.tri[h].astype(float).transpose(1, 0, 2)
    q = origins[valid]+t[valid, None]*d[valid]-a
    n = np.cross(b-a, c-a)
    n /= np.maximum(bg.dot(n, n)[:, None], 1e-25)
    u = bg.dot(np.cross(q, c-a), n)
    v = bg.dot(np.cross(b-a, q), n)
    uv = np.einsum("ij,ijk->ik", np.column_stack((1-u-v, u, v)), coords[h])
    lm = np.zeros((len(h), 3))
    for k in np.unique(page[valid]):
        mask = page[valid] == k
        lm[mask] = bilinear(linear_page(world.pages[k]), uv[mask, :2], False)
    rho = np.full_like(lm, .25)
    known = np.zeros(len(hit), bool)
    shaders = surf["shader"][valid]
    for k in np.unique(shaders):
        mask = shaders == k
        image = base_image(world, k)
        if image is not None:
            rho[mask] = bilinear(image, uv[mask, 2:], True)
            known[np.flatnonzero(valid)[mask]] = True
    def project(values):
        rgb = np.zeros_like(origins, float)
        rgb[valid] = values
        return np.einsum("nrc,rk->nkc", rgb.reshape(-1, count, 3),
                         bg.kernel(rays)[:, :9]*(4*np.pi/count))
    coverage = np.column_stack([m.reshape(-1, count).mean(1) for m in (valid, known)])
    return project(lm*rho), project(lm*.25), coverage

def compare(name, files, positions, count=512):
    world = bg.bsp.Bsp(name, files)
    data = bg.bsp.read_member(files, "maps/"+name+".bsp")
    scene = json.loads((bg.ROOT/(name+".lightscene.json")).read_bytes())
    if scene["bspSha256"] != bg.sha(data):
        raise ValueError("BSP mismatch")
    cookies = {}
    for s in scene["sources"]:
        if "cookie" in s["emitter"]:
            path = s["emitter"]["cookie"]["path"]
            buf = bg.bsp.read_member(files, path.lower())
            cookies[path] = np.asarray(Image.open(io.BytesIO(buf)).convert("RGB"))/255
    lumps = bg.bsp.bsp_lumps(data)
    step = np.array(world.worldspawn.get("gridsize", "64 64 128").split(), float)
    origin = np.ceil(world.models[0]["mins"]/step)*step
    dims = (np.floor(world.models[0]["maxs"]/step)-origin/step+1).astype(int)
    old = np.frombuffer(lumps[15], "u1").reshape(-1, 30)[np.frombuffer(lumps[17], "<u2")]
    p = np.unique(np.array(positions, float), axis=0)
    x = (p-origin)/step
    corners = np.floor(x).astype(int)[:, None]+np.indices((2, 2, 2)).reshape(3, -1).T
    inside = ((corners >= 0) & (corners < dims)).all((1, 2))
    x, p, corners = x[inside], p[inside], corners[inside]
    ids, inv = np.unique(np.ravel_multi_index(corners[:, :, ::-1].transpose(2, 0, 1), dims[::-1]),
                         return_inverse=True)
    inv = inv.reshape(-1, 8)
    xyz = origin+np.array(np.unravel_index(ids, dims[::-1]))[::-1].T*step
    g = bg.Geometry(world, np.full((32, 3), .25))
    keep, offsets = place(Space(lumps, world.shader_cflags), g, xyz)
    style = (old[ids, 24:28] == [0, 255, 255, 255]).all(1)
    weights = np.prod(1-abs(x[:, None]-corners), axis=2)
    bad = ((~style & (old[ids, 24] != 255))[inv] & (weights > 0)).any(1)
    nodes = xyz+offsets["delta"]
    delta = nodes[inv]-p[:, None]
    _, t = g.trace(np.repeat(p, 8, axis=0), bg.unit(delta.reshape(-1, 3)))
    weights *= (keep & style)[inv] & (t.reshape(-1, 8) >= np.linalg.norm(delta, axis=2)-.01)
    good = ~bad & (weights.sum(1) >= .25)
    p, weights, inv = p[good], weights[good], inv[good]
    weights /= weights.sum(1, keepdims=True)
    used = np.unique(inv[weights > 0])
    remap = np.zeros(len(ids), int)
    remap[used] = np.arange(len(used))
    lookup = remap[inv]
    points = np.vstack([p, nodes[used]])
    direct = bg.illuminate(g, scene, cookies, points)[:, :9]*1e-4
    baseline = bg.bake(g, scene, cookies, points)[:, :9]*1e-4
    bounce, flat, fraction = transfer(world, g, points, count)
    def interp(a):
        return np.einsum("ij,ij...->i...", weights, a[len(p):][lookup])
    variants = dict(direct=direct, v2=baseline, lm=direct+bounce, neutral=direct+flat)
    out = []
    for i, pos in enumerate(p):
        row = dict(map=name, position=" ".join(map(str, pos)), support=int((weights[i]>0).sum()),
                   lmFraction=fraction[i, 0], textureFraction=fraction[i, 1])
        for key, sh in variants.items():
            rgb = sh[:, 0]*.282094792
            row[key+"Point"] = rgb[i]@Y
            row[key+"Grid"] = interp(rgb)[i]@Y
        row["bounceRGB"] = " ".join(map(str, bounce[i, 0]*.282094792))
        row["contributors"] = " | ".join(
            f"{nodes[used[j]].tolist()} w={w:.4f} direct={direct[len(p)+j,0]@Y*.282094792:.5f}"
            for j, w in zip(lookup[i], weights[i]) if w > 0)
        out.append(row)
        if list(pos) in POINTS.get(name, []):
            print(row, flush=True)
    OUT.mkdir(exist_ok=True, parents=True)
    np.savez(OUT/(name+".npz"), points=points, receivers=len(p), lookup=lookup, weights=weights,
             **variants)
    with (OUT/(name+".csv")).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=out[0])
        writer.writeheader()
        writer.writerows(out)
    print(name, len(out), flush=True)


if __name__ == "__main__":
    files = bg.bsp.archive_view()
    with Path("build/relighting/pass2/receivers.csv").open() as f:
        rows = list(csv.DictReader(f))
    for name in ("t3_stamp", "t3_hevil", "t3_bounty", "kor1", "taspir2", "vjun3"):
        positions = [list(map(float, r["position"].split())) for r in rows if r["map"] == name]
        views = json.loads((bg.ROOT.parents[1]/name/"survey/index.json").read_bytes())["views"]
        compare(name, files, POINTS.get(name, [])+positions+[v["pose"][:3] for v in views[:16]])
