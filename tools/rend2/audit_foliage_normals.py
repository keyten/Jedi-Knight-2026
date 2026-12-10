"""Audit MD3 shading-normal continuity without changing the asset.

Example: python audit_foliage_normals.py fern3_b.md3 --view -148 -96 -24
--view is in model space; it diagnoses sign(N.V) cuts inside smooth triangles.
"""
import argparse
import hashlib
import json
import math
import struct
from pathlib import Path


def audit(path, view=None):
    data = Path(path).read_bytes()
    header = struct.unpack_from('<4si64s9i', data)
    assert header[0] == b'IDP3' and header[1] == 15, 'Expected MD3 version 15'
    result = dict(asset=Path(path).name, sha256=hashlib.sha256(data).hexdigest(), surfaces=[])
    offset = header[-2]
    for _ in range(header[6]):
        h = struct.unpack_from('<4s64s10i', data, offset)
        _, name, flags, frames, shaders, count, triangles, tri_at, shader_at, uv_at, vert_at, end = h
        indices = [struct.unpack_from('<3i', data, offset+tri_at+12*i) for i in range(triangles)]
        edge_uses = {}
        for tri in indices:
            assert all(0 <= i < count for i in tri)
            for a, b in zip(tri, (tri[1], tri[2], tri[0])):
                edge_uses.setdefault(tuple(sorted((a,b))), []).append((a,b))
        surface = dict(name=name.split(b'\0')[0].decode(), vertices=count, triangles=triangles,
            shared_edges=sum(len(v)==2 for v in edge_uses.values()),
            inconsistent_winding_edges=sum(len(v)==2 and v[0]==v[1] for v in edge_uses.values()), frames=[])
        for frame in range(frames):
            points, normals = [], []
            for i in range(count):
                x,y,z,packed = struct.unpack_from('<3hH',data,offset+vert_at+8*(frame*count+i))
                lat, lng = (packed>>8)*math.tau/256, (packed&255)*math.tau/256
                points.append((x/64,y/64,z/64))
                normals.append((math.cos(lat)*math.sin(lng),math.sin(lat)*math.sin(lng),math.cos(lng)))
            groups = {}
            for p,n in zip(points,normals): groups.setdefault(p,[]).append(n)
            seams = [max(math.dist(a,b) for a in ns for b in ns) for ns in groups.values() if len(ns)>1]
            info = dict(unique_positions=len(groups), unique_normals=len(set(normals)),
                duplicated_position_groups=len(seams), max_duplicate_normal_delta=max(seams,default=0))
            if view is not None:
                dots = [sum(n[k]*(view[k]-p[k]) for k in range(3)) for p,n in zip(points,normals)]
                info['triangles_crossing_view_normal_sign'] = sum(min(dots[i] for i in tri)<0<max(dots[i] for i in tri) for tri in indices)
                info['view_in_model_space'] = view
            surface['frames'].append(info)
        result['surfaces'].append(surface)
        offset += end
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    parser.add_argument('--view', nargs=3, type=float)
    args = parser.parse_args()
    print(json.dumps(audit(args.model,args.view),indent=2))
