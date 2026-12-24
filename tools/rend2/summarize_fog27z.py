"""Summarize 27Z hidden SP probes, assert invariants and aggregate timing windows."""
import argparse
import json
import math
from pathlib import Path
import re

from summarize_fog27t import read, summarize_timing, write_csv


NEUTRAL = (('legacy', 'neutral'), ('legacy', 'cvars'), ('corridor-base', 'corridor-art'))
TOLERANCE = 5e-4
ATMOSPHERE = re.compile(r'Fog atmosphere: map=(\S+) .* mode=(\d+) ')
COST = re.compile(
    r'Fog atmosphere cost: add=(\d+) grade=(\d+) zoneClusterRefs=(\d+) maskBytes=(\d+) '
    r'localBuildMs=([\d.]+) dropped=(\d+)'
)


def luma(rgb):
    return sum(weight * value for weight, value in zip((.2126, .7152, .0722), rgb))


def compare(samples, name, first, second):
    pair = samples[name, first], samples[name, second]
    row = dict(map=name, first=first, second=second)
    for ray in ('surface', 'sky'):
        a, b = [sample['composite'][ray] for sample in pair]
        row.update({f'{ray}_depth_delta': abs(a['depth'][1] - b['depth'][1]),
                    f'{ray}_T_first': luma(a['T']), f'{ray}_T_second': luma(b['T']),
                    f'{ray}_T_delta': max(abs(x - y) for x, y in zip(a['T'][:3], b['T'][:3])),
                    f'{ray}_S_first': luma(a['black']), f'{ray}_S_second': luma(b['black']),
                    f'{ray}_S_delta': max(abs(x - y) for x, y in zip(a['black'][:3], b['black'][:3]))})
    assert all(math.isfinite(x) for x in tuple(row.values())[3:]), row
    return row


def verify(run, out):
    samples = read(run)
    rows = []
    for name in ('hoth2', 'taspir1'):
        if (name, 'legacy') not in samples:
            continue
        for first, second in NEUTRAL:
            row = compare(samples, name, first, second)
            assert row['surface_depth_delta'] < .05, row
            assert max(row['surface_T_delta'], row['surface_S_delta']) <= TOLERANCE, row
            if first != 'corridor-base':
                assert max(row['sky_T_delta'], row['sky_S_delta']) <= TOLERANCE, row
            rows.append(row)
        for first, second in (('legacy', 'art'), ('doorway-base', 'doorway-art'), ('route-00', 'route-10'),
                              ('tail-base', 'tail-art'), ('art', 'save-reload')):
            if (name, second) in samples:
                rows.append(compare(samples, name, first, second))
        if name == 'taspir1':
            scatter = compare(samples, name, 'scatter-neutral', 'scatter-only')
            assert max(scatter['surface_T_delta'], scatter['sky_T_delta']) <= TOLERANCE, scatter
            assert max(scatter['surface_S_delta'], scatter['sky_S_delta']) > TOLERANCE, scatter
            density = compare(samples, name, 'scatter-neutral', 'density-only')
            assert density['surface_T_delta'] > TOLERANCE, density
            rows.extend((scatter, density))
    for name in ('vjun3', 'academy2'):
        if (name, 'mode1') in samples and 'surface' in samples[name, 'mode1']['composite']:
            row = compare(samples, name, 'legacy', 'mode1')
            assert max(row['surface_T_delta'], row['surface_S_delta']) <= TOLERANCE, row
            rows.append(row)
        if (name, 'manual-clear') in samples:
            manual = compare(samples, name, 'manual-clear', 'manual')
            assert manual['surface_T_delta'] > TOLERANCE, manual
            rows += [compare(samples, name, 'legacy', 'cvars'), manual]
    write_csv(out / 'pairs.csv', rows)
    print(f'{len(rows)} paired comparisons')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--timing', action='store_true')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    log = (args.run / 'home/base/qconsole.log').read_text(errors='replace')
    rows = []
    map_name, mode = '', ''
    for line in log.splitlines():
        atmosphere = ATMOSPHERE.search(line)
        if atmosphere:
            map_name, mode = atmosphere.groups()
        match = COST.search(line)
        if match:
            rows.append(dict(map=map_name, mode=mode, **dict(zip(
                ('add', 'grade', 'zone_cluster_refs', 'mask_bytes', 'build_ms', 'dropped'), match.groups()))))
    write_csv(args.output / 'cost.csv', rows)
    if args.timing:
        manifest = json.loads((args.run / 'manifest.json').read_text())
        summarize_timing(args.run, args.output, manifest['poses'])
    else:
        verify(args.run, args.output)


if __name__ == '__main__':
    main()
