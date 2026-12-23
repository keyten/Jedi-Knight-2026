"""Summarize hidden SP mix readbacks and compare linear additivity."""
import argparse
from collections import defaultdict
from html import escape
from os.path import relpath
from pathlib import Path
import re

from summarize_fog27t import read, write_csv

CASE = re.compile(r'FOG27V_STATUS (\w+) ([\w-]+)')
INPUT = re.compile(r'Fog input (\w+) requested=([\d.e+\-]+) actual=([\d.e+\-]+) '
                   r'candidates=(\d+) uploaded=(\d+) budget=(\d+)')
MODES = ('legacy-A', 'Z', 'A', 'SH', 'Scene', 'A_SH', 'A_Accent', 'A_Scene',
         'Scene_Accent', 'Auto', 'All', 'Map-file', 'Sun-only', 'Bsp-only')
SUMS = (('A', 'SH', 'A_SH'), ('A', 'Scene', 'A_Scene'))
SCALES = (('Bsp', 'Bsp-half', .5), ('Bsp', 'Bsp-two', 2),
          ('SH', 'SH-half', .5), ('SH', 'SH-two', 2))
REPEATS = (('Bsp', 'probe-Bsp'), ('Scene', 'probe-Scene'), ('A_Scene', 'A_Scene-cpu-lists'),
           ('Z', 'SH-missing'), ('Z', 'Placed-off'))


def maxabs(a, b):
    return max((abs(x-y) for x, y in zip(a, b)), default=None)


def input_counts(run):
    case = None
    rows = []
    for line in (run / 'home/base/qconsole.log').read_text(errors='replace').splitlines():
        match = CASE.search(line)
        if match:
            case = match.groups()
        match = INPUT.search(line)
        if match and case:
            input_name, requested, actual, candidates, uploaded, budget = match.groups()
            rows.append(dict(run=run.name, map=case[0], case=case[1], input=input_name,
                             requested=requested, actual=actual, candidates=candidates, uploaded=uploaded, budget=budget))
    return rows


def observations(run):
    shots = read(run)
    result = {}
    for (name, case), sample in shots.items():
        fog = sample['composite'].get('surface', {})
        if not {'black', 'T', 'depth', 'before'} <= fog.keys():
            continue
        voxels = sample['column'].get('source', {})
        last_slice = voxels[max(voxels)][:3] if voxels else []
        result[name, case] = dict(run=run.name, map=name, case=case, view=sample.get('viewpos', ''),
                                  depth=fog['depth'][1], R=fog['black'][0], G=fog['black'][1], B=fog['black'][2],
                                  T_R=fog['T'][0], T_G=fog['T'][1], T_B=fog['T'][2], before=fog['before'][:3],
                                  history=sample.get('history'), last_source_RGB=last_slice)
    return result


def vector(row, keys):
    return [row[k] for k in keys]


def comparisons(observed):
    result = []
    for name in sorted({k[0] for k in observed}):
        for a, b, c, gain in [(a, b, c, None) for a, b, c in SUMS] + [
            (a, '', b, gain) for a, b, gain in SCALES] + [(a, '', b, 1.) for a, b in REPEATS]:
            if any((name, key) not in observed for key in (a, c, 'Z') + ((b,) if b else ())):
                continue
            base, actual, zero = (observed[name, key] for key in (a, c, 'Z'))
            lanes = ('R', 'G', 'B')
            aa, zz = (vector(row, lanes) for row in (base, zero))
            if gain is None:
                bb = vector(observed[name, b], lanes)
                expected = [x+y-z for x, y, z in zip(aa, bb, zz)]
            else:
                expected = [z + (x-z)*gain for x, z in zip(aa, zz)]
            members = [base, actual, zero] + ([observed[name, b]] if b else [])
            compare = all(row['view'] == zero['view'] and abs(row['depth'] - zero['depth']) <= .05 for row in members)
            result.append(dict(run=actual['run'], map=name, a=a, b=b, result=c, gain=gain, comparable=compare,
                               max_error=maxabs(vector(actual, lanes), expected) if compare else None,
                               max_T_change=maxabs(vector(actual, ('T_R', 'T_G', 'T_B')),
                                                   vector(zero, ('T_R', 'T_G', 'T_B'))) if compare else None,
                               max_surface_change=maxabs(actual['before'],
                                   observed.get((name, 'Placed'), zero)['before'] if c == 'Placed-off' else zero['before'])
                                   if compare else None))
    return result


def gallery(runs, output):
    html = ['<!doctype html><html lang="ru"><meta charset="utf-8"><title>LightScene 27V</title>',
            '<style>body{margin:2rem auto;max-width:90rem;padding:0 1rem;background:#15191e;color:#eee;'
            'font:16px system-ui}a{color:#a8d5ff}.frames{display:grid;grid-template-columns:repeat(auto-fit,'
            'minmax(min(19rem,100%),1fr));gap:1rem}figure{margin:0}img{width:100%;display:block}</style>',
            '<h1>LightScene 27V</h1><p>Одинаковая камера и тестовая дымка в каждой серии. '
            'Z выключает все световые входы. A оставляет BSP, солнце, EFX и игровой свет.</p>',
            '<p><a href="probes.csv">Пробы RGB и T</a> · <a href="composition.csv">Проверка сложения</a> · '
            '<a href="inputs.csv">Отбор по группам</a></p>']
    for run in runs:
        bymap = defaultdict(dict)
        for path in (run / 'home/base/screenshots').glob('*.jpg'):
            name, _, case = path.stem.partition('-')
            bymap[name][case] = path
        for name, frames in sorted(bymap.items()):
            html.append(f'<section><h2>{escape(name)} · {escape(run.name)}</h2><div class="frames">')
            for mode in (*MODES, *(key for key in sorted(frames) if key not in MODES)):
                if mode in frames:
                    href = escape(Path(relpath(frames[mode], output)).as_posix())
                    label = escape(mode)
                    html.append(f'<figure><a href="{href}"><img loading="lazy" src="{href}" alt="{label}"></a>'
                                f'<figcaption>{label}</figcaption></figure>')
            html.append('</div></section>')
    (output / 'index.html').write_text('\n'.join(html) + '</html>\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('runs', type=Path, nargs='+')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    probes, checks, counts = [], [], []
    for run in args.runs:
        observed = observations(run)
        probes.extend(observed.values())
        checks.extend(comparisons(observed))
        counts.extend(input_counts(run))
    write_csv(args.output / 'probes.csv', probes)
    write_csv(args.output / 'composition.csv', checks)
    write_csv(args.output / 'inputs.csv', counts)
    gallery(args.runs, args.output)


if __name__ == '__main__':
    main()
