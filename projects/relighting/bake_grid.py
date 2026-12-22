"""Bake object-only diffuse transfer from an exported scene and stock RBSP."""
import argparse
import hashlib
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh

from tools.rend2.relight_probe import bspdata as bsp
from .export_lightscene import check, load_scene

PI = np.pi
RAYS = 32
AXES = np.vstack([np.eye(3), -np.eye(3)])
BANDS = np.array([1] + [2/3]*3 + [1/4]*5)
BASIS = "real-orthonormal:+1,x,y,z,xy,yz,3zz-1,xz,xx-yy"
ROOT = Path("build/relighting/lightscene/maps")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def dot(a, b):
    return (a*b).sum(axis=-1)


def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)


def basis(d):
    x, y, z = d.T
    return np.column_stack([np.full_like(x, .2820947918, dtype=float),
                            .4886025119*x, .4886025119*y, .4886025119*z,
                            1.092548431*x*y, 1.092548431*y*z, .3153915653*(3*z*z-1),
                            1.092548431*x*z, .5462742153*(x*x-y*y)])


def kernel(d):
    # Last six columns integrate the exact clamped cosine on the same paths.
    return np.column_stack([basis(d)*BANDS, np.maximum(d@AXES.T, 0)/PI])


def sphere(n):
    i = np.arange(n)+.5
    z = 1-2*i/n
    a = i*2.399963229728653
    r = np.sqrt(1-z*z)
    return np.column_stack([r*np.cos(a), r*np.sin(a), z])


class Geometry:
    def __init__(self, world, materials):
        triangles, flags = [], []
        self.faces = {}
        self.walls = {}
        self.world = world
        for i in range(world.world_first, world.world_first+world.world_surface_count):
            s = world.surfs[i]
            shader = s["shader"]
            f = world.shader_sflags[shader]
            if not f & bsp.SURF_SKY and (f & 0x200000 or world.shader_cflags[shader] & bsp.CONTENTS_TRANSLUCENT):
                continue
            idx = world.surface_triangles(i)
            t = world.patch_triangles(i) if s["type"] == 2 else (
                world.verts["xyz"][idx] if idx is not None else None)
            if t is not None:
                if hasattr(world, "shader_names"):
                    self.faces[i] = (len(flags), len(flags)+len(t), world.shader_names[shader])
                triangles.append(t)
                flags.extend([f]*len(t))
        self.tri = np.concatenate(triangles).astype("f")
        self.scene = EmbreeScene()
        self.mesh = TriangleMesh(self.scene, self.tri)
        a, b, c = self.tri.transpose(1, 0, 2)
        self.normal = unit(np.cross(b-a, c-a))
        self.sky = np.append((np.array(flags) & bsp.SURF_SKY) != 0, False)
        self.material_ids = (np.array(flags) & 31).astype(np.uint8)
        self.rho = materials[self.material_ids]

    def trace(self, p, d):
        if not len(p):
            return np.empty(0, int), np.empty(0)
        hit = self.scene.run(p.astype("f"), d.astype("f"))
        n = self.normal[hit]
        with np.errstate(divide="ignore", invalid="ignore"):
            t = dot(self.tri[hit, 0]-p, n)/dot(n, d)
        return hit, np.where(hit < 0, np.inf, t)


def visibility(g, p, d, end=np.inf):
    """Light transport only. Placement and connectivity use raw Geometry.trace."""
    masks = getattr(g, "masks", None)
    return g.trace(p, d) if masks is None else masks.trace(g, p, d, end)


def samples(e, p, rect_steps=2):
    """Projected-area quadrature. Return incident direction, distance and integrated radiance."""
    kind = e["kind"]
    if kind == "tube":
        axis = np.subtract(e["end"], e["start"])
        a = unit(axis)
        v = p-e["start"]
        off = v-dot(v, a)[:, None]*a
        near = np.linalg.norm(v-np.clip(dot(v, axis)/dot(axis, axis), 0, 1)[:, None]*axis, axis=1)
        area = 2*e["radius"]*np.linalg.norm(axis)
        for t in (.125, .375, .625, .875):
            delta = e["start"]+t*axis-p
            dist = np.linalg.norm(delta, axis=1)
            yield unit(delta), dist, near, e["luminanceNits"]*area*.25*np.linalg.norm(off, axis=1)/np.maximum(dist, e["radius"])**3
    elif kind == "rect":
        n, r = np.array(e["direction"]), np.array(e["right"])
        u = np.cross(n, r)
        w, h = np.array(e["size"])/2
        v = p-e["center"]
        near = np.linalg.norm(v-np.clip(dot(v, r), -w, w)[:, None]*r-np.clip(dot(v, u), -h, h)[:, None]*u, axis=1)
        offsets = 1-(2*np.arange(rect_steps)+1)/rect_steps
        for x, y in ((x, y) for y in offsets for x in offsets):
            delta = (x*w*r+y*h*u)-v
            dist = np.linalg.norm(delta, axis=1)
            weight = (4*w*h/rect_steps**2)*np.maximum(dot(v, n), 0)/np.maximum(dist, .01)**3
            yield unit(delta), dist, near, e["luminanceNits"]*np.minimum(weight, PI/2)
    else:
        delta = e["center"]-p
        dist = np.linalg.norm(delta, axis=1)
        yield unit(delta), dist, dist, e["peakCandela"]/(dist**2+max(e["radius"], 8)**2)


def cone(e, d, cookies):
    cos = dot(d, e["direction"])
    outer = e["cosOuter"]
    t = np.clip((cos-outer)/(e["cosInner"]-outer), 0, 1)
    if e["falloff"] == "smoothstep":
        t = t*t*(3-2*t)
    if "cookie" not in e:
        return t[:, None]
    c = e["cookie"]
    up = np.array(c["up"])
    left = np.cross(up, e["direction"])
    uv = .5-.5*(d@np.array([left, up]).T)*outer/(np.maximum(cos[:, None], 1e-6)*np.sqrt(1-outer**2))
    image = cookies[c["path"]]
    h, w = image.shape[:2]
    x, y = (np.clip(uv, 0, .999999)*[w, h]).astype(int).T
    rgb = image[y, x]
    value = rgb[:, :1] if c["mode"] == "mask" else np.where(rgb <= .04045, rgb/12.92, ((rgb+.055)/1.055)**2.4)
    return value*(t*((uv >= 0) & (uv <= 1)).all(1))[:, None]


def illuminate(g, scene, cookies, p, normals=None):
    bounce = normals is not None
    result = np.zeros((len(p), 3) if bounce else (len(p), 15, 3))

    def add(i, d, flux):
        if bounce:
            result[i] += flux*np.maximum(0, dot(normals[i], d))[:, None]/PI
        else:
            result[i] += kernel(d)[:, :, None]*flux[:, None, :]

    tree = cKDTree(p)
    for s in scene["sources"]:
        if not (s["channels"]["objects"] and s["channels"]["indirect" if bounce else "direct"]):
            continue
        e, radius = s["emitter"], s["rangeWorld"]
        if e["kind"] == "tube":
            center = np.add(e["start"], e["end"])/2
            extra = np.linalg.norm(center-e["start"])
        else:
            center, extra = e["center"], np.linalg.norm(e.get("size", [0]))/2
        i = np.array(tree.query_ball_point(center, radius+extra), dtype=int)
        if not len(i):
            continue
        if e["kind"] == "tube" and getattr(g, "walls", None) and s["id"] in g.walls:
            from .tube_surface import integrate
            result[i] += integrate(g, g.walls[s["id"]], s, p[i], normals[i] if bounce else None)
            continue
        if not bounce and e["kind"] == "rect" and getattr(g, "rect_correction", None):
            result[i] += g.rect_correction(g, s, p[i])
        for d, dist, near, value in samples(e, p[i]):
            if "luminanceNits" in e:
                value *= np.maximum(0, 1-(near/radius)**4)**2
            else:
                value *= scene["worldUnitsPerMeter"]**2*(near < radius)
            mask = (value > 0) & (dist > .01)
            if bounce:
                mask &= dot(normals[i], d) > 0
            j = i[mask]
            if not len(j):
                continue
            flux = value[mask, None]*s["colorY1"]
            if e["kind"] == "spot":
                flux *= cone(e, -d[mask], cookies)
            _, t = visibility(g, p[j], d[mask], dist[mask]-.25)
            add(j, d[mask], flux*(t >= dist[mask]-.25)[:, None])

    env = scene["environment"]
    disk, dome = env["directional"], env["dome"]
    if disk:
        axis = unit(np.array(disk["toEmitter"]))
        u = unit(np.cross(axis, [1, 0, 0] if abs(axis[0]) < .9 else [0, 1, 0]))
        v = np.cross(axis, u)
        for a in (u, -u, v, -v):
            ray = unit(axis+a*np.tan(np.radians(disk["diameterDegrees"]*.5))/np.sqrt(2))
            d = np.broadcast_to(ray, p.shape)
            hit, _ = visibility(g, p, d)
            add(slice(None), d, g.sky[hit, None]*disk["colorY1"]*(disk["directNormalLux"]/(4*dot(axis, ray))))
    if dome:
        for ray in sphere(16 if bounce else RAYS):
            z = ray[2]
            if z <= 0:
                continue
            f = 1.4-.6*z if dome["profile"] == "sunny" else (1+2*z)*3/7
            d = np.broadcast_to(ray, p.shape)
            hit, _ = visibility(g, p, d)
            add(slice(None), d, g.sky[hit, None]*dome["colorY1"]*(4*f*dome["diffuseHorizontalLux"]/(16 if bounce else RAYS)))
    return result


def bake(g, scene, cookies, p, *, direct_scene=None):
    # A split direct bake must still trace bounce from the entire original scene.
    result = illuminate(g, scene if direct_scene is None else direct_scene, cookies, p)
    rays = sphere(RAYS)
    start = np.repeat(p, RAYS, axis=0)
    d = np.tile(rays, (len(p), 1))
    hit, t = visibility(g, start, d)
    keep = (hit >= 0) & ~g.sky[hit] & (t > .25) & np.isfinite(t)
    if keep.any():
        h = hit[keep]
        n = g.normal[h]
        n[dot(n, d[keep]) > 0] *= -1
        q = start[keep]+d[keep]*t[keep, None]+n*.2
        reflected = np.zeros_like(start)
        reflected[keep] = g.rho[h]*illuminate(g, scene, cookies, q, n)
        result += np.einsum("nrc,rk->nkc", reflected.reshape(-1, RAYS, 3), kernel(rays)*(4*PI/RAYS))
    return result


def stats(x):
    return np.round(np.percentile(x, [50, 95, 99]), 6).tolist()


def empty_style_nodes(records):
    """Admit only well-formed style-0 records with zero extra-channel RGB."""
    styles = records[:, 24:28]
    named = styles != 255
    malformed = (named & np.maximum.accumulate(~named, axis=1)).any(1)
    extra = named & (styles != 0)
    rgb = records[:, :24].reshape(-1, 2, 4, 3)
    lit = rgb.any(axis=(1, 3))
    return ((styles[:, 0] == 0) & ~malformed & (~named | (styles < 64)).all(1)
            & ~(extra & lit).any(1))


def generate(name, files, relocate=False, *, pilot_points=None, output=None, transport=None,
             alpha=None, include_empty_styles=False):
    if include_empty_styles and (not relocate or output is None or output.resolve() == ROOT.resolve()):
        raise ValueError("empty style bake requires separate v2 output")
    if alpha and (output is None or output.resolve() == ROOT.resolve()):
        raise ValueError("alpha bake requires separate output")
    dest = (output or ROOT)/name/"lighting"
    if (dest/"grid.alpha.json").exists() or (alpha and dest.exists() and any(dest.iterdir())):
        raise ValueError("use a fresh alpha output")
    scene_bytes = (ROOT/(name+".lightscene.json")).read_bytes()
    scene = load_scene(scene_bytes)
    check(scene)
    data = bsp.read_member(files, "maps/"+name+".bsp")
    if scene["map"] != name or scene["bspSha256"] != sha(data):
        raise ValueError("BSP mismatch")
    cookies, hashes = {}, {}
    for s in scene["sources"]:
        if "fxEntity" in s["origin"] and s["channels"]["objects"]:
            raise ValueError("unresolved static/FX overlap: "+s["id"])
        if "cookie" in s["emitter"]:
            path = s["emitter"]["cookie"]["path"]
            b = bsp.read_member(files, path.lower())
            hashes[path] = sha(b)
            cookies[path] = np.array(Image.open(io.BytesIO(b)).convert("RGB"))/255
    w = bsp.Bsp(name, files)
    lumps = bsp.bsp_lumps(data)
    step = np.array(w.worldspawn.get("gridsize", "64 64 128").split(), float)
    origin = np.ceil(w.models[0]["mins"]/step)*step
    dims = (np.floor(w.models[0]["maxs"]/step)-origin/step+1).astype(int)
    old = np.frombuffer(lumps[15], "u1").reshape(-1, 30)[np.frombuffer(lumps[17], "<u2")]
    if len(old) != np.prod(dims):
        raise ValueError("unexpected BSP grid layout")
    # Some RBSPs use style 0 with all-black values for cells in solid.
    styled = (old[:, 24:28] == [0, 255, 255, 255]).all(1)
    if include_empty_styles:
        candidates = empty_style_nodes(old) & ~styled
        print(name, "empty style candidates", candidates.sum(), flush=True)
        styled |= candidates
    ids = np.flatnonzero(styled if relocate else styled & old[:, :24].any(1))
    if pilot_points is not None:
        if output is None:
            raise ValueError("pilot requires separate output")
        cells = np.floor((np.asarray(pilot_points)-origin)/step).astype(int)
        corners = cells[:, None]+np.indices((2, 2, 2)).reshape(3, -1).T
        inside = corners[((corners >= 0) & (corners < dims)).all(2)]
        ids = np.intersect1d(ids, np.ravel_multi_index(inside[:, ::-1].T, dims[::-1]))
    print(name, dims, len(ids), flush=True)
    if not len(ids):
        raise ValueError("no valid nodes")
    xyz = np.array(np.unravel_index(ids, dims[::-1]))[::-1].T*step+origin
    rho = np.full((32, 3), .25)
    rho[[1, 2]] = [.32, .18, .09]
    rho[[3, 4, 10, 13, 18, 29, 30]] = .05
    rho[[5, 6, 20]] = [.12, .25, .08]
    rho[[8, 12, 28]] = .5
    rho[14] = .8
    material = rho.astype("<f4").tobytes()
    g = Geometry(w, rho)
    if transport is not None:
        from .tube_surface import configure
        if output is None or not relocate:
            raise ValueError("tube experiment requires separate v2 output")
        configure(g, scene, transport)
    if relocate:
        from .grid_positions import POSITION, Space, place
        space = Space(lumps, w.shader_cflags)
        keep = np.empty(len(ids), bool)
        placements = np.empty(len(ids), POSITION)
        for i in range(0, len(ids), 8192):
            block = slice(i, i+8192)
            keep[block], placements[block] = place(space, g, xyz[block])
        ids, placements = ids[keep], placements[keep]
        if not len(ids):
            raise ValueError("no reliable positions")
        xyz = xyz[keep]+placements["delta"]
        print(name, "excluded", (~keep).sum(), "moved", placements["reason"].astype(bool).sum())
    if alpha:
        from .alpha_visibility import Masks
        g.masks = Masks(g, files, alpha)
    blocks = []
    for i in range(0, len(ids), 4096):
        blocks.append(bake(g, scene, cookies, xyz[i:i+4096]))
        print(name, i+len(blocks[-1]), flush=True)
    values = np.concatenate(blocks)
    records = np.empty(len(ids), dtype=[("index", "<u4"), ("sh", "<f4", (9, 3))])
    records["index"], records["sh"] = ids, values[:, :9]
    if not np.isfinite(records["sh"]).all():
        raise ValueError("nonfinite coefficients")
    binary = records.tobytes()
    manifest = dict(version=1, generator="rbsp-fibonacci32-area4-disk4-dome32bounce16-lambert1",
                    basis=BASIS, units="linearRec709 E/pi nit", scale=1, axes="JA_world Z up",
                    origin=origin.astype(int).tolist(), step=step.astype(int).tolist(), dimensions=dims.tolist(),
                    layout="LE u32 x-fast index + 9 RGB f32; absent invalid; closed bounds",
                    array="grid.bin", materials="grid.rho", bspSha256=sha(data), sceneSha256=sha(scene_bytes),
                    materialSha256=sha(material), arraySha256=sha(binary),
                    cookiesSha256=sha("".join(hashes[k] for k in sorted(hashes)).encode()))
    if (origin != origin.astype(int)).any() or (step != step.astype(int)).any():
        raise ValueError("non-integral layout unsupported")
    out = (ROOT if output is None else output)/name/"lighting"
    out.mkdir(parents=True, exist_ok=True)
    if output is not None:
        (output/(name+".lightscene.json")).write_bytes(scene_bytes)
    if relocate:
        positions = placements.tobytes()
        manifest.update(version=2, placement="grid.pos", policy="connected-v1", placementSha256=sha(positions))
        (out/"grid.pos").write_bytes(positions)
    (out/"grid.rho").write_bytes(material)
    (out/"grid.bin").write_bytes(binary)
    (out/"grid.json").write_bytes(json.dumps(manifest, separators=(",", ":")).encode())
    if transport is not None:
        receipt = dict(base=sha((out/"grid.json").read_bytes()), transport=transport)
        (out/"grid.transport.json").write_text(json.dumps(receipt))
    if alpha:
        receipt = dict(base=sha((out/"grid.json").read_bytes()), inputs=g.masks.inputs,
                       signature=g.masks.signature, stats=g.masks.stats)
        (out/"grid.alpha.json").write_text(json.dumps(receipt, sort_keys=True, indent=2))
        print(name, g.masks.stats, "fallback", list(g.masks.inputs["fallback"]))
    ref = values[:, 9:]
    for k in [4, 9]:
        pred = np.maximum(0, basis(AXES)[:, :k]@records["sh"][:, :k])
        print(name, k, "abs nits", stats(abs(pred-ref)), "rms", np.sqrt(np.mean((pred-ref)**2)))
    legacy = (old[ids, :3]+old[ids, 12:15]*.25)/255
    legacy = np.where(legacy <= .04045, legacy/12.92, ((legacy+.055)/1.055)**2.4)
    print(name, "bytes", len(binary), "DC vs legacy proxy", stats(abs(values[:, 0]*.2820947918*.0001-legacy)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("maps", nargs="+")
    parser.add_argument("--base", type=Path, default=bsp.BASE)
    parser.add_argument("--relocate", action="store_true", help="validate origins and emit grid v2")
    parser.add_argument("--alpha", choices=("point", "bilinear"))
    parser.add_argument("--include-empty-styles", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--scenes", type=Path, default=ROOT)
    args = parser.parse_args()
    ROOT = args.scenes
    bsp.BASE = args.base
    assets = bsp.archive_view()
    for key in args.maps:
        if not key.isidentifier() or not key.isascii():
            parser.error("invalid map name")
        generate(key, assets, args.relocate, output=args.output, alpha=args.alpha,
                 include_empty_styles=args.include_empty_styles)
