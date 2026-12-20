"""08C packet traces, reference decomposition and BSP context."""
import ctypes
from pathlib import Path

import numpy as np

from .adaptive_grid import bg, cpu, metrics, Y
from .audit_grid import decode
from .campaign_points import available


class Packet:
    """Prepare visibility only. All weight, style and fallback logic stays in 08A."""
    def __init__(self, scene, dll):
        self.scene = scene
        self.call = ctypes.CDLL(str(dll.resolve())).campaign_blocked
        self.call.argtypes = [ctypes.c_int]+[ctypes.c_void_p]*9
        self.call.restype = None
        s = scene.space
        lengths = [0 if b is None else len(b) for b in s.brushes]
        sides = np.concatenate([b for b in s.brushes if b is not None])
        self.tree = [np.ascontiguousarray(v) for v in (
            s.planes, s.nodes, s.leaves, s.refs, np.cumsum([0]+lengths, dtype=np.int32), sides)]
        self.ends = np.array([v[0] for v in scene.coarse.values()])
        self.good = available(s, self.ends)
        self.ids = {q:i for i,q in enumerate(scene.coarse)}

    def bind(self, reader, p):
        origin, step, dims = self.scene.layout
        cell = np.minimum(np.floor((p-origin)/step).astype(int), dims-2)
        q = origin+(cell[:,None]+cpu.CORNERS)*step
        ids = np.array([self.ids.get(tuple(x), -1) for x in q.reshape(-1,3)])
        mask = (ids >= 0) & self.good[ids]
        start = np.repeat(p, 8, axis=0)[mask]
        end = self.ends[ids[mask]]
        blocked = np.empty(len(start), "u1")
        self.call(len(start), *(v.ctypes.data for v in (start,end,*self.tree,blocked)))
        d = end-start
        length = np.linalg.norm(d, axis=1)
        _, t = self.scene.g.trace(start, bg.unit(d))
        mask[mask] = (length < 1e-7) | ((blocked == 0) & (t >= length))
        flags = mask.reshape(-1, 8)
        good = available(self.scene.space, p)
        # The reader retains the base endpoint arrays when it adds disk masks.
        current = {}
        reader.visible = lambda x,y: current[id(y)] if id(y) in current else self.scene.visible(x,y)
        for i, point in enumerate(p):
            current.clear()
            for xyz, flag in zip(q[i], flags[i]):
                node = reader.nodes.get(tuple(xyz))
                if node:
                    current[id(node[0])] = flag
            reader.valid = lambda x: good[i]
            yield point


def samples(scene, reader, points, accelerator, *, blends=None):
    """Keep historical weights; optionally record ramp, applied mix and final level weight."""
    a = np.full((len(points), 2, 31), np.nan)
    logs = np.zeros((len(points), 5, 4))
    active = np.full(len(points), -1)
    stream = points if accelerator is None else accelerator.bind(reader, points)
    for i,p in enumerate(stream):
        log = []
        mix_log = []
        base = reader.sample(p, 0, log, mix_log=mix_log if blends is not None else None)
        if base is not None:
            a[i, 0] = base
        if log:
            _, *logs0 = log[0]
            logs[i, 0] = logs0
        if reader.levels:
            log = []
            mix_log.clear()
            fine = reader.sample(p, log=log, mix_log=mix_log if blends is not None else None)
        else:
            fine = base
        if fine is not None:
            a[i, 1] = fine
        for level, support, n, blocked, alpha in log:
            logs[i, level] = support, n, blocked, alpha
            if (support >= .25 if active[i] < 0 and alpha == 1 else
                    active[i] >= 0 and support > .25 and alpha > 0):
                active[i] = level
        if blends is not None:
            remaining = float(fine is not None)
            for level, ramp, mix in reversed(mix_log):
                blends[i, level] = ramp, mix, remaining*mix
                remaining *= 1-mix
    if accelerator is not None:
        reader.visible, reader.valid = scene.visible, scene.valid
    return a, logs, active


def irradiance(scene, p):
    src = scene.scene
    env = src["environment"]
    empty = dict(env, directional=None, dome=None)
    proxy = [s for s in src["sources"] if any(s.get(k) for k in
             ("bounceProxy", "transmissionProxy", "environmentFill"))]

    def direct(data):
        return bg.illuminate(scene.g, data, scene.cookies, p)[:,0]@Y*.2820947918e-4

    full = scene.trace(p)
    direct_all = direct(src)
    disk = direct(dict(src, sources=[], environment=dict(env, dome=None)))
    dome = direct(dict(src, sources=[], environment=dict(env, directional=None)))
    local = direct_all-disk-dome
    bounce = metrics(full)[:,0]-direct_all
    proxy_dc = np.zeros(len(p))
    if proxy:
        term = bg.bake(scene.g, dict(src, sources=proxy, environment=empty), scene.cookies, p)
        proxy_dc = term[:,0]@Y*.2820947918e-4
    return full, np.column_stack([disk, dome, local, bounce, proxy_dc])


def legacy(raw, layout, p):
    lumps = bg.bsp.bsp_lumps(raw)
    old = np.frombuffer(lumps[15], "u1").reshape(-1,30)[np.frombuffer(lumps[17],"<u2")]
    origin, step, dims = layout
    x = (p-origin)/step
    corner = np.floor(x).astype(int)[:,None]+cpu.CORNERS
    inside = ((corner >= 0) & (corner < dims)).all(2)
    ids = np.ravel_multi_index(corner[:,:,::-1].transpose(2,0,1), dims[::-1], mode="clip")
    node = old[ids]
    w = np.prod(1-abs(x[:,None]-corner),2)*inside*(node[:,:,24] != 255)
    styled = ((node[:,:,24:28] != [0,255,255,255]).any(2) & (w > 0)).any(1)
    rgb = .6*decode(node[:,:,:3])+.25*decode(node[:,:,12:15])
    total = w.sum(1)
    return np.column_stack([np.einsum("ij,ijk->ik", w, rgb)/np.maximum(total[:,None],1e-12),
                            total, styled])


class Lightmaps:
    def __init__(self, w, g):
        pages, coords = [], []
        self.g = g
        for i in range(w.world_first, w.world_first+w.world_surface_count):
            s = w.surfs[i]
            shader = s["shader"]
            f = w.shader_sflags[shader]
            if not f & bg.bsp.SURF_SKY and (f & 0x200000 or
                    w.shader_cflags[shader] & bg.bsp.CONTENTS_TRANSLUCENT):
                continue
            if s["type"] == 2:
                xyz = w.patch_triangles(i)
                if xyz is None:
                    continue
                uv = w.patch_triangles(i, field="lm")[:,:,:2]
            else:
                idx = w.surface_triangles(i)
                if idx is None:
                    continue
                xyz, uv = w.verts["xyz"][idx], w.verts["lm"][idx][:,:,0]
            if not np.array_equal(g.tri[len(pages):len(pages)+len(xyz)], xyz):
                raise ValueError("lightmap triangle order")
            valid = (s["lmstyles"] == [0,255,255,255]).all()
            pages.extend([int(s["lmnum"][0]) if valid else -1]*len(xyz))
            coords.append(uv)
        if len(pages) != len(g.tri):
            raise ValueError("incomplete geometry")
        self.ids, self.coords, self.pages = np.array(pages), np.concatenate(coords), w.pages

    def context(self, p):
        rays = np.vstack([bg.AXES, bg.sphere(18)])
        d = np.tile(rays, (len(p),1))
        o = np.repeat(p, len(rays), axis=0)
        hit, t = self.g.trace(o, d)
        page = self.ids[hit]
        valid = ((hit >= 0) & ~self.g.sky[hit] & (t > .25) & (t < 480) &
                 (page >= 0) & (page < len(self.pages)))
        h = hit[valid]
        a,b,c = self.g.tri[h].astype(float).transpose(1,0,2)
        q = o[valid]+t[valid,None]*d[valid]-a
        n = np.cross(b-a,c-a)
        n /= np.maximum(bg.dot(n,n)[:,None], 1e-25)
        u = bg.dot(np.cross(q,c-a), n)
        v = bg.dot(np.cross(b-a,q), n)
        uv = np.einsum("ij,ijk->ik", np.column_stack([1-u-v,u,v]), self.coords[h])
        xy = uv*128-.5
        lo = np.floor(xy).astype(int)
        f = xy-lo
        rgb = np.zeros((len(h),3))
        for offset in ((0,0),(0,1),(1,0),(1,1)):
            x,y = np.clip(lo+offset,0,127).T
            value = np.maximum(self.pages[page[valid], y,x], .499)
            color = decode(np.where(value.sum(1,keepdims=True)<12, value.mean(1,keepdims=True), value))
            rgb += color*np.prod(np.where(offset,f,1-f),1)[:,None]
        values = np.zeros((len(hit),3))
        values[valid] = rgb
        support = valid.reshape(len(p),-1).sum(1)
        mean = values.reshape(len(p),-1,3).sum(1)/np.maximum(1,support[:,None])
        nearest = np.where(valid,t,np.inf).reshape(len(p),-1).min(1)
        return np.column_stack([mean, support, np.where(support, nearest, np.nan)])
