"""Offline mip-zero visibility for static, depth-writing alpha tests."""
import hashlib
import io
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

from tools.rend2.stock_lights.extract import lex, shader_definitions
from . import bake_grid as bg


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def parse(raw):
    words = [t.strip('"').lower() for t, _, _ in lex(raw)]
    stages, top, stage = [], [], None
    for token in words[2:-1]:
        if token == "{":
            stage = []
            stages.append(stage)
        elif token == "}":
            stage = None
        else:
            (stage if stage is not None else top).append(token)
    if "q3map_alphashadow" not in top or "deformvertexes" in top or "skyparms" in top:
        raise ValueError("requires static q3map_alphashadow")
    if "cull" not in top or top[top.index("cull")+1:][:1] not in (["twosided"], ["none"], ["disable"]):
        raise ValueError("requires two-sided mask")
    if any(t in words for t in ("animmap", "oneshotanimmap", "videomap", "animmapcomp", "animmapnocomp")):
        raise ValueError("animated shader")
    if not stages or any("depthfunc" not in s or s[s.index("depthfunc")+1:][:1] != ["equal"]
                         or "alphafunc" in s or "depthwrite" in s for s in stages[1:]):
        raise ValueError("ambiguous depth stages")
    s = stages[0]
    # Positive grammar: unknown directives (animation, vertex alpha, tcMod,
    # non-base tcGen, etc.) must never silently become a static cutout.
    args = {}
    widths = dict(map=1, clampmap=1, alphafunc=1, depthwrite=0, tcgen=1,
                  alphagen=1, rgbgen=1, blendfunc=2, glow=0)
    while s:
        key = s[0]
        if key not in widths or key in args or len(s) <= widths[key]:
            raise ValueError("unsupported stage token "+key)
        args[key] = s[1:1+widths[key]]
        s = s[1+widths[key]:]
    if (("map" in args) == ("clampmap" in args) or "depthwrite" not in args
            or args.get("tcgen", ["base"])[0] not in ("base", "texture")
            or args.get("alphagen", ["identity"]) != ["identity"]
            or args.get("alphafunc", [""])[0] not in ("ge128", "lt128", "gt0")):
        raise ValueError("ambiguous alpha or UV")
    return (args.get("map") or args["clampmap"])[0], "clampmap" in args, args["alphafunc"][0]


def sample(mask, uv, clamp, mode):
    h, w = mask.shape
    xy = (np.clip(uv, 0, 1) if clamp else uv % 1)*[w, h]
    def fetch(i, j):
        if clamp:
            return mask[j.clip(0, h-1), i.clip(0, w-1)]
        return mask[j % h, i % w]
    if mode == "point":
        return fetch(*np.floor(xy).astype(int).T)
    x, y = (xy-.5).T
    i, j = np.floor([x, y]).astype(int)
    u, v = x-i, y-j
    return ((1-v)*((1-u)*fetch(i, j)+u*fetch(i+1, j))
            + v*((1-u)*fetch(i, j+1)+u*fetch(i+1, j+1)))


def texture(files, name):
    # Never guess between different extensions or synthesize alpha from RGB.
    stem = name.rsplit(".", 1)[0]
    paths = [stem+"."+ext for ext in ("png", "tga", "jpg", "jpeg", "dds", "bmp")
             if stem+"."+ext in files]
    if len(paths) != 1 or not paths[0].endswith((".png", ".tga")):
        raise ValueError("missing or ambiguous image "+name)
    path = paths[0]
    raw = bg.bsp.read_member(files, path)
    with Image.open(io.BytesIO(raw)) as im:
        if "A" not in im.getbands() or getattr(im, "is_animated", False):
            raise ValueError("requires static alpha channel")
        return np.array(im.getchannel("A")), dict(image=path, imagePack=files[path][0].name,
                                                  imageSha256=bg.sha(raw))


def definitions(files, names):
    result = defaultdict(list)
    needles = [name.encode("latin1") for name in names]
    for path in sorted(files):
        if not path.startswith("shaders/") or not path.endswith(".shader"):
            continue
        raw = bg.bsp.read_member(files, path)
        lower = raw.lower()
        # Include non-alpha duplicates, too.
        if not any(n in lower for n in needles):
            continue
        for name, rec in shader_definitions(raw.decode("latin1")):
            if name in names:
                result[name].append((path, rec))
    return result


class Masks:
    def __init__(self, g, files, mode):
        if mode not in ("point", "bilinear"):
            raise ValueError("invalid alpha filter")
        self.mode = mode
        self.stats = Counter(rays=0, skipped=0, exhausted=0, retraced=0)
        self.inputs = dict(algorithm="static-alpha-v1", filter=mode, channel="A", mip=0,
                           advance=.01, limit=8, materials={}, fallback={},
                           code=[bg.sha(Path(p).read_text(encoding="utf8").encode()) for p in (__file__, bg.__file__)])
        self.index = np.full(len(g.tri)+1, -1, np.int32)
        self.groups = []
        faces = defaultdict(list)
        for face, (lo, hi, name) in g.faces.items():
            faces[name.lower()].append((face, lo, hi))
        shaders = definitions(files, faces)
        self.inputs["implicitOrMissing"] = sorted(faces.keys()-shaders.keys())
        for name, records in shaders.items():
            if not any("alphafunc" in rec["text"].lower() or "q3map_alphashadow" in rec["text"].lower()
                       for _, rec in records):
                continue
            try:
                if len(records) != 1:
                    raise ValueError("duplicate definitions")
                path, rec = records[0]
                image, clamp, func = parse(rec["text"])
                mask, info = texture(files, image)
            except (ValueError, OSError) as err:
                self.inputs["fallback"][name] = [str(err), [r["sha256"] for _, r in records]]
                continue
            ids, coords = [], []
            for face, lo, hi in faces[name]:
                idx = g.world.surface_triangles(face)
                if (g.world.surfs[face]["type"] == 2 or idx is None or g.sky[lo]
                        or not np.array_equal(g.world.verts["xyz"][idx], g.tri[lo:hi])
                        or not np.isfinite(g.world.verts["st"][idx]).all()):
                    self.inputs["fallback"][str(face)] = name+" missing ordinary UV"
                    continue
                ids.extend(range(lo, hi))
                coords.extend(g.world.verts["st"][idx])
            if not ids:
                continue
            order = np.argsort(ids)
            ids = np.asarray(ids)[order]
            tri = g.tri[ids].astype(float)
            st = np.asarray(coords, float)[order]
            inv = np.linalg.pinv(tri[:, 1:]-tri[:, :1])
            # Affine form of barycentric interpolation. Only masked triangles
            # have UV data, and only actual hits pay the interpolation cost.
            self.index[ids] = len(self.groups)
            self.groups.append((ids, st[:, 0], inv@(st[:, 1:]-st[:, :1]), mask, clamp, func))
            self.inputs["materials"][name] = dict(info, shader=path, shaderPack=files[path][0].name,
                shaderSha256=rec["sha256"], clamp=clamp, func=func, triangles=len(ids),
                below128=float(np.mean(mask < 128)))
        self.signature = digest(self.inputs)

    def trace(self, g, p, d, end=np.inf):
        # Unit rays, distances relative to the original origin throughout.
        # For finite shadow rays only t < end is a blocker. EmbreeScene.run
        # can report a farther hit, which never needs a UV lookup or retry.
        hit, t = g.trace(p, d)
        self.stats["rays"] += len(p)
        if not self.groups or not len(p):
            return hit, t
        end = np.broadcast_to(end, t.shape)
        active = np.flatnonzero((self.index[hit] >= 0) & (t < end))
        for depth in range(self.inputs["limit"]+1):
            if not len(active):
                break
            active_next = []
            group = self.index[hit[active]]
            for k in np.unique(group):
                j = active[group == k]
                ids, base, grad, mask, clamp, func = self.groups[k]
                h = hit[j]
                ix = np.searchsorted(ids, h)
                rel = p[j]+d[j]*t[j, None]-g.tri[h, 0]
                uv = base[ix]+np.einsum("ni,nij->nj", rel, grad[ix])
                a = sample(mask, uv, clamp, self.mode)
                holes = (a < 128 if func == "ge128" else a >= 128 if func == "lt128" else a == 0)
                j = j[holes]
                if depth == self.inputs["limit"]:
                    self.stats["exhausted"] += len(j)
                    continue
                self.stats["skipped"] += len(j)
                advance = t[j]+self.inputs["advance"]
                more = advance < end[j]
                hit[j], t[j] = -1, np.inf
                j, advance = j[more], advance[more]
                if len(j):
                    self.stats["retraced"] += len(j)
                    h, delta = g.trace(p[j]+d[j]*advance[:, None], d[j])
                    hit[j], t[j] = h, advance+delta
                    active_next.append(j[(self.index[h] >= 0) & (t[j] < end[j])])
            active = np.concatenate(active_next) if active_next else []
        return hit, t


def restore(g, files, folder, expected=None):
    receipt = folder/"grid.alpha.json"
    if not receipt.exists():
        if expected is not None:
            raise ValueError("missing alpha receipt")
        return
    data = json.loads(receipt.read_bytes())
    masks = Masks(g, files, data["inputs"]["filter"])
    if (data["base"] != bg.sha((folder/"grid.json").read_bytes())
            or masks.inputs != data["inputs"] or data["signature"] != masks.signature
            or expected is not None and masks.signature != expected):
        raise ValueError("stale alpha receipt")
    g.masks = masks
