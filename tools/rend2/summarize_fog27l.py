"""Verify RC grid provenance and compare 27L linear probes and SP captures."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import zipfile

from PIL import Image, ImageChops, ImageDraw

from summarize_fog27a import camera_matches, mae, read_shot
from summarize_fog27t import read, summarize, write_csv

FIELD = re.compile(r'Fog L2 field maps/(\w+)\.bsp (.*)')
CORE = ('hoth2', 'taspir1')
RGB = ('r', 'g', 'b')
LUMA = (.2126, .7152, .0722)


def archive_stats(package, maps):
    def sha(data):
        return hashlib.sha256(data).hexdigest().encode()

    with zipfile.ZipFile(package) as z:
        for name in maps:
            root = f'maps/{name}/lighting/'
            meta_raw = z.read(root + 'grid.json')
            meta = json.loads(meta_raw)
            scene_raw = z.read(f'maps/{name}.lightscene.json')
            scene = json.loads(scene_raw)
            layer = json.loads(z.read(root + 'grid.sh1'))
            base = z.read(root + 'grid.bin')
            od = z.read(root + 'grid.od2')
            source, nb, nf = struct.unpack_from('<iii', od, 196)
            identity = scene['environment']['directional']['kind'] if source == -1 else scene['sources'][source]['id']
            assert meta['units'] == 'linearRec709 E/pi nit' and sha(base).decode() == meta['arraySha256']
            assert sha(scene_raw).decode() == meta['sceneSha256']
            assert od[:4] == b'OD02' and od[4:68] == sha(meta_raw) and od[68:132] == layer['sha256'].encode()
            assert od[132:196] == sha(memoryview(od)[196:]) and od[208:272] == sha(identity.encode())
            assert nb*112 == len(base) and nf == len(layer['nodes']) and len(od) == 272+216*(nb+nf)
            all_base = (record[1:] for record in struct.iter_unpack('<I27f', base))
            fine = (row[6:33] for row in sorted(layer['nodes'], key=lambda row: row[:3]))
            pairs = struct.iter_unpack('<54f', memoryview(od)[272:])
            max_error, count = 0., 0
            for group in (all_base, fine):
                for full, pair in zip(group, pairs):
                    residual, direct = pair[:27], pair[27:]
                    count += any(direct)
                    for original, a, b in zip(full, residual, direct):
                        error = abs(a+b-original)
                        assert error <= 2e-5*(1+abs(a)+abs(b)), name
                        max_error = max(max_error, error)
            yield dict(map=name, disk=scene['environment']['directional'] is not None,
                       dome=scene['environment']['dome'] is not None, od02_source=identity,
                       base_nodes=nb, refined_nodes=nf, isolated_nonzero=count,
                       disk_nodes=sum(v != 0 for v in layer['disk']),
                       full_minus_residual_direct=max_error)


def compare(run, out, manifest):
    samples = read(run)
    rows = []
    for (name, case), first in samples.items():
        if not case.startswith('A') or case[1:] not in ('', '-x33', '-x67', '-high'):
            continue
        for label in ('AA', 'Bdc', 'B', 'Bmissing', 'C', 'coverage'):
            other = samples.get((name, label + case[1:]))
            if other is None:
                continue
            a, b = first['composite'].get('surface', {}), other['composite'].get('surface', {})
            if 'depth' not in a or 'depth' not in b:
                continue
            valid = all(s.get('viewpos') and camera_matches(s, manifest['poses'][name]) for s in (first, other))
            if not valid:
                continue
            a_rgb, b_rgb = a['black'][:3], b['black'][:3]
            same = abs(a['depth'][1] - b['depth'][1]) <= .05
            row = dict(map=name, first=case, second=label, same_depth=same, l2_mode=other.get('l2'),
                       depth=a['depth'][1], second_depth=b['depth'][1],
                       max_T_delta=max(abs(x-y) for x, y in zip(a['T'][:3], b['T'][:3])),
                       T=a['T'][0], S_A=sum(x*y for x, y in zip(a_rgb, LUMA)),
                       S_other=sum(x*y for x, y in zip(b_rgb, LUMA)),
                       image_mae=mae(read_shot(run, name, case), read_shot(run, name, label + case[1:])))
            for c, channel in enumerate(RGB):
                row[f'A_{channel}'], row[f'other_{channel}'] = a_rgb[c], b_rgb[c]
            rows.append(row)
    write_csv(out / 'compared.csv', rows)

    views = [('A', 'Bdc', 'B', 'C', 'coverage', 'B-A', 'B-Bdc'),
             ('A-d5', 'Bdc-d5', 'B-d5', 'C-d5', 'A-high', 'B-high', 'AA')]
    for name in manifest['poses']:
        if read_shot(run, name, 'B') is not None:
            make_sheet(run, out, name, views)
        else:
            make_sheet(run, out, name, [('A', 'AA', 'Bmissing', 'C')])
        if read_shot(run, name, 'move-B-6') is not None:
            move = [tuple(f'move-{label}-{step}' for step in (0, 6, 12)) for label in ('A', 'AA', 'Bdc', 'B', 'C')]
            make_sheet(run, out, name, move, 'motion')


def make_sheet(run, out, name, rows, suffix='views'):
    step_x, step_y = 232, 151
    canvas = Image.new('RGB', (step_x*max(map(len, rows)), step_y*len(rows)), '#202831')
    draw = ImageDraw.Draw(canvas)
    for row, labels in enumerate(rows):
        for col, label in enumerate(labels):
            x, y = col*step_x, row*step_y
            shot = read_shot(run, name, label)
            if label in ('B-A', 'B-Bdc'):
                a, b = (read_shot(run, name, term) for term in label.split('-'))
                if a is not None and b is not None:
                    r, g, b = ImageChops.difference(a, b).split()
                    heat = ImageChops.lighter(ImageChops.lighter(r, g), b)
                    shot = Image.merge('RGB', tuple(heat.point([round(255*min(v/48, 1)**k)
                                                                for v in range(256)]) for k in (1, 2, 4)))
            caption = label + (' | RGB8 diff, 48=max' if label in ('B-A', 'B-Bdc') else '')
            draw.text((x+4, y+3), caption, fill='white')
            if shot is not None:
                canvas.paste(shot.resize((step_x, 130), Image.Resampling.LANCZOS), (x, y+21))
    canvas.save(out / f'{name}-{suffix}.jpg', quality=91)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('run', type=Path)
    p.add_argument('out', type=Path)
    p.add_argument('--archive', type=Path)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((args.run / 'manifest.json').read_text())
    log = (args.run / 'home/base/qconsole.log').read_text(errors='replace')
    fields = [dict(map=m[1], **dict(s.split('=', 1) for s in m[2].split())) for m in FIELD.finditer(log)]
    write_csv(args.out / 'fields.csv', fields)
    summarize(args.run, args.out)
    if manifest['mode'] == 'visual':
        compare(args.run, args.out, manifest)
    if args.archive:
        write_csv(args.out / 'archive.csv', list(archive_stats(args.archive, (*CORE, 't3_hevil', 'academy2'))))


if __name__ == '__main__':
    main()
