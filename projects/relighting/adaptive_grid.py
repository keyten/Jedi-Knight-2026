"""Build local adaptive SH patches from verified rooms4 scenes."""
import argparse
from functools import lru_cache
from itertools import product
import io
import json
from pathlib import Path
import time
from unittest.mock import patch

import numpy as np
from PIL import Image

from . import bake_grid as bg
from . import adaptive_reader as cpu
from .grid_positions import Space, place, open_segment

PILOTS = {
    "t3_hevil": [[512, -704, -758], [512, 448, 1802]],
    "vjun2": [[1918, 1009, 248]],
    "t3_rift": [[2400, 398, -2268]],
    "t3_stamp": [[-4836, 1088, 560], [-6304, 32, -224]],
}
Y = np.array([.2126, .7152, .0722])
BASIS = bg.basis(bg.AXES)


def metrics(a):
    sh = a[..., :27].reshape(*a.shape[:-1], 9, 3)*1e-4
    rgb = sh[..., 0, :]*.2820947918
    axes = np.maximum(0, BASIS@sh)@Y
    return np.concatenate([(rgb@Y)[..., None], rgb, axes, a[..., 27:]], axis=-1)


def verify_alpha(folder, base, data):
    """Keep optional receipt bound to both the base and the signed refinement."""
    path = folder/"grid.alpha.json"
    signature = base["identity"].get("alphaVisibility")
    cpu.require(signature == data["settings"].get("alphaVisibility"))
    cpu.require(path.is_file() == ("alpha.json" in base["files"]) == bool(signature))
    if signature:
        from .alpha_visibility import digest
        raw = path.read_bytes()
        proof = json.loads(raw)
        cpu.require(bg.sha(raw) == base["files"]["alpha.json"]
                    and proof["signature"] == digest(proof["inputs"]) == signature
                    and proof["base"] == data["inputs"]["base"])


def verify(root, files):
    manifest = json.loads((root/"manifest.json").read_bytes())
    for name, item in manifest.items():
        raw = (root/"maps"/(name+".lightscene.json")).read_bytes()
        scene = json.loads(raw)
        if (scene["map"] != name or len(raw) != item["bytes"] or bg.sha(raw) != item["sha256"]
                or scene["bspSha256"] != bg.sha(bg.bsp.read_member(files, "maps/"+name+".bsp"))):
            raise ValueError("manifest/BSP mismatch "+name)
    return manifest


class Scene:
    def __init__(self, name, root, out, files, targets, manifest, *, include_empty_styles=False):
        src = root/"maps"
        transport = manifest[name].get("tubeTransport")
        if targets is not None:
            # Cover the outermost halo and its coarse interpolation stencil.
            offsets = np.array(list(product(range(-160, 161, 32), repeat=3)))
            pts = (np.array(targets)[:, None]+offsets).reshape(-1, 3)
            with patch.object(bg, "ROOT", src):
                bg.generate(name, files, relocate=True, pilot_points=pts, output=out,
                            transport=transport, include_empty_styles=include_empty_styles)
        folder = out/name/"lighting"
        raw = bg.bsp.read_member(files, "maps/"+name+".bsp")
        self.layout, self.coarse, self.identity = cpu.base(
            folder, bg.sha(raw), manifest[name]["sha256"])
        scene_bytes = (out/(name+".lightscene.json")).read_bytes()
        if bg.sha(scene_bytes) != self.identity["scene"]:
            raise ValueError("stale pilot scene")
        self.scene = bg.load_scene(scene_bytes)
        self.cookies = {}
        for source in self.scene["sources"]:
            cookie = source["emitter"].get("cookie")
            if cookie and cookie["path"] not in self.cookies:
                data = bg.bsp.read_member(files, cookie["path"].lower())
                self.cookies[cookie["path"]] = np.asarray(Image.open(io.BytesIO(data)).convert("RGB"))/255
        world = bg.bsp.Bsp(name, files)
        lumps = bg.bsp.bsp_lumps(raw)
        self.space = Space(lumps, world.shader_cflags)
        rho = np.fromfile(folder/"grid.rho", "<f4").reshape(32, 3).astype(float)
        self.g = bg.Geometry(world, rho)
        from . import strip_policy
        self.strip_signature = strip_policy.signature(json.loads((folder/"grid.json").read_bytes()))
        if self.strip_signature:
            self.g.rect_correction = strip_policy.correction
        from .alpha_visibility import restore
        restore(self.g, files, folder)
        self.alpha_hash = self.g.masks.signature if hasattr(self.g, "masks") else None
        receipt = folder/"grid.transport.json"
        if transport is not None or receipt.exists():
            from .tube_surface import configure
            if transport is None or json.loads(receipt.read_bytes()) != dict(
                    base=self.identity["base"], transport=transport):
                raise ValueError("tube transport mismatch")
            configure(self.g, self.scene, transport)
            self.transport_hash = cpu.sha(cpu.encode(transport))
        records = np.frombuffer(lumps[15], "u1").reshape(-1, 30)[np.frombuffer(lumps[17], "<u2")]
        styles = records[:, 24:28]
        compatible = bg.empty_style_nodes(records) if include_empty_styles else (styles == [0, 255, 255, 255]).all(1)
        self.styles = np.where(styles[:, 0] == 255, 0, np.where(compatible, 1, -1))
        self.clear = lru_cache(16384)(self._clear)
        self.region = lru_cache(4096)(self._region)
        self.line = lru_cache(65536)(self._line)
        self.masks = (self.disk(np.array([v[0] for v in self.coarse.values()])) @ [1, 2, 4, 8]).tolist()

    def _clear(self, p):
        q = np.array(p)
        return min(self.space.leaf(q)[:2]) >= 0 and all(
            d.max() > 0 for _, d in self.space.nearby(q, 1))

    def valid(self, p):
        return self.clear(tuple(p))

    def _region(self, low, high):
        # Conservative broad phase for many rays in the same small volume.
        center = (np.array(low)+high)*32.
        extent = (np.array(high)-low)*32.
        return [(n, n@center-a) for n, a in self.space.nearby(center, np.linalg.norm(extent)+.01)
                if np.all(a <= abs(n)@extent+.01)]

    def _line(self, start, end):
        p, q = np.array(start), np.array(end)
        d = q-p
        length = np.linalg.norm(d)
        if not self.valid(q) or not self.valid(p):
            return False
        if length < 1e-7:
            return True
        region = self.region(tuple(np.minimum(p, q)//64), tuple(np.maximum(p, q)//64+1))
        brushes = ((n, n@p-dist) for n, dist in region)
        if not open_segment(brushes, d):
            return False
        _, t = self.g.trace(p[None], (d/length)[None])
        return t[0] >= length

    def visible(self, p, q):
        return self.line(tuple(p), tuple(q))

    def disk(self, p):
        sun = self.scene["environment"]["directional"]
        if not sun:
            return np.zeros((len(p), 4), int)
        from .adaptive_sun import rays as disk_rays
        rays = disk_rays(sun)
        return np.column_stack([self.g.sky[bg.visibility(self.g, p, np.broadcast_to(d, p.shape))[0]]
                                for d in rays]).astype(int)

    def trace(self, points):
        p = np.asarray(points, float)
        sh = bg.bake(self.g, self.scene, self.cookies, p)[:, :9]
        return np.column_stack((sh.reshape(-1, 27), self.disk(p)))

    def reader(self, layer):
        return cpu.Reader(self.layout, self.coarse, self.styles, self.valid, self.visible, layer)


def pack(data):
    return cpu.encode(dict(data, sha256=bg.sha(cpu.encode(data))))


def select(scene, reader, candidates, h, cfg):
    probes = np.vstack(([0., 0., 0.], bg.AXES*.38))
    groups, points = {}, []
    for key in sorted(candidates):
        center = np.array(key)+h*.5
        group = {}
        for j, p in enumerate(center+h*probes):
            if scene.valid(p):
                group[j] = len(points)
                points.append(p)
        if group:
            groups[key] = group
    if not points:
        return [], {}
    reference = metrics(scene.trace(points))
    scores, reasons = [], dict(wall=0, support=0, error=0)
    for key, group in groups.items():
        wall = any(not scene.visible(points[group[j]], points[group[j+3]])
                   for j in range(1, 4) if j in group and j+3 in group)
        weak, err = False, 0.
        for k in group.values():
            log = []
            a = reader.sample(points[k], log=log)
            if not log:
                continue
            _, total, count, blocked, _ = log[-1]
            weak |= a is None or total < .6 or count < 2
            wall |= blocked > 0
            if a is not None:
                diff = abs(metrics(a)-reference[k])
                err = max(err, diff[:10].max()/cfg["error"], diff[10:].max()/cfg["disk"])
        reasons["wall"] += int(wall)
        reasons["support"] += int(weak)
        reasons["error"] += int(err > 1)
        if wall or weak or err > 1:
            scores.append((not weak, not wall, -float(err), key))
    return [x[-1] for x in sorted(scores)], reasons


def shadow_children(scene, reader, parents, existing, tolerance):
    """Prioritize resolved disk inside existing 16-unit cores."""
    sun = scene.scene["environment"]["directional"]
    if not sun or not parents:
        return []
    cells = sorted({tuple(q.tolist()) for c in parents for q in np.array(c)+8*cpu.CORNERS}-set(existing))
    if not cells:
        return []
    probes = np.vstack(([0,0,0],bg.AXES*.38))
    points = (np.array(cells)[:,None,:]+4+8*probes).reshape(-1,3)
    masks = scene.disk(points)
    # One fully missed disk changes luminance by this much in the DC metric.
    disk_dc = .2820947918**2*(sun["directNormalLux"]*1e-4)*np.dot(sun["colorY1"],Y)
    scores = np.zeros(len(cells))
    for i,p in enumerate(points):
        got = reader.sample(p)
        if got is not None:
            scores[i//len(probes)] = max(scores[i//len(probes)],
                                         abs(np.mean(got[27:]-masks[i]))*disk_dc)
    return [cells[i] for i in np.argsort(-scores,kind="stable") if scores[i] > tolerance]


def build(scene, path, cfg, *, allow_shadow_children=True):
    origin, step, dims = scene.layout
    end = origin+step*(dims-1)
    if getattr(scene, "transport_hash", None):
        cfg["tubeTransport"] = scene.transport_hash
    if getattr(scene, "strip_signature", None):
        cfg["rectIntegral"] = scene.strip_signature
    if getattr(scene, "alpha_hash", None):
        cfg["alphaVisibility"] = scene.alpha_hash
    data = dict(version=1, inputs=scene.identity, settings=cfg, levels=[], nodes=[], disk=scene.masks)
    settings_hash = bg.sha(cpu.encode(cfg))
    neighborhoods = {tuple(target) for target in cfg.get("neighborhoods", [])}
    used = set()
    layer = None
    stats = []
    for depth in range(cfg["depth"]):
        h = 64 >> depth
        # Preserve level indices for the native reader and SunArea.
        compatible = not np.any(step % h)
        if not compatible and not cfg.get("sparseLevels"):
            raise ValueError("pilot requires BSP axes divisible by 64")
        cells = set()
        for target in cfg["targets"] if compatible else ():
            radius = 12 if tuple(target) in neighborhoods else cfg["radius"]
            lo, hi = [(target-origin+s*radius)//h for s in (-1, 1)]
            for c in product(*(range(a, b+1) for a, b in zip(lo, hi))):
                q = origin+h*np.array(c)
                if np.all((q >= origin) & (q+h <= end)):
                    cells.add(tuple(q.tolist()))
        reader = scene.reader(layer)
        selected, reasons = select(scene, reader, cells, h, cfg)
        children = []
        if h == 8 and allow_shadow_children and cfg.get("sunEdges") and cfg.get("shadowChildren"):
            children = shadow_children(scene,reader,data["levels"][-1][1],selected,cfg["error"])
            reasons["shadowChildren"] = len(children)
            selected.extend(children)
        core, new = [], set()
        # Charge the entire stencil before baking, including rejected positions.
        previous = sum(len(v) for _, v in data["levels"])
        for key in selected:
            extra = {tuple(q) for q in np.array(key)+h*STENCIL
                     if np.all((origin <= q) & (q <= end)) and np.any((q-origin) % step)}-used
            count = len(used)+len(new | extra)
            estimate = 4096+len(scene.masks)*3+1024*count+2048*(previous+len(core)+1)
            if count > cfg["nodes"] or estimate > cfg["memory"]:
                continue
            new.update(extra)
            core.append(key)
        used.update(new)
        data["levels"].append([h, sorted(core)])
        if new:
            xyz = np.array(sorted(new))
            keep, records = place(scene.space, scene.g, xyz)
            xyz, delta = xyz[keep], records["delta"][keep]
            if len(xyz):
                values = scene.trace(xyz+delta).astype("f")
                for q, d, v in zip(xyz, delta, values):
                    data["nodes"].append(q.tolist()+d.tolist()+v.tolist())
        if h == 8 and cfg.get("sunEdges"):
            from .adaptive_sun import edge_data
            edge = edge_data(scene, core)
            if edge and len(pack(dict(data, edge=edge))) <= cfg["memory"]:
                data["edge"] = edge
            elif any(key in children for key in core):
                # Extra children are selected for disk resolution. Keep the original
                # selection if its expanded triangle lists cannot be published.
                return build(scene, path, cfg, allow_shadow_children=False)
        blob = pack(data)
        if len(blob) > cfg["memory"]:
            raise ValueError("serialized budget exceeded")
        path.write_bytes(blob)
        layer = cpu.load(path, scene.identity, scene.layout, scene.coarse, settings_hash)
        if layer is None:
            raise ValueError("sidecar failed readback")
        stats.append(dict(step=h, candidates=len(cells), selected=len(selected), accepted=len(core),
                          reasons=reasons, sunCells=len(data.get("edge", {}).get("cells", [])), nodes=len(data["nodes"]), bytes=len(blob)))
        print(stats[-1], flush=True)
    return scene.reader(layer), stats


STENCIL = np.array(list(product(range(-1, 3), repeat=3)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("build/relighting/rooms4"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--depth", type=int, choices=range(1, 5), default=4)
    parser.add_argument("--nodes", type=int, default=5000)
    parser.add_argument("--memory", type=int, default=4194304)
    parser.add_argument("--maps", nargs="+")
    parser.add_argument("--targets", type=Path, help="JSON map to integer xyz arrays")
    args = parser.parse_args()
    if args.memory < 8192 or args.memory > 64 << 20 or args.nodes < 0:
        parser.error("invalid budget")
    args.output.mkdir(parents=True, exist_ok=False)
    files = bg.bsp.archive_view()
    manifest = verify(args.root, files)
    targets = PILOTS if not args.targets else json.loads(args.targets.read_bytes())
    for name in args.maps or targets:
        positions = np.asarray(targets[name])
        if (name not in manifest or positions.ndim != 2 or positions.shape[1] != 3
                or positions.dtype.kind != "i" or np.any(abs(positions) > 1000000)):
            parser.error("invalid map or targets")
        start = time.perf_counter()
        cfg = dict(targets=targets[name], sunEdges=True, radius=12, error=.025, disk=.25, depth=args.depth,
                   nodes=args.nodes, memory=args.memory, generator="rooms4-adaptive-1")
        scene = Scene(name, args.root, args.output, files, cfg["targets"], manifest)
        path = args.output/name/"lighting/grid.sh1"
        _, stats = build(scene, path, cfg)
        summary = dict(seconds=time.perf_counter()-start, stats=stats, inputs=scene.identity,
                       settings=bg.sha(cpu.encode(cfg)), sidecar=bg.sha(path.read_bytes()))
        (path.parent/"build.json").write_bytes(cpu.encode(summary))
        print(name, summary["seconds"], flush=True)


if __name__ == "__main__":
    main()
