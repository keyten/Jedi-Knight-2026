"""Extend local stencils for SP player-fit holdouts. Preserve existing probe data."""
import argparse
from contextlib import ExitStack
import csv
from hashlib import sha256
import io
from itertools import product
import json
from pathlib import Path
import struct
from zipfile import ZipFile, ZIP_DEFLATED

import numpy as np
from PIL import Image

from . import adaptive_grid as ag, strip_policy, alpha_visibility
from .sh17 import Resources
from .sh_repair import BOUNDARY, NODE, complete, stock, interpolate, encode, require, sha
from .object_spot_pair import encode as encode_pair
from .grid_positions import Space

bg = ag.bg
CORNERS = np.array(list(product((0, 1), repeat=3)))


def geometry(z, files, m, meta, prefix):
    obj = object.__new__(ag.Scene)
    data = bg.bsp.read_member(files, 'maps/'+m+'.bsp')
    require(sha(data) == meta['bspSha256'])
    raw = z.read('maps/'+m+'.lightscene.json')
    require(sha(raw) == meta['sceneSha256'])
    obj.scene = bg.load_scene(raw)
    obj.cookies = {}
    for source in obj.scene['sources']:
        c = source['emitter'].get('cookie')
        if c and c['path'] not in obj.cookies:
            image = bg.bsp.read_member(files, c['path'].lower())
            obj.cookies[c['path']] = np.asarray(Image.open(io.BytesIO(image)).convert('RGB'))/255
    world = bg.bsp.Bsp(m, files)
    obj.space = Space(bg.bsp.bsp_lumps(data), world.shader_cflags)
    rho = np.frombuffer(z.read(prefix+'rho'), '<f4').reshape(32, 3).astype(float)
    obj.g = bg.Geometry(world, rho)
    if strip_policy.signature(meta):
        obj.g.rect_correction = strip_policy.correction
    if prefix+'alpha.json' in z.namelist():
        receipt = json.loads(z.read(prefix+'alpha.json'))
        inputs = receipt['inputs']
        require(receipt['base'] == sha(z.read(prefix+'json')) and
                receipt['signature'] == alpha_visibility.digest(inputs))
        masks = alpha_visibility.Masks(obj.g, files, inputs['filter'])
        # The packaged bake predates the current bake_grid.py. Pin this migration
        # and still require the same alpha algorithm, shaders, textures and UVs.
        if inputs['code'] != masks.inputs['code']:
            require(inputs['code'][0] == masks.inputs['code'][0] and
                    inputs['code'][1] == 'c9f3a3293d996b00e1b830b32b9ce1640e5e1de7010eca211a53db08beac9059' and
                    masks.inputs['code'][1] == 'a383cdd0a80085cad89556f15e8960fd15d14f9e4b68cd9c4058aa7900388260')
        actual = json.loads(encode(dict(masks.inputs, code=inputs['code'])))
        if actual != inputs:
            for key in inputs:
                if actual[key] != inputs[key]:
                    print(key, str(actual[key])[:350], str(inputs[key])[:350], flush=True)
            raise ValueError('Alpha inputs changed '+m)
        obj.g.masks = masks
    if m == 't1_fatal':
        from . import tube_surface, tube_migrate
        # Rooms17 manifest 373488da, physical tube walls with glass transmission.
        ids = [109,110,116,118,124,125,126,127,155,157,167,169,171,173,189,190,
               197,199,207,208,225,227,231,233,280,281,282,283,284,285,286,30,32,34,36]
        cfg = tube_surface.settings(['coolant-'+str(i) for i in ids], tube_migrate.policy(files))
        tube_surface.configure(obj.g, obj.scene, cfg)
        require(len(obj.g.walls) == 35)
    obj.rgb = stock(data)
    return obj


def direct(obj, index, p):
    if not len(p):
        return np.empty((0, 27), '<f4')
    scene = obj.scene
    isolated = dict(scene, sources=[] if index < 0 else [scene['sources'][index]],
                    environment=dict(dome=None, directional=scene['environment']['directional'] if index < 0 else None))
    return bg.illuminate(obj.g, isolated, obj.cookies, p)[:, :9].reshape(-1, 27).astype('<f4')


def trace(obj, p, meta, index):
    if not len(p):
        return np.empty((0, 31)), np.empty((0, 27))
    values = obj.trace(p)
    q = (p-meta['origin'])/meta['step']
    complete(values[:, :27], interpolate(obj.rgb, np.array(meta['dimensions']), q))
    isolated = direct(obj, index, p)
    require(np.isfinite(isolated).all())
    return values, isolated


def lower(obj, targets, raw, deps, meta, index):
    origin, step, dims = [np.array(meta[k]) for k in ('origin','step','dimensions')]
    low = origin-[0,0,64]
    shape = np.r_[(dims[:2]-1)*step[:2]//8+1, 9]
    nc, nn = struct.unpack_from('<II', raw, 324)
    require(raw[260:324] == sha(raw[324:]).encode())
    cells = set(np.frombuffer(raw, '<u4', nc, 332))
    old = np.frombuffer(raw, BOUNDARY, nn, 332+4*nc)
    known = set(old['index'])
    pts = {}
    for p in targets:
        i, j, k = np.floor((p-low)/8).astype(int)
        require(0 <= k <= 7)
        for x,y,z in product(range(i-1,i+2), range(j-1,j+2), range(max(k-1,0),8)):
            cell = np.array([x,y,z])
            if np.any(cell<0) or np.any(cell>=shape-1):
                continue
            cells.add(np.ravel_multi_index(cell[::-1], (shape-1)[::-1]))
            for q in CORNERS+cell:
                key = np.ravel_multi_index(q[::-1], shape[::-1])
                if key not in known and key not in pts and obj._clear(tuple(low+8*q)):
                    pts[key] = low+8*q
    rows = np.empty(len(pts), BOUNDARY)
    rows['index'] = list(pts)
    values, d = trace(obj, np.array(list(pts.values()), float), meta, index)
    rows['full'] = values[:, :27]
    rows['residual'] = values[:, :27]-d
    allrows = np.sort(np.concatenate([old, rows]), order='index')
    payload = struct.pack('<II', len(cells), len(allrows))
    payload += np.array(sorted(cells), '<u4').tobytes()+allrows.tobytes()
    return b'LB01'+(''.join(deps)+sha(payload)).encode()+payload, len(rows)


def extend(z, files, m, targets):
    prefix = 'maps/'+m+'/lighting/grid.'
    get = lambda key: z.read(prefix+key)
    meta = json.loads(get('json'))
    origin, step, dims = [np.array(meta[k]) for k in ('origin','step','dimensions')]
    end = origin+step*(dims-1)
    layer = json.loads(get('sh1'))
    old_hash = layer.pop('sha256')
    base = sha(get('json'))
    require('edge' not in layer and old_hash == sha(encode(layer)) and layer['inputs']['base'] == base)
    require(layer['levels'][3][0] == 8 and (step%8 == 0).all())
    obj = geometry(z, files, m, meta, prefix)
    od = get('od2')
    index, n, ne = struct.unpack_from('<iII', od, 196)
    require(od[:196] == b'OD02'+(base+old_hash+sha(od[196:])).encode())
    old = {tuple(row[:3]) for row in layer['nodes']}
    require(len(old) == ne)
    cells = set(map(tuple, layer['levels'][3][1]))
    new = set()
    below = []
    for p in targets:
        if p[2] < origin[2]:
            below.append(p)
            continue
        # Cover a small neighborhood inside the tested player volume.
        lo = np.maximum(origin, origin+np.ceil((p-origin-15)/8).astype(int)*8)
        hi = np.minimum(end, origin+np.floor((p-origin+[15,15,23])/8).astype(int)*8)
        for cell in product(*(range(i, j, 8) for i, j in zip(lo, hi))):
            cells.add(cell)
            for q in cell+8*CORNERS:
                key = tuple(map(int, q))
                if key not in old and key not in new and np.any((q-origin)%step) and obj._clear(key):
                    new.add(key)
    points = np.array(sorted(new), float).reshape(-1, 3)
    print(m, len(targets), 'extra', len(points), 'lower targets', len(below), flush=True)
    values, d = trace(obj, points, meta, index)
    layer['levels'][3][1] = sorted(cells)
    layer['nodes'].extend([*q, 0, 0, 0, *v[:27].tolist(), *v[27:].astype(int).tolist()]
                          for q, v in zip(sorted(new), values))
    require(len(layer['nodes']) <= layer['settings']['nodes'])
    order = sorted(old | new)
    keep = np.array([q in old for q in order])
    remap = np.flatnonzero(keep)
    newids = n+np.flatnonzero(~keep)
    digest = sha(encode(layer))
    layer['sha256'] = digest
    out = {'sh1': encode(layer)}
    require(len(out['sh1']) <= layer['settings']['memory'])
    pairs = np.empty((len(order), 2, 27), '<f4')
    pairs[keep] = np.frombuffer(od, '<f4', offset=272+n*216).reshape(-1, 2, 27)
    pairs[~keep, 0] = values[:, :27]-d
    pairs[~keep, 1] = d
    payload = bytearray(od[196:272+n*216])
    struct.pack_into('<I', payload, 8, len(order))
    payload.extend(pairs.tobytes())
    out['od2'] = b'OD02'+(base+digest+sha(payload)).encode()+payload
    require(len(out['od2']) <= 192 << 20)
    del payload, od
    if prefix+'od3' in z.namelist():
        raw = get('od3')
        require(raw[:196] == b'OD03'+(base+old_hash+sha(raw[196:])).encode())
        entries = []
        off = 348
        for header in (204, 276):
            idx, count = struct.unpack_from('<iI', raw, header)
            key = obj.scene['sources'][idx]['id']
            require(sha(key.encode()).encode() == raw[header+8:header+72])
            rows = np.frombuffer(raw, NODE, count, off).copy()
            off += count*112
            ids = rows['index']
            ids[ids>=n] = n+remap[ids[ids>=n]-n]
            extra = np.empty(len(points), NODE)
            extra['index'] = newids
            extra['full'] = direct(obj, idx, points)
            merged = np.sort(np.concatenate([rows,extra[np.any(extra['full']!=0, axis=1)]]),order='index')
            entries.append((idx, key, merged.view([('index','<u4'),('sh','<f4',(9,3))])))
        out['od3'] = encode_pair(base, digest, n, len(order), entries)
    if prefix+'rx1' in z.namelist():
        raw = get('rx1')
        size, = struct.unpack_from('<I', raw, 68)
        info = json.loads(raw[72:72+size])
        require(info['layer'] == old_hash and raw[4:68] == sha(raw[68:]).encode())
        info.update(layer=digest, count=n+len(order))
        tri = raw[72+size:72+size+36*info['triangles']]
        rows = np.frombuffer(raw, NODE, offset=72+size+len(tri)).copy()
        ids = rows['index']
        ids[ids>=n] = n+remap[ids[ids>=n]-n]
        extra = np.empty(len(points), NODE)
        extra['index'] = newids
        from .rect_grid import distance
        near = distance(obj.scene['sources'][info['index']]['emitter'], points) < 12
        extra['full'] = 0
        extra['full'][near] = direct(obj, info['index'], points[near])
        merged = np.sort(np.concatenate([rows,extra[np.any(extra['full']!=0, axis=1)]]),order='index')
        info['rows'] = len(merged)
        payload = struct.pack('<I', len(encode(info)))+encode(info)+tri+merged.tobytes()
        out['rx1'] = b'RX01'+sha(payload).encode()+payload
    if prefix+'lb1' in z.namelist():
        deps = [base, sha(out['sh1']), sha(get('oc1')), sha(out['od2'])]
        out['lb1'], added = lower(obj, below, get('lb1'), deps, meta, index)
        print(m, 'extra LB01', added, flush=True)
    else:
        require(not below)
    return {prefix+k:v for k,v in out.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('csv', type=Path)
    parser.add_argument('stage', type=Path)
    parser.add_argument('maps', nargs='*')
    parser.add_argument('--assets', type=Path, help='Installed stock and material PK3 directory')
    parser.add_argument('--pack', action='store_true')
    args = parser.parse_args()
    args.stage.mkdir(exist_ok=True, parents=True)
    with args.csv.open() as f:
        rows = [r for r in csv.DictReader(f) if r['standing']=='1' and r['newStatus']!='accepted']
    assets = args.assets or args.source.parent
    with ExitStack() as stack, ZipFile(args.source) as z:
        files = Resources(assets, stack)
        signature = sha256(encode(dict(targets=rows, code=sha(Path(__file__).read_bytes()),
                                      inputs=[(i.filename, i.CRC, i.file_size) for i in z.infolist()],
                                      resources=[(p.name, p.stat().st_size, p.stat().st_mtime_ns)
                                                 for p in files.archives]))).hexdigest()
        receipt = args.stage/'inputs.sha256'
        if receipt.exists():
            require(receipt.read_text() == signature)
        elif any(args.stage.iterdir()):
            raise ValueError('Use a fresh directory for a new bake')
        else:
            receipt.write_text(signature)
        names = sorted(set(r['map'] for r in rows), key=lambda x:(x!='kor2',x))
        for m in args.maps or names:
            path = args.stage/(m+'.zip')
            if path.exists():
                continue
            points = [np.fromstring(r['xyz'],sep=' ') for r in rows if r['map']==m]
            require(points)
            changes = extend(z, files, m, points)
            with ZipFile(path.with_suffix('.tmp'), 'w', ZIP_DEFLATED, compresslevel=1) as out:
                for k in changes:
                    out.writestr(k, changes[k])
            path.with_suffix('.tmp').replace(path)
            del changes
        if args.pack:
            with ZipFile(args.stage/'improv_20_lightscene.pk3','x',ZIP_DEFLATED,compresslevel=2) as out:
                for m in names:
                    with ZipFile(args.stage/(m+'.zip')) as patch:
                        for k in patch.namelist():
                            out.writestr(k,patch.read(k))
                for k in z.namelist():
                    if k not in out.NameToInfo:
                        out.writestr(k,z.read(k))
                require(sorted(out.namelist()) == sorted(z.namelist()))


if __name__ == '__main__':
    main()
