"""Compare exported runtime area-light directions with stock BSP surface normals.

Example: --installation <game> --map hoth3 --shader textures/hoth/lights_tube
         --lights <home>/OpenJK/maps/hoth3.arealights.generated.json
Run r_ltcExtractLights in the game to create the input. Original assets stay read-only.
"""
import argparse
import json
import math
import struct
from pathlib import Path
from gallery_bsp import World


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--installation', type=Path, required=True)
    parser.add_argument('--map', required=True)
    parser.add_argument('--shader', required=True)
    parser.add_argument('--lights', type=Path, required=True)
    args = parser.parse_args()
    world = World(args.installation, args.map)
    def lump(index):
        start, length = struct.unpack_from('<ii', world.data, 8 + index * 8)
        return world.data[start:start + length]
    names = [s[0].split(b'\0')[0].decode().lower() for s in world.shaders]
    vertices, surfaces = lump(10), lump(13)
    faces = []
    for offset in range(0, len(surfaces), 148):
        shader, fog, kind, first, count = struct.unpack_from('<5i', surfaces, offset)
        if names[shader] != args.shader.lower() or kind != 1 or count < 3:
            continue
        points = [struct.unpack_from('<3f', vertices, (first + k) * 80) for k in range(count)]
        normal = struct.unpack_from('<3f', surfaces, offset + 128)
        bounds = [[min(p[k] for p in points), max(p[k] for p in points)] for k in range(3)]
        faces.append((normal, points[0], bounds))
    assert faces, 'No matching planar BSP surfaces'
    checked, errors = 0, []
    for light in json.loads(args.lights.read_text())['lights']:
        if light.get('name', '').lower() != args.shader.lower() or light.get('review'):
            continue
        center, right, up = light['center'], light['right'], light['up']
        candidates = [(abs(sum((center[k] - point[k]) * normal[k] for k in range(3))), normal)
                      for normal, point, bounds in faces
                      if all(bounds[k][0] - 1 <= center[k] <= bounds[k][1] + 1 for k in range(3))]
        assert candidates, ('No source surface for extracted light', center)
        distance, normal = min(candidates)
        assert distance < 1, ('Light left its source plane', center, distance)
        emitted = [right[1]*up[2] - right[2]*up[1], right[2]*up[0] - right[0]*up[2],
                   right[0]*up[1] - right[1]*up[0]]
        agreement = sum(a*b for a,b in zip(emitted, normal)) / max(1e-12,
            math.sqrt(sum(a*a for a in emitted) * sum(a*a for a in normal)))
        checked += 1
        if agreement < .99:
            errors.append(dict(center=center, agreement=agreement, source_normal=normal, emitted=emitted))
    assert checked, 'No accepted matching extracted lights'
    assert not errors, ('%d of %d emitters face away from the BSP surface' % (len(errors), checked), errors[:3])
    print('PASS: %d runtime %s emitters face the BSP surface hemisphere (%s)' % (checked, args.shader, args.map))


if __name__ == '__main__':
    main()
