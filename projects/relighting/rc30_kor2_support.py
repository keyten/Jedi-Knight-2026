"""Inspect standing-player support on Kor2's static BSP brushes."""

import argparse
from collections import deque
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import struct
from zipfile import ZipFile


class Collision:
    def __init__(self, bsp, radius=16):
        if bsp[:8] != b"RBSP\x01\0\0\0":
            raise ValueError("Expected a Jedi Academy RBSP v1")

        def records(lump, fmt):
            start, size = struct.unpack_from("<2i", bsp, 8 + 8 * lump)
            return list(struct.iter_unpack("<" + fmt, bsp[start:start + size]))

        shaders = records(1, "64s2I")
        planes = records(2, "4f")
        model = records(7, "6f4i")[0]
        sides = records(9, "3i")
        self.bins = {}
        first, count = model[-2:]
        for i, (side, size, shader) in enumerate(records(8, "3i")[first:first + count], first):
            if not shaders[shader][2] & 0x1011:  # CONTENTS_SOLID | CONTENTS_PLAYERCLIP | CONTENTS_TERRAIN
                continue
            expanded = []
            for plane, _, _ in sides[side:side + size]:
                x, y, z, distance = planes[plane]
                # Test the origin of the swept box against each offset plane.
                distance += radius * (abs(x) + abs(y)) + z * (24 if z >= 0 else -40)
                expanded.append((x, y, z, distance))
            axial = {(x, y): d for x, y, z, d in expanded if z == 0 and abs(x) + abs(y) == 1}
            if len(axial) < 4:
                raise ValueError(f"Missing axial bounds on brush {i}")
            for bx in range(math.floor(-axial[-1, 0] / 128), math.floor(axial[1, 0] / 128) + 1):
                for by in range(math.floor(-axial[0, -1] / 128), math.floor(axial[0, 1] / 128) + 1):
                    self.bins.setdefault((bx, by), []).append((i, expanded))

    def floors(self, x, y):
        spans = []
        for brush, planes in self.bins.get((math.floor(x / 128), math.floor(y / 128)), ()):
            low, high, normal = -math.inf, math.inf, 0
            for nx, ny, nz, d in planes:
                distance = d - x * nx - y * ny
                if nz == 0:
                    if distance < 0:
                        break
                elif nz < 0:
                    low = max(low, distance / nz)
                elif distance / nz < high:
                    high, normal = distance / nz, nz
                if low > high:
                    break
            else:
                spans.append((low, high, normal, brush))

        # A floor inside some other expanded brush has no standing clearance.
        return sorted((z, normal, brush) for _, z, normal, brush in spans
                      if not any(lo <= z < hi - 0.125 for lo, hi, _, _ in spans))


def walk_component(collision, start, goal, bounds, step):
    """Sample standing positions connected by short, walkable static steps."""
    @lru_cache(maxsize=None)
    def heights(x, y):
        return tuple(sorted({round(z, 3) for z, normal, _ in collision.floors(x, y) if normal >= .7}))

    def snap(point):
        x, y, z = point
        return x, y, min(heights(x, y), key=lambda floor: abs(z - floor))

    start, goal = snap(start), snap(goal)
    x0, x1, y0, y1 = bounds
    seen = {start}
    pending = deque([start])
    while pending and goal not in seen:
        x, y, z = pending.popleft()
        for dx, dy in ((dx, dy) for dx in (-step, 0, step) for dy in (-step, 0, step) if dx or dy):
            if not (x0 <= x + dx <= x1 and y0 <= y + dy <= y1):
                continue
            middle = [floor for floor in heights(x + dx / 2, y + dy / 2) if abs(floor - z) <= 18]
            for floor in heights(x + dx, y + dy):
                neighbor = x + dx, y + dy, floor
                if abs(floor - z) <= 18 and neighbor not in seen and any(abs(floor - m) <= 18 for m in middle):
                    seen.add(neighbor)
                    pending.append(neighbor)
    closest = min(seen, key=lambda point: (math.dist(point, goal), point))
    return {"reached": goal in seen, "visited": len(seen), "closest": closest, "goal": goal}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("path", type=Path)
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--last", type=int)
    parser.add_argument("--connect", nargs=2, type=int, metavar=("START", "GOAL"))
    parser.add_argument("--bounds", nargs=4, type=int, default=(4550, 8000, 0, 3200))
    parser.add_argument("--step", type=int, choices=(8, 16), default=8)
    args = parser.parse_args()
    with ZipFile(args.assets) as archive:
        bsp = archive.read("maps/kor2.bsp")
    print("BSP SHA-256", hashlib.sha256(bsp).hexdigest())
    collision = Collision(bsp)
    route = json.loads(args.path.read_text())
    if args.connect:
        start, goal = (route[i] for i in args.connect)
        print(json.dumps(walk_component(collision, start, goal, args.bounds, args.step)))
        return
    for i, (x, y, z) in enumerate(route[args.first:args.last], args.first):
        nearby = [(round(floor, 2), round(normal, 3), brush)
                  for floor, normal, brush in collision.floors(x, y) if abs(floor - z) < 100]
        print(i, x, y, z, nearby)


if __name__ == "__main__":
    main()
