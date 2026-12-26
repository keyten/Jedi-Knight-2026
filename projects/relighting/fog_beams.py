"""Extract exact open beam hulls from RC assets, without replacing any shader."""
import hashlib
import json
import math
import struct
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from .sh17 import Resources, bg

MATERIALS = {"models/map_objects/imp_mine/minelamp_on", "models/map_objects/wedge/minelamp_on2"}
OUT = Path("build/fog-families/beam-shapes.pk3")


def hull(points, indices):
    # UV seams duplicate vertices. Open boundary edges form the two ends.
    pts = sorted(set(points))
    triangles = [pts.index(points[int(i)]) for i in indices]
    if len(pts) != 8 or len(triangles) != 24:
        raise ValueError("unexpected mesh")
    edges = Counter()
    for j in range(0, 24, 3):
        a, b, c = triangles[j:j+3]
        edges.update(tuple(sorted(e)) for e in ((a,b), (b,c), (c,a)))
    boundary = {i: [] for i in range(8)}
    for (a,b), count in edges.items():
        if count == 1:
            boundary[a].append(b)
            boundary[b].append(a)
    rings = []
    for i in boundary:
        if any(i in r for r in rings):
            continue
        ring = [i]
        while len(ring) < 4:
            ring.append(next(x for x in boundary[ring[-1]] if x not in ring))
        if i not in boundary[ring[-1]]:
            raise ValueError("open rim")
        rings.append(ring)
    def perimeter(r):
        return sum(math.dist(pts[a], pts[b]) for a, b in zip(r, r[1:]+r[:1]))
    near, far = sorted(rings, key=perimeter)
    # Choose actual longitudinal edges rather than diagonals of the quads.
    options = []
    for r in (far, far[::-1]):
        for offset in range(4):
            f = r[offset:] + r[:offset]
            if all(tuple(sorted(e)) in edges for e in zip(near,f)):
                options.append((sum(math.dist(pts[a], pts[b]) for a,b in zip(near,f)), f))
    far = min(options)[1]
    return dict(vertices=pts, near=near, far=far, triangles=triangles)


def md3(raw):
    pos, = struct.unpack_from("<i", raw, 100)
    for index in range(struct.unpack_from("<i", raw, 84)[0]):
        ns, nv, nt, it, ish, _, ix, end = struct.unpack_from("<8i", raw, pos+76)
        if ns:
            name = raw[pos+ish:pos+ish+64].split(b"\0")[0].decode("latin1").lower()
            shader = name.replace(chr(92), "/").rsplit(".",1)[0]
            if shader in MATERIALS:
                if ns != 1 or struct.unpack_from("<i", raw, pos+72)[0] != 1:
                    raise ValueError("animated or multi-skin surface")
                xyz = [tuple(v/64 for v in struct.unpack_from("<3h", raw, pos+ix+j*8)) for j in range(nv)]
                yield dict(surface=index, shader=shader, **hull(xyz, struct.unpack_from(f"<{nt*3}i", raw, pos+it)))
        pos += end


def bsp_rows(world):
    for index, s in enumerate(world.surfs):
        shader = world.shader_names[s["shader"]].lower()
        if shader in MATERIALS:
            v, i = s["fv"], s["fi"]
            xyz = [tuple(map(float, p)) for p in world.verts["xyz"][v:v+s["nv"]]]
            yield dict(surface=index, shader=shader, **hull(xyz, world.indexes[i:i+s["ni"]]))


def main():
    records = {}
    with ExitStack() as stack:
        files = Resources(Path("build/campaign19/sp/install/base"), stack)
        rc = stack.enter_context(ZipFile("build/lighting-rc/improv_20_lightscene.pk3"))
        maps = {"maps/" + json.loads(rc.read(k))["map"] + ".bsp"
                for k in rc.namelist() if k.endswith(".lightscene.json")}
        for path in sorted(maps | {k for k in files if k.endswith(".md3")}):
            data = files.read(path)
            if b"minelamp_on" not in data.lower():
                continue
            model = path.endswith(".md3")
            beams = list(md3(data) if model else bsp_rows(bg.bsp.Bsp(Path(path).stem, files)))
            if beams:
                records[path] = dict(space="model" if model else "world",
                                     sha256=hashlib.sha256(data).hexdigest(), beams=beams)
    OUT.parent.mkdir(exist_ok=True, parents=True)
    with ZipFile(OUT, "w") as archive:
        archive.writestr(ZipInfo("lighting/beam-shapes.json"),
                         json.dumps(dict(version=1, assets=records), indent=1, allow_nan=False),
                         compress_type=ZIP_DEFLATED)
    print(OUT, Counter(r["space"] for r in records.values() for _ in r["beams"]))


if __name__ == "__main__":
    main()
