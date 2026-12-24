"""Build a 27Z atmosphere archive with the Academy's BSP shaft hulls."""
import argparse
from copy import deepcopy
from collections import defaultdict
from hashlib import sha256
from itertools import combinations
import json
from math import sqrt
from struct import iter_unpack, unpack_from
from zipfile import ZIP_DEFLATED, ZipFile

DUST = "textures/common/dark_dust"
ACADEMY = {f"academy{i}": first for i, first in enumerate((380, 365, 361, 366, 365, 781), 1)}


def records(bsp, lump, layout):
    offset, length = unpack_from("<ii", bsp, 8 + 8 * lump)
    return list(iter_unpack(layout, bsp[offset:offset + length]))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def hull_corners(planes):
    points = set()
    for a, b, c in combinations(planes, 3):
        bc, ca, ab = cross(b, c), cross(c, a), cross(a, b)
        determinant = dot(a, bc)
        if abs(determinant) < 1e-6:
            continue
        point = tuple((a[3] * bc[i] + b[3] * ca[i] + c[3] * ab[i]) / determinant for i in range(3))
        if all(dot(plane, point) <= plane[3] + .02 for plane in planes):
            points.add(tuple(round(coordinate, 4) for coordinate in point))
    if len(points) < 4:
        raise ValueError("shaft brush does not enclose a volume")
    return sorted(points)


def shaft_hulls(bsp, first_surface):
    shaders = [raw.split(b"\0", 1)[0].decode("ascii") for raw, *_ in records(bsp, 1, "<64sii")]
    planes = records(bsp, 2, "<4f")
    world = records(bsp, 7, "<6f4i")[0]
    brushes = records(bsp, 8, "<3i")
    sides = records(bsp, 9, "<3i")
    faces = records(bsp, 13, "<23i12f2i")
    ids = [i for i, face in enumerate(faces) if shaders[face[0]] == DUST]
    if ids != list(range(first_surface, first_surface + 71)):
        raise ValueError(f"unexpected stock surface set: {ids}")
    if not all(world[6] <= i < world[6] + world[7] and faces[i][2] == 1 for i in ids):
        raise ValueError("expected planar main world surfaces")
    columns = defaultdict(list)
    for first, count, _ in brushes[world[8]:world[8] + world[9]]:
        brush_sides = sides[first:first + count]
        if not any(surface in ids for _, _, surface in brush_sides):
            continue
        # Order the clip planes to reject the narrow lateral slabs first.
        hull = sorted((planes[i] for i, _, _ in brush_sides),
                      key=lambda plane: (-abs(plane[0]), -abs(plane[1]), plane))
        points = hull_corners(hull)
        mins = [min(p[axis] for p in points) for axis in range(3)]
        maxs = [max(p[axis] for p in points) for axis in range(3)]
        center = [(lo + hi) / 2 for lo, hi in zip(mins, maxs)]
        if abs(mins[1] + 1536) > .02 or abs(maxs[0] - mins[0] - 64) > .02:
            raise ValueError(f"unexpected shaft aperture: {mins} .. {maxs}")
        column = round((center[0] + 1632) / 112)
        columns[column].append((center, mins, maxs, hull, points))
    if sorted(columns) != list(range(5)) or [len(columns[i]) for i in range(5)] != [4, 3, 3, 3, 3]:
        raise ValueError("expected three levels in five windows, with the first lower shaft split")
    for pieces in columns.values():
        pieces.sort(key=lambda shaft: shaft[0][2])
    return ids, columns


def shaft_gradient(hulls):
    # Use the longest brush to recover the downhill light direction of a tier.
    main = max(hulls, key=lambda shaft: shaft[2][1] - shaft[1][1])
    flank = next(p for p in main[3] if .45 < abs(p[1]) < .65 and .75 < abs(p[2]) < .92)
    direction = [0, abs(flank[2]), -abs(flank[1])]
    normalized = sqrt(dot(direction, direction))
    direction = [v / normalized for v in direction]
    projected = [dot(direction, p) for hull in hulls for p in hull[4]]
    scale = 1 / (max(projected) - min(projected))
    return [v * scale for v in direction] + [-min(projected) * scale]


def update(doc, bsp, first):
    if sha256(bsp).hexdigest() != doc["bspSha256"]:
        raise ValueError("atmosphere and BSP checksums disagree")
    surfaces, columns = shaft_hulls(bsp, first)
    zones = {zone["id"]: zone for zone in doc["zones"]}
    for column, hulls in sorted(columns.items()):
        split = column == 0
        tiers = (hulls[:-2], hulls[-2:-1], hulls[-1:])
        for tier, pieces in enumerate(tiers):
            zone_id = f"sun-{column}-{tier}"
            original = zones[zone_id]
            gradient = shaft_gradient(pieces)
            for piece, (center, mins, maxs, planes, _) in enumerate(pieces):
                zone = original
                if split and tier == 0 and piece:
                    zone = deepcopy(original)
                    zone["id"] = zone_id + "-continuation"
                    doc["zones"].append(zone)
                zone.update(Shape="box", Origin=center, Angles=[0, 0, 0],
                            Size=[(hi - lo) / 2 + .125 for lo, hi in zip(mins, maxs)],
                            Shaft=dict(planes=[{"p": [-x, -y, -z, d]} for x, y, z, d in planes],
                                       gradient=gradient))
    doc["BspShafts"] = dict(material=DUST, surfaces=surfaces)
    return doc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", help="original assets0.pk3")
    parser.add_argument("atmosphere", help="AIR6 v5 atmosphere archive")
    parser.add_argument("output")
    args = parser.parse_args()
    files = {}
    with ZipFile(args.assets) as assets, ZipFile(args.atmosphere) as old:
        for name in old.namelist():
            files[name] = old.read(name)
        for level, first in ACADEMY.items():
            name = f"lighting/atmosphere/{level}.json"
            bsp = assets.read(f"maps/{level}.bsp")
            doc = update(json.loads(files[name]), bsp, first)
            files[name] = json.dumps(doc, indent=2).encode("ascii") + b"\n"
    with ZipFile(args.output, "x", ZIP_DEFLATED) as out:
        for name, data in files.items():
            out.writestr(name, data)


if __name__ == "__main__":
    main()

