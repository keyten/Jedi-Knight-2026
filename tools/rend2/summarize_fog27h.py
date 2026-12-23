"""Compare 27H linear SP probes and audit ownership against the mounted RC."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from struct import unpack_from
import sys
from zipfile import ZipFile

from audit_fog27a import CONTENT, RC
from summarize_fog27a import camera_matches, mae, read_shot
from summarize_fog27t import PROBE_COLORS, read, summarize, summarize_timing, write_csv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.rend2.stock_lights.extract import bsp_lumps, entities

PAIRS = (
    ('A', 'AA'), ('A', 'D'), ('A', 'C'), ('A-d3', 'D-d3'),
    ('A-d4', 'D-d4'), ('A-d5', 'D-d5'),
    ('A-x25', 'D-x25'), ('A-x75', 'D-x75'),
    ('A-spot', 'D-open'), ('A-slits', 'D-slits'), ('A-slits', 'D-zero'),
    ('D-slits', 'D-open'), ('A-slits', 'D-noShadow'),
    ('A-spot', 'D-noCookie'), ('A-panel', 'D-panel'), ('A-panel', 'D-panelNoShadow'),
)


def luminance(rgb):
    return sum(w * c for w, c in zip((.2126, .7152, .0722), rgb))


def comparison(run, out, poses):
    samples = read(run)
    rows = []
    for name in poses:
        for first, second in PAIRS:
            a, b = (samples.get((name, label)) for label in (first, second))
            if not a or not b:
                continue
            aa, bb = (row['composite'].get('surface', {}) for row in (a, b))
            if not (PROBE_COLORS <= aa.keys() and PROBE_COLORS <= bb.keys()):
                continue
            sa, sb = (row['column'].get('source', {}) for row in (a, b))
            a_v, b_v = (row['column'].get('integrated', {}) for row in (a, b))
            sky_a, sky_b = (row['composite'].get('sky', {}) for row in (a, b))
            rows.append(dict(
                map=name, first=first, second=second,
                camera_ok=all(camera_matches(row, poses[name]) for row in (a, b)),
                same_depth=abs(aa['depth'][1] - bb['depth'][1]) <= .05,
                depth_a=aa['depth'][1], depth_b=bb['depth'][1],
                S_a=luminance(aa['black']), S_b=luminance(bb['black']),
                S_delta=[y - x for x, y in zip(aa['black'][:3], bb['black'][:3])],
                T=aa['T'][:3], max_T_delta=max(abs(x - y) for x, y in zip(aa['T'][:3], bb['T'][:3])),
                max_sigma_delta=max((abs(sa[z][3] - sb[z][3]) for z in sa.keys() & sb.keys()), default=None),
                far_S_a=luminance(a_v[max(a_v)]) if a_v else None,
                far_S_b=luminance(b_v[max(b_v)]) if b_v else None,
                sky_depth=sky_a.get('depth', [None, None])[1],
                sky_S_delta=luminance(sky_b['black']) - luminance(sky_a['black'])
                    if 'black' in sky_a and 'black' in sky_b else None,
                records_a=a.get('records_hybrid'), records_b=b.get('records_hybrid'),
                image_mae=mae(read_shot(run, name, first), read_shot(run, name, second))))
    write_csv(out / 'compared.csv', rows)


def mounted_asset(archives, path, optional=False):
    for archive in reversed(archives):
        try:
            return archive.read(path)
        except KeyError:
            continue
    if not optional:
        raise KeyError(path)


def ownership(run, out, poses):
    """Content identity establishes provenance, never absence from the BSP grid."""
    out_rows, totals = [], []
    archives = []
    try:
        archives = [ZipFile(run / 'data/base' / name) for name in sorted((*CONTENT, RC), key=str.casefold)]
        for name in poses:
            asset = f'maps/{name}'
            bsp = mounted_asset(archives, asset + '.bsp')
            scene = json.loads(mounted_asset(archives, asset + '.lightscene.json'))
            if sha256(bsp).hexdigest() != scene['bspSha256']:
                raise ValueError(f'RC and BSP bytes disagree for {name}')
            lumps = bsp_lumps(bsp)
            bsp_entities = entities(bytes(lumps[0]))
            ent_data = mounted_asset(archives, asset + '.ent', optional=True)
            live_entities = entities(ent_data) if ent_data else bsp_entities
            counts = Counter()
            for source in scene['sources']:
                channels = {channel for channel, on in source['channels'].items() if on}
                origin, emitter = source['origin'], source['emitter']
                has_fx = 'fxEntity' in origin or 'effect' in origin
                if 'fog' not in channels and not has_fx:
                    continue
                kind = origin['kind']
                surface_ids = origin.get('surfaces', [origin['surface']] if 'surface' in origin else [])
                entity_id = origin.get('fxEntity', origin.get('entity'))
                transform = {}
                identity = False
                if kind == 'shader':
                    matches = []
                    for ordinal in surface_ids:
                        if 0 <= ordinal < len(lumps[13]) // 148:
                            ordinal_shader = unpack_from('<i', lumps[13], 148 * ordinal)[0]
                            shader = bytes(lumps[1][72 * ordinal_shader:72 * ordinal_shader + 64])
                            matches.append(shader.split(b'\0', 1)[0].decode('latin1').lower())
                    identity = bool(matches) and len(matches) == len(surface_ids) and all(
                        shader == origin['shader'].lower() for shader in matches)
                elif isinstance(entity_id, int) and 0 <= entity_id < len(live_entities):
                    entity = live_entities[entity_id]['keys']
                    original = bsp_entities[entity_id]['keys'] if entity_id < len(bsp_entities) else {}
                    transform = {key: entity[key] for key in ('origin', 'angle', 'angles', 'modelscale',
                                 'modelscale_vec', 'model', 'model2', 'fxfile') if key in entity}
                    if kind == 'model':
                        identity = origin['model'].lower() in {
                            candidate.get(key, '').lower() for candidate in (entity, original) for key in ('model', 'model2')
                        }
                    elif has_fx and origin.get('effect'):
                        identity = origin['effect'].casefold() == entity.get('fxfile', '').casefold()
                if 'fog' in channels:
                    counts[(kind, emitter['kind'])] += 1
                out_rows.append(dict(map=name, source=source['id'], shape=emitter['kind'],
                                     origin=origin, identity=identity, bsp_or_live_transform=transform,
                                     center=emitter.get('center'), direction=emitter.get('direction'),
                                     right=emitter.get('right'), size=emitter.get('size'),
                                     cookie=emitter.get('cookie', source.get('cookie')),
                                     channels=' '.join(sorted(channels)), fogScale=source.get('fogScale', 1),
                                     addition='withheld: no independent BSP ownership proof' if 'fog' in channels
                                     else 'withheld: no fog channel'))
            for (kind, shape), count in sorted(counts.items()):
                totals.append(dict(map=name, origin=kind, shape=shape, count=count))
    finally:
        for archive in archives:
            archive.close()
    write_csv(out / 'ownership.csv', out_rows)
    write_csv(out / 'ownership-counts.csv', totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    poses = json.loads((args.run / 'manifest.json').read_text())['poses']
    args.out.mkdir(parents=True, exist_ok=True)
    if 'FOG27_GPU ' in (args.run / 'home/base/qconsole.log').read_text(errors='replace'):
        summarize_timing(args.run, args.out, poses)
    else:
        summarize(args.run, args.out)
        comparison(args.run, args.out, poses)
        ownership(args.run, args.out, poses)


if __name__ == '__main__':
    main()
