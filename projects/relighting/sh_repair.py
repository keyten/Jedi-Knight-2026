"""Offline diffuse completion for the Improv 20 SP bake. Never overwrite the input."""
import argparse
from itertools import product
import json
from pathlib import Path
import struct
from zipfile import ZipFile, ZIP_DEFLATED

import numpy as np

from .adaptive_reader import encode, require, sha

Y = np.array([.2126, .7152, .0722])
DC = .282094792e-4
NODE = np.dtype([('index', '<u4'), ('full', '<f4', 27)])
BOUNDARY = np.dtype(NODE.descr + [('residual', '<f4', 27)])

# Empty in both grids, confirmed clear by GridPlayerFit in hidden SP.
# Limit new stencils to the tested standing player box, away from the floor.
HOLES = {
    'kor2': [(15136, -584, -3232), (4408, 3040, -2584), (4052, 3040, -2580)],
    't3_rift': [(-2460, 4196, 1256), (-2348, 4304, 1260)],
}


def cover(name, layer, meta):
    old = {tuple(row[:3]) for row in layer['nodes']}
    new = set()
    for point in HOLES.get(name, []):
        require('edge' not in layer and layer['levels'][3][0] == 8)
        origin = np.array(meta['origin'])
        lo = origin+((point-origin-15+7)//8)*8
        hi = origin+((point-origin+[15, 15, 31])//8)*8
        require(np.all(lo >= origin) and np.all(hi <= origin+(np.array(meta['dimensions'])-1)*meta['step']))
        cells = set(map(tuple, layer['levels'][3][1]))
        for cell in product(*(range(i, j, 8) for i, j in zip(lo, hi))):
            cells.add(cell)
            for d in product((0, 8), repeat=3):
                q = tuple(i+j for i, j in zip(cell, d))
                if q not in old and np.any((q-origin) % meta['step']):
                    new.add(q)
        layer['levels'][3][1] = sorted(cells)
    layer['nodes'].extend([*q]+[0]*34 for q in sorted(new))
    require(len(layer['nodes']) <= layer['settings']['nodes'])
    return np.array([i for i, q in enumerate(sorted(old | new)) if q in old], dtype=int)


def stock(bsp):
    def lump(i):
        start, length = struct.unpack_from('<II', bsp, 8+8*i)
        return memoryview(bsp)[start:start+length]
    rows = np.frombuffer(lump(15), 'u1').reshape(-1, 30)
    # Soft reference for missing diffuse, never import a directional lobe.
    rgb = rows[:, :3] + .25*rows[:, 12:15]
    rgb = np.where(rows[:, 24:25] == 0, rgb, 0.)
    return rgb[np.frombuffer(lump(17), '<u2')]


def interpolate(rgb, dims, q):
    q = np.clip(q, 0, dims-1)
    lo = np.minimum(q.astype(int), dims-2)
    frac = q-lo
    out = np.zeros_like(q, dtype=float)
    for corner in product((0, 1), repeat=3):
        ids = np.ravel_multi_index((lo+corner).T[::-1], dims[::-1])
        out += rgb[ids]*np.prod(np.where(corner, frac, 1-frac), axis=1)[:, None]
    return out


def complete(full, rgb):
    require(np.isfinite(full).all())
    dc = (full[:, :3] @ Y)*DC
    require(np.all(dc >= -1e-7))
    # Keep unlit volumes dark. A weak neutral bounce handles absent/black BSP samples.
    # Roll off to avoid reintroducing stock hotspots or saturated lightstyles.
    luminance = rgb @ Y
    target = .002 + .014*luminance**2/(luminance**2+55**2)
    missing = np.maximum(0., target-dc)
    tint = (rgb+32)/(luminance[:, None]+32)
    delta = (missing[:, None]*tint/DC).astype('<f4')
    full[:, :3] += delta
    after = (full[:, :3] @ Y)*DC
    require(np.all(after >= .0019999) and np.allclose(after, np.maximum(dc, target), atol=1e-8))
    return delta, dict(nodes=len(dc), zero=int((dc == 0).sum()), dark=int((dc < .001).sum()),
                       changed=int((missing > 0).sum()), bright=int((dc > 1).sum()),
                       maximum=float(dc.max(initial=0)), darkAfter=int((after < .001).sum()))


def process(z, assets, name):
    prefix = 'maps/'+name+'/lighting/grid.'
    files = {n[len(prefix):]: z.read(n) for n in z.namelist() if n.startswith(prefix)}
    meta = json.loads(files['json'])
    bsp = assets.read('maps/'+name+'.bsp')
    require(sha(bsp) == meta['bspSha256'] and sha(z.read('maps/'+name+'.lightscene.json')) == meta['sceneSha256'])
    for ext, key in [('pos', 'placement'), ('bin', 'array'), ('rho', 'material')]:
        require(sha(files[ext]) == meta[key+'Sha256'])
    layer = json.loads(files['sh1'])
    old_layer = layer.pop('sha256')
    old_base = sha(files['json'])
    require(sha(encode(layer)) == old_layer and layer['inputs'] == dict(
        base=old_base, scene=meta['sceneSha256'], bsp=meta['bspSha256']))
    rgb = stock(bsp)
    dims = np.array(meta['dimensions'])
    require(len(rgb) == np.prod(dims))
    base = np.frombuffer(files['bin'], NODE).copy()
    n = len(base)
    require(len(layer['disk']) == n and np.all(base['index'][1:] > base['index'][:-1]))
    d0, stats = complete(base['full'], rgb[base['index']])
    report = dict(base=stats)
    files['bin'] = base.tobytes()
    files['json'] = files['json'].replace(meta['arraySha256'].encode(), sha(files['bin']).encode())
    new_base = sha(files['json'])
    layer['inputs']['base'] = new_base
    remap = cover(name, layer, meta)
    rows = sorted(layer['nodes'], key=lambda r: r[:3])
    a = np.array(rows, dtype=float).reshape(-1, 37)
    q = (a[:, :3]-meta['origin'])/meta['step']
    d1, report['adaptive'] = complete(a[:, 6:33], interpolate(rgb, dims, q))
    report['adaptive']['inserted'] = len(a)-len(remap)
    for row, vals in zip(rows, a):
        row[6:9] = vals[6:9].tolist()
    new_layer = sha(encode(layer))
    layer['sha256'] = new_layer
    files['sh1'] = encode(layer)
    require(len(files['sh1']) <= min(layer['settings']['memory'], 64 << 20))
    if 'alpha.json' in files:
        proof = json.loads(files['alpha.json'])
        require(proof['base'] == old_base)
        proof['base'] = new_base
        files['alpha.json'] = encode(proof)
    deps = [old_base, sha(z.read(prefix+'sh1')), sha(files['oc1']), sha(files['od2'])]
    for key, magic in [('od2', b'OD02'), ('od3', b'OD03')]:
        if key not in files:
            continue
        raw = bytearray(files.pop(key))
        require(raw[:196] == magic+(old_base+old_layer+sha(memoryview(raw)[196:])).encode())
        if key == 'od2':
            require(struct.unpack_from('<II', raw, 200) == (n, len(remap)))
            if len(remap) != len(a):
                require('od3' not in files)
                extra = np.zeros((len(a), 2, 27), '<f4')
                extra[remap] = np.frombuffer(raw, '<f4', offset=272+n*216).reshape(-1, 2, 27)
                raw[272+n*216:] = extra.tobytes()
                struct.pack_into('<I', raw, 204, len(a))
            pairs = np.frombuffer(raw, '<f4', offset=272).reshape(-1, 2, 27)
            # Add only to the residual. Preserve the direct layer byte-for-byte.
            for subset, delta, full in [(pairs[:n], d0, base['full']), (pairs[n:], d1, a[:, 6:33])]:
                subset[:, 0, :3] += delta
                for i in range(0, len(subset), 32768):
                    chunk = subset[i:i+32768]
                    error = abs(chunk.sum(1)-full[i:i+32768])
                    require(np.all(error <= 2e-5*(1+abs(chunk).sum(1))))
        raw[:196] = magic+(new_base+new_layer+sha(memoryview(raw)[196:])).encode()
        files[key] = raw
    if 'rx1' in files:
        raw = files['rx1']
        require(raw[:68] == b'RX01'+sha(raw[68:]).encode())
        size, = struct.unpack_from('<I', raw, 68)
        info = json.loads(raw[72:72+size])
        require(info['inputs']['base'] == old_base and info['layer'] == old_layer)
        info.update(inputs=layer['inputs'], layer=new_layer, count=n+len(a))
        tail = bytearray(raw[72+size:])
        ids = np.frombuffer(tail, NODE, offset=36*info['triangles'])['index']
        ids[ids >= n] = n+remap[ids[ids >= n]-n]
        payload = struct.pack('<I', len(encode(info)))+encode(info)+tail
        files['rx1'] = b'RX01'+sha(payload).encode()+payload
    if 'lb1' in files:
        raw = bytearray(files['lb1'])
        require(raw[:324] == b'LB01'+(''.join(deps)+sha(raw[324:])).encode())
        cells, count = struct.unpack_from('<II', raw, 324)
        nodes = np.frombuffer(raw, BOUNDARY, offset=332+4*cells)
        require(len(nodes) == count)
        shape = np.r_[(dims[:2]-1)*meta['step'][:2]//8+1, 9]
        xyz = np.array(np.unravel_index(nodes['index'], shape[::-1]))[::-1].T
        q = (xyz-[0, 0, 8])*8/meta['step']
        d, report['boundary'] = complete(nodes['full'], interpolate(rgb, dims, q))
        nodes['residual'][:, :3] += d
        deps = [sha(files[k]) for k in ('json', 'sh1', 'oc1', 'od2')]
        raw[:324] = b'LB01'+(''.join(deps)+sha(raw[324:])).encode()
        files['lb1'] = raw
    return {prefix+k: v for k, v in files.items()}, report


def hot_positions(archive, name):
    prefix = 'maps/'+name+'/lighting/grid.'
    meta = json.loads(archive.read(prefix+'json'))
    nodes = np.frombuffer(archive.read(prefix+'bin'), NODE)
    mask = (nodes['full'][:, :3] @ Y)*DC > 1
    shift = np.frombuffer(archive.read(prefix+'pos'), '<f4').reshape(-1, 4)[mask, :3]
    xyz = np.array(np.unravel_index(nodes['index'][mask], meta['dimensions'][::-1]))[::-1].T
    yield from xyz*meta['step']+meta['origin']+shift
    for row in json.loads(archive.read(prefix+'sh1'))['nodes']:
        if (row[6:9] @ Y)*DC > 1:
            yield np.array(row[:3])+row[3:6]
    if prefix+'lb1' in archive.namelist():
        raw = archive.read(prefix+'lb1')
        cells, = struct.unpack_from('<I', raw, 324)
        lower = np.frombuffer(raw, BOUNDARY, offset=332+4*cells)
        indices = lower['index'][(lower['full'][:, :3] @ Y)*DC > 1]
        dims = np.array(meta['dimensions'])
        shape = np.r_[(dims[:2]-1)*meta['step'][:2]//8+1, 9]
        xyz = np.array(np.unravel_index(indices, shape[::-1]))[::-1].T
        yield from (xyz-[0, 0, 8])*8+meta['origin']


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--assets', type=Path, default=Path('../OpenJK/build-rend2/base/assets0.pk3'))
    args = p.parse_args()
    report = {}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.source) as src, ZipFile(args.assets) as assets, ZipFile(
            args.output, 'x', ZIP_DEFLATED, compresslevel=2) as out:
        maps = sorted(n[5:-16] for n in src.namelist() if n.endswith('.lightscene.json'))
        require(len(set(maps)) == 34)
        for m in sorted(maps, key=lambda s: (s != 'kor1', s)):
            print(m, flush=True)
            files, report[m] = process(src, assets, m)
            for name, blob in files.items():
                out.writestr(name, blob)
            del files
        for name in src.namelist():
            if name not in out.NameToInfo:
                out.writestr(name, src.read(name))
        require(sorted(out.namelist()) == sorted(src.namelist()))
    with ZipFile(args.output) as archive:
        require(archive.testzip() is None)
    args.output.with_suffix('.json').write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
