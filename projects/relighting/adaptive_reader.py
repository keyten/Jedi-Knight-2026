"""08A v1 CPU oracle. No baker, renderer or scene dependencies."""
import hashlib
import json
from itertools import product

import numpy as np

CORNERS = np.array(list(product((0, 1), repeat=3)))
RING = np.array(list(product((-1, 0, 1), repeat=3)))


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok):
    if not ok:
        raise ValueError("invalid adaptive grid")


def base(folder, bsp_hash, scene_hash):
    raw = (folder/"grid.json").read_bytes()
    meta = json.loads(raw)
    require(meta["version"] == 2 and meta["bspSha256"] == bsp_hash
            and meta["sceneSha256"] == scene_hash)
    blobs = []
    for suffix, key in (("bin", "array"), ("pos", "placement"), ("rho", "material")):
        blob = (folder/("grid."+suffix)).read_bytes()
        require(sha(blob) == meta[key+"Sha256"])
        blobs.append(blob)
    sh = np.frombuffer(blobs[0], [("id", "<u4"), ("value", "<f4", 27)])
    pos = np.frombuffer(blobs[1], [("delta", "<f4", 3), ("reason", "<u4")])
    require(len(pos) == len(sh) and len(blobs[2]) == 384)
    origin, step, dims = [np.array(meta[k]) for k in ("origin", "step", "dimensions")]
    coords = np.array(np.unravel_index(sh["id"], dims[::-1]))[::-1].T*step+origin
    # Full maps may have a million nodes. Allocate channels once, not per row.
    values = np.zeros((len(sh), 31))
    values[:, :27] = sh["value"]
    nodes = {tuple(q): (p, v) for q, p, v in zip(coords, coords+pos["delta"], values)}
    return (origin, step, dims), nodes, dict(base=sha(raw), scene=scene_hash, bsp=bsp_hash)


MAX_TRIANGLES = 512


class Sun:
    def __init__(self, data, levels):
        require(data["version"] == 1 and 4 <= len(levels) <= 9)
        rays = np.asarray(data["rays"], float)
        require(rays.shape == (4, 30) and np.isfinite(rays).all() and
                (abs(rays) <= 1e10).all() and
                (abs(np.linalg.norm(rays[:, :3], axis=1)-1) < 1e-5).all())
        self.d, self.sh = rays[:, :3], rays[:, 3:]
        rows = data["triangles"]
        require(all(len(row) == 10 and row[-1] in (0, 1) for row in rows))
        tri = np.array(rows, float).reshape(-1, 10)
        require(np.isfinite(tri).all() and (abs(tri) <= 16777216).all())
        self.sky = tri[:, 9]
        self.a = tri[:, :3]
        self.b = tri[:, 3:6]-self.a
        self.c = tri[:, 6:9]-self.a
        self.cells = {}
        for row in data["cells"]:
            key = tuple(row[:3])
            refs = row[3:]
            require(all(type(v) is int for v in row) and key in levels[3][1] and key not in self.cells
                    and len(refs) <= MAX_TRIANGLES and all(0 <= i < len(rows) for i in refs))
            self.cells[key] = np.array(refs, int)

    def mask(self, key, point):
        ids = self.cells[key]
        if not len(ids):
            return np.zeros(4)
        # Two-sided Moller-Trumbore. Only the first forward hit can be sky.
        s = point-self.a[ids]
        cross = np.cross(self.d[:, None], self.c[ids])
        dot = lambda a, b: np.sum(a*b, axis=-1)
        det = dot(self.b[ids], cross)
        q = np.cross(s, self.b[ids])
        with np.errstate(divide="ignore", invalid="ignore"):
            u = dot(s, cross)/det
            v = dot(self.d[:, None], q)/det
            t = dot(self.c[ids], q)/det
            hit = (abs(det) > 1e-12) & (u >= 0) & (v >= 0) & (u+v <= 1) & (t > 0)
        closest = np.where(hit, t, np.inf).argmin(1)
        return self.sky[ids[closest]]*hit.any(1)


def load(path, identity, layout, coarse, settings_hash):
    """Return None on optional-layer failure. coarse is never modified."""
    try:
        require(path.stat().st_size <= 64 << 20)
        data = json.loads(path.read_bytes())
        digest = data.pop("sha256")
        require(sha(encode(data)) == digest and data["version"] == 1
                and data["inputs"] == identity and sha(encode(data["settings"])) == settings_hash)
        origin, step, dims = layout
        end = origin+step*(dims-1)
        levels, nodes = [], {}
        cfg = data["settings"]
        detail = cfg.get("detail") == 1
        half = detail and cfg.get("half") == 1
        limit = 9 if half else 7 if detail else 4
        if half:
            require(cfg["depth"] in (8,9))
        if detail:
            require(4 < len(data["levels"]) == cfg["depth"] <= limit)
        spacing = 128 / (1 << len(data["levels"])) if detail else 8
        require(len(data["levels"]) <= cfg["depth"] <= limit and len(data["nodes"]) <= cfg["nodes"]
                and path.stat().st_size <= cfg["memory"] and
                sum(len(cells) for _, cells in data["levels"])*2048+len(data["nodes"])*160
                <= cfg["memory"])
        stencil = set()
        for h, cells in data["levels"]:
            require((type(h) is int or (half and h in (.5,.25))) and h == 64 / (1 << len(levels)) and isinstance(cells, list)
                    and (not cells or not np.any(step % h)))
            weights = {}
            previous = None
            for cell in cells:
                q = np.asarray(cell)
                require(q.shape == (3,) and q.dtype.kind in ("if" if h < 1 else "i") and
                        np.all((origin <= q) & (q <= end-h)) and not np.any((q-origin) % h))
                require(previous is None or previous < tuple(q))
                previous = tuple(q)
                stencil.update(tuple(q+h*np.array(d)) for d in product(range(-1, 3), repeat=3))
                for offset in RING:
                    weights.setdefault(tuple(q+h*offset), []).append(q)
            if h < 8:
                require(all(tuple(origin+(q-origin)//8*8) in levels[3][1] for q in weights
                            if np.all(q>=origin) and np.all(q<=end-h)))
            levels.append((h, weights))
        for row in data["nodes"]:
            require(isinstance(row, list) and len(row) == 37 and tuple(row[:3]) in stencil and all(type(x) is int or (half and type(x) is float) for x in row[:3]))
            q = np.array(row[:3])
            a = np.array(row[3:], float)
            require(a.shape == (34,) and np.isfinite(a).all() and np.linalg.norm(a[:3]) <= 1.001
                    and np.max(abs(a[3:30])) <= np.finfo("f").max and np.isin(a[30:], [0, 1]).all()
                    and np.all((origin <= q) & (q <= end)) and not np.any((q-origin) % spacing)
                    and tuple(q) not in nodes and np.any((q-origin) % step))
            nodes[tuple(q)] = q+a[:3], a[3:]
        masks = data["disk"]
        require(len(masks) == len(coarse) and all(type(m) is int and 0 <= m < 16 for m in masks))
        if "edge" in data:
            edge = Sun(data["edge"], levels)
            expected = {q for q in levels[3][1] if np.all(q >= origin) and np.all(q <= end-8)}
            require(edge.cells.keys() == expected)
            return levels, nodes, masks, edge
        return levels, nodes, masks
    except (AttributeError, IndexError, OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return None


class Reader:
    def __init__(self, layout, coarse, styles, valid, visible, layer=None):
        self.origin, self.step, self.dims = layout
        self.styles, self.valid, self.visible = styles, valid, visible
        self.nodes = dict(coarse)
        self.levels = []
        self.sun = None
        if layer:
            self.levels, extra, masks = layer[:3]
            if len(layer) == 4:
                self.sun = layer[3]
            self.nodes.update(extra)
            values = np.empty((len(coarse), 31))
            values[:, 27:] = (np.asarray(masks, dtype=np.uint8)[:, None] >> np.arange(4)) & 1
            for (q, (p, a)), row in zip(coarse.items(), values):
                row[:27] = a[:27]
                self.nodes[q] = p, row

    def sample(self, p, depth=9, log=None, *, mix_log=None, details=None, rect=None):
        p = np.asarray(p, float)
        x = (p-self.origin)/self.step
        inside = np.all((x >= 0) & (x <= self.dims-1))
        if details is not None:
            details.update(levels=[], result="outside" if not inside else "solid")
        if not inside or not self.valid(p):
            return None
        if details is not None:
            details["result"] = "support"
        value = None
        disk = None
        parent_support = 0.
        for i, (h, lookup) in enumerate([(self.step, None)]+self.levels[:depth]):
            size = (self.dims-1)*self.step//h
            u = (p-self.origin)/h
            cell = np.minimum(u.astype(int), size-1)
            lo = self.origin+cell*h
            alpha = 1.
            margin = 1.
            boxes = None
            if i:
                boxes = lookup.get(tuple(lo))
                if not boxes:
                    continue
                margin = np.clip(1.5-np.min(np.max(abs((p-boxes)/h-.5), axis=1)), 0., 1.)
                alpha = margin*margin*(3-2*margin)
                if not alpha:
                    continue
            weights = np.prod(np.where(CORNERS, u-cell, 1-(u-cell)), axis=1)
            total, count, blocked = 0., 0, 0
            acc = np.zeros(31)
            offset = np.zeros(3) if len(self.levels)>4 and i>=4 else None
            if details is not None:
                step = dict(level=i, cell=lo.tolist(), step=np.broadcast_to(h,(3,)).tolist(),
                            margin=float(margin), region="base" if not i else "core" if margin == 1 else "halo",
                            cores=[] if boxes is None else [b.tolist() for b in boxes], corners=[])
                details["levels"].append(step)
            for k, (q, weight) in enumerate(zip(lo+h*CORNERS, weights)):
                if details is not None:
                    node = self.nodes.get(tuple(q))
                    corner = dict(index=k, xyz=q.tolist(), weight=float(weight), normalized=0.,
                                  end=None if node is None else node[0].tolist(), state="zero-weight")
                    step["corners"].append(corner)
                if weight <= 0:
                    continue
                if not i:
                    idx = np.ravel_multi_index(((q-self.origin)//h)[::-1], self.dims[::-1])
                    if self.styles[idx] < 0:
                        if details is not None:
                            corner["state"] = details["result"] = "style"
                        return None
                    if not self.styles[idx]:
                        if details is not None:
                            corner["state"] = "unused-style"
                        continue
                node = self.nodes.get(tuple(q))
                if node is None:
                    if details is not None:
                        corner["state"] = "missing"
                    continue
                if not self.visible(p, node[0]):
                    if details is not None:
                        corner["state"] = "blocked"
                    blocked += 1
                    continue
                if details is not None:
                    corner["state"] = "visible"
                total += weight
                count += 1
                acc += weight*node[1]
                if offset is not None:
                    offset += weight*(node[0]-p)
                if rect is not None and i>=7:
                    contribution = rect[0].get(tuple(q))
                    if contribution is not None:
                        acc[:27] -= weight*rect[2]*contribution
            if rect is not None and i>=7:
                acc[:27] += total*rect[2]*rect[1]
            if log is not None:
                log.append((i, total, count, blocked, alpha))
            t = min(1., max(0., (total-.25)/.25))
            support_ramp = t*t*(3-2*t)
            mix = (alpha*t*t*(3-2*t) if value is not None else
                   float(margin == 1 and total >= .25))
            if offset is not None and total and value is not None:
                balance = np.clip(2-4*np.max(abs(offset))/(total*h),0.,1.)
                advantage = np.clip((parent_support-total)*4.,0.,1.)
                mix *= 1-advantage*advantage*(3-2*advantage)*(1-balance*balance*(3-2*balance))
            if mix_log is not None:
                mix_log.append((i, support_ramp, mix))
            if details is not None:
                step.update(support=float(total), geometryAlpha=float(alpha), supportRamp=float(support_ramp),
                            mix=float(mix), withBase=value is not None, interpolatedDisk=None,
                            resolvedDisk=None, visibleMask=sum(1 << c["index"] for c in step["corners"]
                                                              if c["state"] == "visible"))
                for c in step["corners"]:
                    if c["state"] == "visible":
                        c["normalized"] = c["weight"]/float(total)
                if total:
                    step["interpolatedDisk"] = (acc[27:]/total).tolist()
            if total < .25:
                continue
            if mix > 0:
                parent_support = total
            if i >= 4 and self.sun is not None:
                if disk is None:
                    key = self.origin+(lo-self.origin)//8*8
                    disk = self.sun.mask(tuple(key), p)
                mask = disk*total
                acc[:27] += (mask-acc[27:]) @ self.sun.sh
                acc[27:] = mask
                if details is not None:
                    step["resolvedDisk"] = (mask/total).tolist()
            if value is None:
                if not mix:
                    continue
                value = acc/total
            else:
                value += mix*(acc/total-value)
        if details is not None and value is not None:
            details["result"] = "ok"
            remaining = 1.
            for step in reversed(details["levels"]):
                step["finalWeight"] = float(remaining*step["mix"])
                remaining *= 1-step["mix"]
        return value
