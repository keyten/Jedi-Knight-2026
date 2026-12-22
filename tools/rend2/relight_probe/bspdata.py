"""Read a stock JA BSP into numpy arrays: surfaces, triangles and lightmap texels.

Offline probe only. Texel world positions come from rasterizing each lightmapped
planar/triangle-soup surface in its own lightmap UV space; patches are skipped.
SPDX-License-Identifier: GPL-2.0-or-later
"""
import hashlib
import struct
import re
import subprocess
import zipfile
from pathlib import Path

import numpy as np

from tools.rend2.stock_lights.extract import bsp_lumps, entities, shader_definitions, scalar_directive

BASE = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Jedi Academy\GameData\base")
ROOT = Path(__file__).resolve().parents[3]
TRACER = ROOT / "build" / "relight-probe" / "segtrace.exe"
SCRATCH = ROOT / "build" / "relight-probe" / "scratch"

CONTENTS_SOLID = 0x1
CONTENTS_TRANSLUCENT = 0x80000000
SURF_SKY = 0x2000

_shader_cache = None
_TEXEL_CACHE = {}       # raster of a BSP layout (see Bsp.texels)


def archive_view():
    files = {}
    for path in sorted(BASE.glob("assets[0-3].pk3"), key=lambda p: p.name.lower()):
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                files[info.filename.replace("\\", "/").lower()] = (path, info.filename)
    return files


def read_member(files, name):
    if hasattr(files, 'read'):
        return files.read(name)
    path, member = files[name]
    with zipfile.ZipFile(path) as z:
        return z.read(member)


def shaders(files):
    global _shader_cache
    scoped = hasattr(files, "shader_cache")
    cached = files.shader_cache if scoped else _shader_cache
    if cached is None:
        result = {}
        for name in sorted(n for n in files if n.startswith("shaders/") and n.endswith(".shader")):
            text = read_member(files, name).decode("latin1")
            for material, rec in shader_definitions(text):
                result.setdefault(material, []).append(rec)
        if scoped:
            files.shader_cache = result
        else:
            _shader_cache = result
        return result
    return cached


def md3_surfaces(blob, with_uv=False):
    """Frame 0 shader and triangles, optionally with matching triangle UVs."""
    if blob[:4] != b"IDP3":
        return []
    nsurf, = struct.unpack_from("<i", blob, 84)
    ofs, = struct.unpack_from("<i", blob, 100)
    out = []
    for _ in range(nsurf):
        nshader, nvert, ntri, otri, oshader, ost, oxyz, oend = struct.unpack_from("<8i", blob, ofs + 76)
        name = blob[ofs + oshader:ofs + oshader + 64].split(b"\0")[0].decode("latin1").lower() if nshader else ""
        name = name.rsplit(".", 1)[0] if "." in name.rsplit("/", 1)[-1] else name
        tri = np.frombuffer(blob, "<i4", ntri * 3, ofs + otri).reshape(-1, 3)
        xyz = np.frombuffer(blob, "<i2", nvert * 4, ofs + oxyz).reshape(-1, 4)[:, :3].astype(np.float32) / 64.0
        if with_uv:
            uv = np.frombuffer(blob, "<f4", nvert * 2, ofs + ost).reshape(-1, 2)
            out.append((name, xyz[tri], uv[tri]))
        else:
            out.append((name, xyz[tri]))
        ofs += oend
    return out


def entity_transform(k):
    """q3map2 PopulateTraceNodes: scale, then Euler XYZ rotation (roll, pitch, yaw), then origin."""
    origin = np.array([float(x) for x in k.get("origin", "0 0 0").split()[:3]])
    scale = np.ones(3)
    if "modelscale" in k:
        scale[:] = float(k["modelscale"].split()[0])
    if "modelscale_vec" in k:                      # sscanf("%f %f %f"): missing components keep their value
        for i, x in enumerate(k["modelscale_vec"].split()[:3]):
            scale[i] = float(x)
    roll, pitch, yaw = 0.0, 0.0, float(k.get("angle", "0").split()[0] or 0)
    if "angles" in k:
        pitch, yaw, roll = [float(x) for x in k["angles"].split()[:3]]
    cx, sx = np.cos(np.radians(roll)), np.sin(np.radians(roll))
    cy, sy = np.cos(np.radians(pitch)), np.sin(np.radians(pitch))
    cz, sz = np.cos(np.radians(yaw)), np.sin(np.radians(yaw))
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return (rz @ ry @ rx) * scale[None], origin


class Bsp:
    def __init__(self, mapname, files=None, path=None):
        files = files or archive_view()
        self.name = mapname
        self._files = files
        self._defs = None
        data = Path(path).read_bytes() if path else read_member(files, "maps/%s.bsp" % mapname)
        lumps = bsp_lumps(data)
        self.entities = entities(bytes(lumps[0]))
        self.worldspawn = self.entities[0]["keys"]
        sh = np.frombuffer(bytes(lumps[1]), dtype=np.dtype([("name", "S64"), ("sflags", "<i4"), ("cflags", "<i4")]))
        self.shader_names = [s.split(b"\0")[0].decode("latin1").lower() for s in sh["name"]]
        self.shader_sflags = sh["sflags"].astype(np.int64) & 0xFFFFFFFF
        self.shader_cflags = sh["cflags"].astype(np.int64) & 0xFFFFFFFF
        defs = self._defs = shaders(files)
        self.shader_defs = [defs.get(n, []) for n in self.shader_names]
        vt = np.dtype([("xyz", "<f4", 3), ("st", "<f4", 2), ("lm", "<f4", (4, 2)), ("n", "<f4", 3), ("c", "u1", (4, 4))])
        self.verts = np.frombuffer(bytes(lumps[10]), dtype=vt)
        self.indexes = np.frombuffer(bytes(lumps[11]), dtype="<i4")
        st = np.dtype([("shader", "<i4"), ("fog", "<i4"), ("type", "<i4"), ("fv", "<i4"), ("nv", "<i4"),
                       ("fi", "<i4"), ("ni", "<i4"), ("lmstyles", "u1", 4), ("vstyles", "u1", 4),
                       ("lmnum", "<i4", 4), ("lmx", "<i4", 4), ("lmy", "<i4", 4), ("lmw", "<i4"), ("lmh", "<i4"),
                       ("lmorigin", "<f4", 3), ("lmvecs", "<f4", (3, 3)), ("pw", "<i4"), ("ph", "<i4")])
        self.surfs = np.frombuffer(bytes(lumps[13]), dtype=st)
        lm = np.frombuffer(bytes(lumps[14]), dtype="u1")
        self.pages = lm.reshape(-1, 128, 128, 3)
        models = np.frombuffer(bytes(lumps[7]), dtype=np.dtype([("mins", "<f4", 3), ("maxs", "<f4", 3),
                                                                  ("fs", "<i4"), ("ns", "<i4"), ("fb", "<i4"), ("nb", "<i4")]))
        self.models = models
        self.world_surface_count = int(models[0]["ns"])
        self.world_first = int(models[0]["fs"])

    # ---- shader classification -------------------------------------------------
    def shader_surfacelight(self, si):
        vals = [scalar_directive(d, "q3map_surfacelight") for d in self.shader_defs[si]]
        vals = [v for v in vals if v is not None and v > 0]
        return vals[-1] if vals else 0.0

    def shader_glow(self, si):
        return any(d["glow"] for d in self.shader_defs[si])

    def shader_sun(self):
        """Shader-declared sun (direction toward sun, intensity) or None, honoring _noshadersun."""
        if self.worldspawn.get("_noshadersun") == "1":
            return None
        for si, defs in enumerate(self.shader_defs):
            if not (self.shader_sflags[si] & SURF_SKY):
                continue
            for d in defs:
                for line in d["directives"]:
                    if line["keyword"] in ("sun", "q3map_sun") and len(line["args"]) >= 6:
                        r, g, b, inten, yaw, elev = [float(a) for a in line["args"][:6]]
                        yaw, elev = np.radians(yaw), np.radians(elev)
                        direction = np.array([np.cos(yaw) * np.cos(elev), np.sin(yaw) * np.cos(elev), np.sin(elev)])
                        color = np.array([r, g, b]) / max(r, g, b, 1e-6)
                        return dict(direction=direction, color=color, intensity=inten, shader=self.shader_names[si])
        return None

    # ---- geometry ----------------------------------------------------------------
    def surface_triangles(self, s):
        surf = self.surfs[s]
        if surf["type"] not in (1, 3) or surf["ni"] <= 0:
            return None
        idx = self.indexes[surf["fi"]:surf["fi"] + surf["ni"]].reshape(-1, 3) + surf["fv"]
        return idx

    def shader_nodraw(self, si):
        return any(re.search(r"surfaceparm\s+nodraw", d["text"], re.I) for d in self.shader_defs[si])

    def occluder_triangles(self, bmodels=True, models=True, patches=False, entity_default="0"):
        """Shadow casters as q3map2's light stage sees them (PopulateTraceNodes).

        World surfaces except nodraw and translucent shaders; non-solid opaque surfaces do cast.
        Patches cast only with -patchshadows (patches=True). An entity (brush model or model file)
        casts only when it carries _castShadows / _cs (q3map2 ENTITY_CAST_SHADOWS is 0).
        Sky is kept: suns need it. Alpha-tested shadows are not modelled.
        """
        self._entity_default = entity_default
        offset = {0: (np.eye(3), np.zeros(3))}
        for e in self.entities:
            k = e["keys"]
            m = k.get("model", "")
            if bmodels and m.startswith("*") and k.get("_castshadows", k.get("_cs", entity_default)) != "0":
                # q3map2 applies origin, scale and angle/angles to brush models too (a door's "angle" included)
                offset[int(m[1:])] = entity_transform(k)
        tris = []
        for mi, (rot, off) in offset.items():
            if mi >= len(self.models):
                continue
            for s in range(int(self.models[mi]["fs"]), int(self.models[mi]["fs"]) + int(self.models[mi]["ns"])):
                surf = self.surfs[s]
                si = surf["shader"]
                sky = bool(self.shader_sflags[si] & SURF_SKY)
                if (self.shader_cflags[si] & CONTENTS_TRANSLUCENT) and not sky:
                    continue
                if self.shader_nodraw(si) and not sky:
                    continue
                if surf["type"] == 2 and not patches:      # q3map2 lets patches cast shadows only with -patchshadows
                    continue
                idx = self.surface_triangles(s)
                t = self.verts["xyz"][idx] if idx is not None else (self.patch_triangles(s) if surf["type"] == 2 else None)
                if t is not None:
                    tris.append((t.astype(np.float64) @ rot.T + off[None, None]).astype(np.float32))
        if models:
            tris += self.model_entity_triangles()
        return np.concatenate(tris).astype(np.float32)

    def model_entity_triangles(self):
        """Models of entities left in the BSP (misc_model_static and the like). q3map2 loads them
        in the light stage and lets them cast shadows, although they are not part of the BSP surfaces."""
        tris, cache = [], {}
        self.model_entities = 0
        for e in self.entities:
            k = e["keys"]
            m = k.get("model", "").lower().replace("\\", "/")
            if not m or m.startswith("*") or k.get("_castshadows", k.get("_cs", getattr(self, "_entity_default", "0"))) == "0":
                continue
            if m not in cache:
                try:
                    cache[m] = md3_surfaces(read_member(self._files, m))
                except Exception:
                    cache[m] = []
            rot, origin = entity_transform(k)
            used = False
            for shader, t in cache[m]:
                text = " ".join(d["text"] for d in self._defs.get(shader, []))
                if re.search(r"surfaceparm\s+(nodraw|trans)", text, re.I):
                    continue
                tris.append((t.astype(np.float64) @ rot.T + origin[None, None]).astype(np.float32))
                used = True
            self.model_entities += used
        return tris

    def patch_triangles(self, s, n=4, field="xyz"):
        """Bezier tessellation of a patch (n steps per 3x3 block). The control net itself bulges
        outside the curve and casts false shadows, so it is not used as an occluder."""
        surf = self.surfs[s]
        w, h = int(surf["pw"]), int(surf["ph"])
        if w < 3 or h < 3:
            return None
        ctrl = self.verts[field][surf["fv"]:surf["fv"] + w * h].reshape(h, w, -1).astype(np.float64)
        t = np.linspace(0, 1, n + 1)
        B = np.stack([(1 - t) ** 2, 2 * t * (1 - t), t ** 2], 1)
        tris = []
        for py in range(0, h - 1, 2):
            for px in range(0, w - 1, 2):
                g = np.einsum("ai,bj,ijk->abk", B, B, ctrl[py:py + 3, px:px + 3])
                a, b, c, d = g[:-1, :-1], g[:-1, 1:], g[1:, :-1], g[1:, 1:]
                tris.append(np.stack([a, b, d], axis=-2).reshape(-1, 3, ctrl.shape[-1]))
                tris.append(np.stack([a, d, c], axis=-2).reshape(-1, 3, ctrl.shape[-1]))
        return np.concatenate(tris).astype(np.float32)

    # ---- lightmap texels ---------------------------------------------------------
    def surface_mesh(self, s, k):
        """(uv[T,3,2] in page pixels, xyz[T,3,3], nrm[T,3,3]) for lightmap slot k, patches tessellated."""
        surf = self.surfs[s]
        v = self.verts
        if surf["type"] in (1, 3):
            idx = self.surface_triangles(s)
            if idx is None:
                return None
            return v["lm"][:, k, :][idx] * 128.0, v["xyz"][idx], v["n"][idx]
        if surf["type"] != 2:
            return None
        w, h = int(surf["pw"]), int(surf["ph"])
        if w < 3 or h < 3:
            return None
        vv = v[surf["fv"]:surf["fv"] + w * h]
        ctrl = np.concatenate([vv["xyz"], vv["n"], vv["lm"][:, k, :] * 128.0], 1).reshape(h, w, 8)
        n = 8
        t = np.linspace(0, 1, n + 1)
        B = np.stack([(1 - t) ** 2, 2 * t * (1 - t), t ** 2], 1)      # n+1,3
        rows = []
        for py in range(0, h - 1, 2):
            row = []
            for px in range(0, w - 1, 2):
                c = ctrl[py:py + 3, px:px + 3]                       # 3,3,8
                row.append(np.einsum("ai,bj,ijk->abk", B, B, c))      # n+1,n+1,8
            rows.append(row)
        tris = []
        for row in rows:
            for g in row:
                a, b_, c, d = g[:-1, :-1], g[:-1, 1:], g[1:, :-1], g[1:, 1:]
                tris.append(np.stack([a, b_, d], -2).reshape(-1, 3, 8))
                tris.append(np.stack([a, d, c], -2).reshape(-1, 3, 8))
        T = np.concatenate(tris)
        return T[..., 6:8], T[..., 0:3], T[..., 3:6]

    def texels(self, slots=(0, 1, 2, 3), surfaces=None):
        """Return dict of arrays for every rasterized luxel of each requested style slot.

        The raster depends only on the surfaces, the vertex positions, normals and lightmap coordinates and
        the page count; a bake of the stock BSP keeps all of those, so the raster is reused and only the
        colours are read from this BSP's pages (same arrays as rasterising again)."""
        h = hashlib.sha1()
        for a in (self.surfs, self.verts["xyz"], self.verts["n"], self.verts["lm"], self.indexes):
            h.update(np.ascontiguousarray(a).tobytes())
        key = (h.hexdigest(), len(self.pages), tuple(slots), None if surfaces is None else tuple(int(s) for s in surfaces))
        hit = _TEXEL_CACHE.get(key)
        if hit is None:
            hit = self._texels(slots, surfaces)
            if hit is not None:
                hit = {k: v for k, v in hit.items() if k != "rgb"}
            _TEXEL_CACHE[key] = hit
            while len(_TEXEL_CACHE) > 6:
                _TEXEL_CACHE.pop(next(iter(_TEXEL_CACHE)))
        if hit is None:
            return None
        out = {k: v.copy() for k, v in hit.items()}
        out["rgb"] = self.pages[out["page"], out["py"], out["px"]].astype(np.float32)
        return {k: out[k] for k in ("surf", "slot", "style", "pos", "nrm", "rgb", "edge", "page", "px", "py")}

    def _texels(self, slots, surfaces):
        out = {k: [] for k in ("surf", "slot", "style", "pos", "nrm", "rgb", "edge", "page", "px", "py")}
        rng = surfaces if surfaces is not None else range(self.world_first, self.world_first + self.world_surface_count)
        for s in rng:
            surf = self.surfs[s]
            for k in slots:
                style = int(surf["lmstyles"][k])
                page = int(surf["lmnum"][k])
                if style == 255 or page < 0 or page >= len(self.pages):
                    continue
                mesh = self.surface_mesh(s, k)
                if mesh is None:
                    continue
                res = self._raster(*mesh)
                if res is None:
                    continue
                px, py, pos, nrm, edge = res
                out["surf"].append(np.full(len(px), s, np.int32))
                out["slot"].append(np.full(len(px), k, np.int8))
                out["style"].append(np.full(len(px), style, np.int16))
                out["pos"].append(pos)
                out["nrm"].append(nrm)
                out["edge"].append(edge)   # >= 0: luxel centre lies inside the surface
                out["rgb"].append(self.pages[page][py, px].astype(np.float32))
                out["page"].append(np.full(len(px), page, np.int32))
                out["px"].append(px.astype(np.int16))
                out["py"].append(py.astype(np.int16))
        if not out["surf"]:
            return None
        return {k: np.concatenate(v) for k, v in out.items()}

    @staticmethod
    def _raster(uv, xyz, nn):
        lo = np.floor(uv.reshape(-1, 2).min(0)).astype(int)
        hi = np.ceil(uv.reshape(-1, 2).max(0)).astype(int)
        lo = np.clip(lo, 0, 127)
        hi = np.clip(hi, 1, 128)
        gx, gy = np.meshgrid(np.arange(lo[0], hi[0]), np.arange(lo[1], hi[1]))
        gx, gy = gx.ravel(), gy.ravel()
        if len(gx) == 0 or len(gx) > 128 * 128:
            return None
        cx, cy = gx + 0.5, gy + 0.5
        best = np.full(len(gx), -1e9)
        pos = np.zeros((len(gx), 3), np.float32)
        nrm = np.zeros((len(gx), 3), np.float32)
        for t in range(len(uv)):
            a, b, c = uv[t]
            v0, v1 = b - a, c - a
            den = v0[0] * v1[1] - v1[0] * v0[1]
            if abs(den) < 1e-6:
                continue
            dx, dy = cx - a[0], cy - a[1]
            l1 = (dx * v1[1] - v1[0] * dy) / den
            l2 = (v0[0] * dy - dx * v0[1]) / den
            l0 = 1 - l1 - l2
            # distance outside the triangle, in luxels (approx.)
            m = np.minimum(np.minimum(l0, l1), l2) * min(abs(den) ** 0.5, 64)
            take = m > best
            if not take.any():
                continue
            best[take] = m[take]
            L = np.stack([l0[take], l1[take], l2[take]], 1)
            pos[take] = L @ xyz[t]
            nrm[take] = L @ nn[t]
        keep = best > -0.25
        if not keep.any():
            return None
        nl = np.linalg.norm(nrm[keep], axis=1, keepdims=True)
        return gx[keep], gy[keep], pos[keep], nrm[keep] / np.maximum(nl, 1e-6), best[keep].astype(np.float32)


def in_opaque_brush(data, shader_cflags, pts, eps=0.125):
    """True where a point lies inside an opaque brush (q3map2 ClusterForPointExt returns 'occluded' there).

    The compiler does not light such luxels directly: it nudges them or fills them from neighbours.
    """
    L = bsp_lumps(data)
    planes = np.frombuffer(bytes(L[2]), dtype=np.dtype([("n", "<f4", 3), ("d", "<f4")]))
    nodes = np.frombuffer(bytes(L[3]), dtype=np.dtype([("plane", "<i4"), ("child", "<i4", 2), ("mm", "<i4", 6)]))
    leafs = np.frombuffer(bytes(L[4]), dtype=np.dtype([("cluster", "<i4"), ("area", "<i4"), ("mm", "<i4", 6), ("fs", "<i4"), ("ns", "<i4"),
                                                        ("fb", "<i4"), ("nb", "<i4")]))
    leafbrushes = np.frombuffer(bytes(L[6]), dtype="<i4")
    brushes = np.frombuffer(bytes(L[8]), dtype=np.dtype([("fs", "<i4"), ("ns", "<i4"), ("shader", "<i4")]))
    sides = np.frombuffer(bytes(L[9]), dtype=np.dtype([("plane", "<i4"), ("shader", "<i4"), ("surf", "<i4")]))
    pts = np.asarray(pts, np.float64)
    node = np.zeros(len(pts), np.int64)
    act = np.arange(len(pts))
    while len(act):
        nd = nodes[node[act]]
        pl = planes[nd["plane"]]
        side = (np.einsum("ij,ij->i", pts[act], pl["n"].astype(np.float64)) - pl["d"]) < 0
        node[act] = nd["child"][np.arange(len(act)), side.astype(int)]
        act = act[node[act] >= 0]
    leaf = -(node + 1)
    opaque = (shader_cflags[brushes["shader"]] & CONTENTS_SOLID).astype(bool) & ~(shader_cflags[brushes["shader"]] & CONTENTS_TRANSLUCENT).astype(bool)
    out = np.zeros(len(pts), bool)
    order = np.argsort(leaf, kind="stable")
    bounds = np.flatnonzero(np.diff(leaf[order])) + 1
    for grp in np.split(order, bounds):
        lf = leafs[leaf[grp[0]]]
        for bi in leafbrushes[lf["fb"]:lf["fb"] + lf["nb"]]:
            if not opaque[bi]:
                continue
            br = brushes[bi]
            pl = planes[sides[br["fs"]:br["fs"] + br["ns"]]["plane"]]
            d = pts[grp] @ pl["n"].astype(np.float64).T - pl["d"][None]
            out[grp] |= (d <= eps).all(1)
    return out


def solid_tree(data):
    """BSP nodes and per-leaf solid flags (cluster -1) in the tracer's binary layout."""
    L = bsp_lumps(data)
    planes = np.frombuffer(bytes(L[2]), dtype=np.dtype([("n", "<f4", 3), ("d", "<f4")]))
    nodes = np.frombuffer(bytes(L[3]), dtype=np.dtype([("plane", "<i4"), ("child", "<i4", 2), ("mm", "<i4", 6)]))
    leafs = np.frombuffer(bytes(L[4]), dtype=np.dtype([("cluster", "<i4"), ("area", "<i4"), ("rest", "<i4", 10)]))
    bn = np.zeros(len(nodes), dtype=np.dtype([("n", "<f4", 3), ("d", "<f4"), ("c", "<i4", 2)]))
    bn["n"], bn["d"], bn["c"] = planes["n"][nodes["plane"]], planes["d"][nodes["plane"]], nodes["child"]
    solid = (leafs["cluster"] < 0).astype(np.uint8)
    return np.int32(len(bn)).tobytes() + bn.tobytes() + np.int32(len(solid)).tobytes() + solid.tobytes()


def trace_segments(tris, origins, ends, tag="t", tree=None):
    """Return bool occlusion for segments origin->end against triangles (native BVH).

    tree: optional solid_tree() bytes; segments through solid BSP leaves are occluded too.
    In process (native.py, same tracer code) unless RELIGHT_NATIVE=0; then segtrace.exe through files.
    """
    from tools.rend2.relight_probe import native
    if native.enabled():
        return native.trace(tris, origins, ends, tree)
    SCRATCH.mkdir(parents=True, exist_ok=True)
    tp, sp, op = SCRATCH / (tag + "_tris.bin"), SCRATCH / (tag + "_segs.bin"), SCRATCH / (tag + "_out.bin")
    np.ascontiguousarray(tris, np.float32).tofile(tp)
    np.ascontiguousarray(np.concatenate([origins, ends], 1), np.float32).tofile(sp)
    cmd = [str(TRACER), str(tp), str(sp), str(op)]
    if tree is not None:
        bp = SCRATCH / (tag + "_bsp.bin")
        bp.write_bytes(tree)
        cmd.append(str(bp))
    subprocess.run(cmd, check=True)
    return np.fromfile(op, np.uint8).astype(bool)
