"""Build the isolated 27K8 atmosphere overlay from AIR11 and stock BSPs."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .academy_shafts import DUST, dot, hull_corners, records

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
    low, high = map(list, (map(min, zip(*corners)), map(max, zip(*corners))))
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
            if full and material == DUST or not full and surface in old_surfaces:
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


def write_pack(path, documents):
    with ZipFile(path, "x") as pack:
        for name, doc in sorted(documents.items()):
            entry = ZipInfo(f"lighting/atmosphere/{name}.json")
            entry.compress_type = ZIP_DEFLATED
            pack.writestr(entry, json.dumps(doc, allow_nan=False, separators=(",", ":")) + "\n")


def build(assets, air11, output):
    documents = {}
    with ZipFile(assets) as stock, ZipFile(air11) as previous:
        for name in (*LARGE_MAPS, "vjun1", "vjun2", "vjun3", "hoth2"):
            bsp = stock.read(f"maps/{name}.bsp")
            doc = json.loads(previous.read(f"lighting/atmosphere/{name}.json"))
            if sha256(bsp).hexdigest() != doc["bspSha256"]:
                raise ValueError(f"{name}: BSP does not match AIR11")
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
    args = parser.parse_args()
    build(args.assets, args.air11, args.output)


if __name__ == "__main__":
    main()
