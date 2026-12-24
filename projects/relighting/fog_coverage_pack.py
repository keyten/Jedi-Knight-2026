"""Build the isolated 27K8 atmosphere overlay from AIR11 and stock BSPs."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from math import cos, pi, sin, sqrt
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .academy_shafts import DUST, cross, dot, hull_corners, records

LARGE_MAPS = {
    "taspir1": (113, 452),
    "taspir2": (111, 444),
}


def read_geometry(bsp):
    shaders = [name.split(b"\0", 1)[0].decode("ascii")
               for name, *_ in records(bsp, 1, "<64sii")]
    faces = records(bsp, 13, "<23i12f2i")
    world = records(bsp, 7, "<6f4i")[0]
    materials = {i: shaders[faces[i][0]] for i in range(world[6], world[6] + world[7])
                 if faces[i][2] == 1}
    planes = records(bsp, 2, "<4f")
    sides = records(bsp, 9, "<3i")
    brushes = records(bsp, 8, "<3i")[world[8]:world[8] + world[9]]
    return materials, [(sides[first:first + count], planes) for first, count, _ in brushes]


def planes_and_bounds(planes):
    planes = list(dict.fromkeys(planes))
    corners = hull_corners(planes)
    # Ignore bevels that only touch an edge/vertex if the remaining hull
    # provably stays inside every original halfspace.
    faces = [p for p in planes if sum(abs(dot(p, q) - p[3]) < .03 for q in corners) >= 3]
    if 4 <= len(faces) < len(planes):
        try:
            reduced = hull_corners(faces)
        except ValueError:
            reduced = []
        if reduced and all(dot(p, q) <= p[3] + .03 for q in reduced for p in planes):
            planes, corners = faces, reduced
    if len(planes) > 12:
        raise ValueError(f"shaft requires {len(planes)} planes")
    low = [min(axis) for axis in zip(*corners)]
    high = [max(axis) for axis in zip(*corners)]
    center = [(a + b) / 2 for a, b in zip(low, high)]
    size = [max(1, (b - a) / 2 + .125) for a, b in zip(low, high)]
    return planes, center, size, low[2], high[2]


def brush_zone(ids, planes):
    planes, origin, size, bottom, top = planes_and_bounds(planes)
    step = -1 / (top - bottom)
    return dict(id=f"shaft-{min(ids)}-{max(ids)}", action="add", profile="dark_dust",
                Origin=origin, Size=size, Shape="box",
                Shaft=dict(planes=[{"p": [-x, -y, -z, d]} for x, y, z, d in planes],
                           gradient=[0, 0, step, -top * step], edgeWidth=min(8, min(size) * .23)))


def connected_brushes(hulls):
    """Return connected components of hulls sharing any original draw surface."""
    by_surface = defaultdict(list)
    for index, (ids, _) in enumerate(hulls):
        for surface in ids:
            by_surface[surface].append(index)
    remaining = set(range(len(hulls)))
    for index in range(len(hulls)):
        if index not in remaining:
            continue
        pending = [index]
        remaining.remove(index)
        group = []
        while pending:
            current = pending.pop()
            ids, zone = hulls[current]
            group.append((ids, zone))
            for surface in ids:
                for peer in by_surface[surface]:
                    if peer in remaining:
                        remaining.remove(peer)
                        pending.append(peer)
        yield group


def replace_brushes(doc, bsp, full=False):
    materials, brushes = read_geometry(bsp)
    old_zones = {z["id"]: z for z in doc["zones"] if "shaftGroup" in z}
    old_surfaces = {i for g in doc["BspShaftGroups"] for i in g["surfaces"]}
    hulls = defaultdict(list)
    used = set()
    for sides, planes in brushes:
        buckets = defaultdict(set)
        for _, _, surface in sides:
            material = materials.get(surface)
            if (full and material == DUST) or (not full and surface in old_surfaces):
                buckets[material].add(surface)
        for material, ids in buckets.items():
            zone_id = f"shaft-{min(ids)}-{max(ids)}"
            if zone_id in old_zones:
                zone = old_zones[zone_id]
                used.add(zone_id)
            elif full:
                zone = brush_zone(ids, [planes[p] for p, _, _ in sides])
            else:
                continue
            hulls[material].append((ids, zone))
    linked = {i for items in hulls.values() for ids, _ in items for i in ids}
    if full:
        expected = LARGE_MAPS[doc["map"]]
        actual = (sum(map(len, hulls.values())), len(linked))
        if actual != expected or linked != {i for i, mat in materials.items() if mat == DUST}:
            raise ValueError(f"{doc['map']}: expected {expected}, got {actual}")
    elif used != old_zones.keys() or linked != old_surfaces:
        raise ValueError(f"{doc['map']}: AIR11 IDs do not round-trip to the stock brushes")
    doc["version"] = 3
    doc["BspShaftGroups"] = []
    doc["zones"] = [z for z in doc["zones"] if "shaftGroup" not in z]
    for material, items in hulls.items():
        for component in connected_brushes(items):
            ids = sorted({i for surfaces, _ in component for i in surfaces})
            group = f"brush-{ids[0]}"
            doc["BspShaftGroups"].append(dict(id=group, material=material, surfaces=ids))
            doc["zones"].extend(dict(zone, shaftGroup=group) for _, zone in component)


PATCH_MAPS = {"t1_surprise": "warm", "t2_rancor": "stall", "t1_fatal": "coldbeam"}


def subtract(a, b):
    return tuple(x - y for x, y in zip(a, b))


def unit(v):
    length = sqrt(dot(v, v))
    if length < 1e-6:
        raise ValueError("degenerate patch section")
    return tuple(x / length for x in v)


def weights(t):
    return (1 - t) ** 2, 2 * t * (1 - t), t * t


def patch_sections(controls):
    for row in range(17):
        vertical = weights(row / 16)
        ring = []
        for offset in range(0, 8, 2):
            for step in range(16):
                horizontal = weights(step / 16)
                ring.append(tuple(sum(vertical[v] * horizontal[u]
                                      * controls[v * 9 + offset + u][axis]
                                      for v in range(3) for u in range(3))
                                  for axis in range(3)))
        yield ring


def patch_zone(surface, controls, profile):
    rings = list(patch_sections(controls))
    centers = [tuple(sum(column) / len(ring) for column in zip(*ring)) for ring in rings]
    u = unit(subtract(controls[4], controls[0]))
    n = unit(cross(u, subtract(controls[2], controls[6])))
    if dot(n, subtract(centers[-1], centers[0])) < 0:
        n = tuple(-x for x in n)
    v = cross(n, u)
    ends = [dot(n, center) for center in (centers[0], centers[-1])]
    length = ends[1] - ends[0]
    if length < 2:
        raise ValueError("patch has no axial extent")
    if any(abs(dot(n, point) - end) > .125
           for ring, end in zip((rings[0], rings[-1]), ends) for point in ring):
        raise ValueError("patch end is not planar and parallel")
    planes = [(*(-x for x in n), -ends[0]), (*n, ends[1])]
    # Fit ten supporting planes to the evaluated tube, including its taper.
    # The budget allows ten sides and two caps per convex shaft.
    for k in range(10):
        angle = 2 * pi * k / 10
        radial = tuple(cos(angle) * a + sin(angle) * b for a, b in zip(u, v))
        low = max(dot(radial, point) for point in rings[0])
        high = max(dot(radial, point) for point in rings[-1])
        slope = (high - low) / length
        normal = unit(tuple(r - slope * t for r, t in zip(radial, n)))
        supports = [max(dot(normal, point) for point in ring) for ring in rings]
        offset = max(supports)
        if offset - min(supports) > 3:
            raise ValueError("patch taper departs from a single convex shaft by over 3 units")
        planes.append((*normal, offset + .025))
    _, origin, size, _, _ = planes_and_bounds(planes)
    # The narrower end is the aperture. The gradient is strongest there.
    if max(dot(subtract(point, centers[0]), subtract(point, centers[0])) for point in rings[0]) < \
       max(dot(subtract(point, centers[-1]), subtract(point, centers[-1])) for point in rings[-1]):
        gradient = [-x / length for x in n] + [ends[1] / length]
    else:
        gradient = [x / length for x in n] + [-ends[0] / length]
    return dict(id=f"patch-{surface}", action="add", profile=profile, Origin=origin,
                Size=size, Shape="box", shaftGroup=f"grid-{surface}",
                Shaft=dict(planes=[{"p": [-x, -y, -z, d]} for x, y, z, d in planes],
                           gradient=gradient, edgeWidth=4))


def replace_patches(doc, bsp):
    profile = PATCH_MAPS[doc["map"]]
    shaders = [name.split(bytes(1), 1)[0].decode("ascii")
               for name, *_ in records(bsp, 1, "<64sii")]
    faces = records(bsp, 13, "<23i12f2i")
    points = records(bsp, 10, "<3f68x")
    world = records(bsp, 7, "<6f4i")[0]
    doc["version"] = 3
    groups = doc.setdefault("BspShaftGroups", [])
    zones = doc["zones"]
    for i in range(world[6], world[6] + world[7]):
        face = faces[i]
        if face[2] != 2 or shaders[face[0]] != DUST:
            continue
        try:
            if tuple(face[-2:]) != (9, 3) or face[4] != 27:
                raise ValueError("expected a closed 9 by 3 quadratic control grid")
            controls = points[face[3]:face[3] + face[4]]
            if any(dot(subtract(controls[row], controls[row + 8]),
                       subtract(controls[row], controls[row + 8])) > .125 ** 2
                   for row in (0, 9, 18)):
                raise ValueError("patch is an open shell")
            zone = patch_zone(i, controls, profile)
        except ValueError as error:
            print(f"{doc['map']} grid-{i}: stock ({error})")
            continue
        zones[:] = [z for z in zones if z["id"] != f"beam-{i}" or "shaftGroup" in z]
        zones.append(zone)
        groups.append(dict(id=zone["shaftGroup"], material=DUST, surfaceType="grid", surfaces=[i]))


INLINE_MODELS = {
    "t2_wedge": ((30, "hanger-beams", DUST, (1, .86, .66), False),
                 (76, "inner-shell-1", DUST, (1, .86, .66), False)),
    "t3_byss": ((4, "claw-field", "textures/common/nightbeam_byss", (.05, .65, 1), False),),
    "t3_bounty": ((131, "upper-bluegrad", "textures/common/blue_gradient", (.38, .66, 1), True),),
}


def replace_inline_models(doc, bsp):
    shaders = [name.split(bytes(1), 1)[0].decode("ascii")
               for name, *_ in records(bsp, 1, "<64sii")]
    faces = records(bsp, 13, "<23i12f2i")
    models = records(bsp, 7, "<6f4i")
    points = records(bsp, 10, "<3f68x")
    sides = records(bsp, 9, "<3i")
    planes = records(bsp, 2, "<4f")
    brushes = records(bsp, 8, "<3i")
    doc["version"] = 3
    groups = doc.setdefault("BspShaftGroups", [])
    for model, name, material, color, patch in INLINE_MODELS[doc["map"]]:
        bounds = models[model]
        ids = {i for i in range(bounds[6], bounds[6] + bounds[7])
               if shaders[faces[i][0]] == material and faces[i][2] == (2 if patch else 1)}
        if not ids:
            raise ValueError(f"{doc['map']} *{model}: empty surface binding")
        density = {"hanger-beams": .00016, "claw-field": .12}.get(name, .00052)
        doc["profiles"].append(dict(id=name, Opaque=0, Noise=0, Softness=.46,
                                    Emissive=color, EmissiveDensity=density))
        hulls = []
        if patch:
            for index in sorted(ids):
                face = faces[index]
                if tuple(face[-2:]) != (9, 3) or face[4] != 27:
                    raise ValueError(f"{name}: unexpected quadratic grid {index}")
                hulls.append(({index}, patch_zone(index, points[face[3]:face[3]+27], name)))
        else:
            for first, count, _ in brushes[bounds[8]:bounds[8] + bounds[9]]:
                entries = sides[first:first + count]
                covered = {surface for _, _, surface in entries} & ids
                if covered:
                    hull = [planes[plane] for plane, _, _ in entries]
                    if len(hull) > 12:
                        # The stock compiler appends collision bevels to the design planes.
                        # Keep the 12-plane hull only if it retains every drawn face and
                        # its vertices stay inside all original planes to BSP tolerance.
                        design = hull[:12]
                        if any(surface in covered for _, _, surface in entries[12:]) or any(
                                dot(plane, point) > plane[3] + .03
                                for point in hull_corners(design) for plane in hull):
                            raise ValueError(f"{name}: cannot remove bevels from {sorted(covered)}")
                        hull = design
                    hulls.append((covered, brush_zone(covered, hull)))
        if {i for covered, _ in hulls for i in covered} != ids:
            raise ValueError(f"{name}: missing stock brush planes or controls for some surfaces")
        for component in connected_brushes(hulls):
            surfaces = sorted({i for covered, _ in component for i in covered})
            group_id = f"{name}-{surfaces[0]}"
            group = dict(id=group_id, material=material, inlineModel=model, surfaces=surfaces)
            if patch:
                group["surfaceType"] = "grid"
            groups.append(group)
            doc["zones"].extend(dict(zone, id=f"model-{zone['id']}", profile=name, shaftGroup=group_id)
                                for _, zone in component)


def write_pack(path, documents):
    with ZipFile(path, "x") as pack:
        for name, doc in sorted(documents.items()):
            entry = ZipInfo(f"lighting/atmosphere/{name}.json")
            entry.compress_type = ZIP_DEFLATED
            pack.writestr(entry, json.dumps(doc, allow_nan=False, separators=(",", ":")) + "\n")


def build(assets, air11, output, stage="a"):
    documents = {}
    with ZipFile(assets) as stock, ZipFile(air11) as previous:
        planar = (*LARGE_MAPS, "vjun1", "vjun2", "vjun3", "hoth2")
        maps = {"a": planar, "b": PATCH_MAPS, "c": INLINE_MODELS,
                "ab": (*planar, *PATCH_MAPS), "all": (*planar, *PATCH_MAPS, *INLINE_MODELS)}[stage]
        for name in maps:
            bsp = stock.read(f"maps/{name}.bsp")
            doc = json.loads(previous.read(f"lighting/atmosphere/{name}.json"))
            if sha256(bsp).hexdigest() != doc["bspSha256"]:
                raise ValueError(f"{name}: BSP does not match AIR11")
            if name in PATCH_MAPS:
                replace_patches(doc, bsp)
            elif name in INLINE_MODELS:
                replace_inline_models(doc, bsp)
            else:
                replace_brushes(doc, bsp, name in LARGE_MAPS)
            documents[name] = doc
            print(name, len(doc["BspShaftGroups"]), len(doc["zones"]),
                  sum(len(g["surfaces"]) for g in doc["BspShaftGroups"]))
    write_pack(output, documents)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path, help="stock assets0.pk3")
    parser.add_argument("air11", type=Path, help="original AIR11 archive")
    parser.add_argument("output", type=Path, help="new overlay archive")
    parser.add_argument("--stage", choices=("a", "b", "c", "ab", "all"), default="a")
    args = parser.parse_args()
    build(args.assets, args.air11, args.output, args.stage)


if __name__ == "__main__":
    main()
