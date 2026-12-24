"""Export the 27F hidden SP captures, linear probes and pre-budget decisions."""
import argparse
from collections import defaultdict
from html import escape
import json
from pathlib import Path
import re
import shutil

from summarize_fog27e import ADMISSION, admissions, luma
from summarize_fog27t import read, summarize_timing, write_csv


DECISION = re.compile(
    r'Fog library id=(\S+) weight=(\S+) reach=(\S+) rank=(\d+) score=(\S+) '
    r'gpu=(-?\d+) scale=(\S+) rgb=\(([^)]+)\): (.+)')
FIELDS = ('id', 'weight', 'reach', 'rank', 'score', 'gpu', 'scale', 'record_rgb', 'reason')
LABELS = {'0': 'Без среды, A', '1': 'Без среды, вес 1',
          'A': 'A', 'full': 'Бюджет 4', 'minus': 'Бюджет 4, одна лампа выключена',
          'ref16': 'Эталон до 16 ламп', 'legacyA': '27E · A',
          'legacy': '27E · 4 лампы', 'legacy16': '27E · до 16 ламп',
          'pilot': '27E с пилотным списком', 'single': 'Контроль с одной лампой',
          'old-order': '27E · прежний порядок'}


def decisions(run):
    view = None
    for line in (run / 'home/base/qconsole.log').read_text(errors='replace').splitlines():
        match = ADMISSION.search(line)
        if match:
            view = dict(run=run.name, map=match[1], capture=match[2])
        elif 'FOG27E_ADMISSION_END' in line:
            view = None
        elif view:
            match = DECISION.search(line)
            if match:
                yield dict(view, **dict(zip(FIELDS, match.groups())))


def probes(run):
    for (level, label), sample in read(run).items():
        surface = sample['composite'].get('surface', {})
        sky = sample['composite'].get('sky', {})
        row = dict(run=run.name, map=level, capture=label, viewpos=sample.get('viewpos', ''),
                   history=sample.get('history', ''), available='black' in surface)
        for prefix, values in (('surface', surface), ('sky', sky)):
            for kind in ('before', 'black', 'T', 'depth', 'after'):
                for channel, value in zip('RGB', values.get(kind, ())):
                    row[f'{prefix}_{kind}_{channel}'] = value
        yield row


def comparisons(rows):
    samples = {(r['run'], r['map'], r['capture']): r for r in rows}
    for row in rows:
        if not row['available']:
            continue
        match = re.fullmatch(r'(.+)-(A|full|minus|ref16|legacy|legacyA|legacy16|pilot|scene|scene-plus|no-shadow)-(\w+)',
                             row['capture'])
        if not match:
            continue
        view, mode, ray = match.groups()
        base_mode = 'legacyA' if mode in ('legacy', 'legacy16', 'pilot') else 'A'
        base = samples.get((row['run'], row['map'], f'{view}-{base_mode}-{ray}'))
        if not base or not base['available']:
            continue
        if not all(f'surface_before_{c}' in sample for sample in (row, base) for c in 'RGB'):
            continue
        if row['viewpos'] != base['viewpos'] or abs(row['surface_depth_G'] - base['surface_depth_G']) > .05:
            continue
        delta = {}
        for kind in ('black', 'T', 'before'):
            delta[kind] = [row[f'surface_{kind}_{c}'] - base[f'surface_{kind}_{c}'] for c in 'RGB']
        yield dict(run=row['run'], map=row['map'], camera=view, mode=mode, ray=ray, baseline=base_mode,
                   delta_luma=luma(delta['black']), max_T_delta=max(map(abs, delta['T'])),
                   max_RGB_before_delta=max(map(abs, delta['before'])))


def gallery(output, groups, motion):
    html = ['<!doctype html><html lang="ru"><meta charset="utf-8"><title>LightScene 27F</title>',
            '<style>body{margin:2rem auto;max-width:100rem;padding:0 1rem;background:#15191e;'
            'color:#edf1f4;font:16px system-ui}a{color:#a9d9ff}section{margin:2rem 0}'
            '.frames{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(21rem,100%),1fr));'
            'gap:1rem}figure{margin:0}img{width:100%;display:block}figcaption{padding:.4rem 0}</style>',
            '<h1>LightScene 27F</h1>',
            '<p><a href="probes.csv">Линейные пробы</a> · <a href="comparisons.csv">Пары с A</a>'
            ' · <a href="decisions.csv">Рейтинг и отказы</a>'
            ' · <a href="passes.csv">Списки и время CPU</a></p>']

    def frames(title, pictures):
        html.append(f'<section><h2>{escape(title)}</h2><div class="frames">')
        for label, path in pictures:
            rel = escape(path.relative_to(output).as_posix())
            html.append(f'<figure><a href="{rel}"><img loading="lazy" src="{rel}" alt="{escape(label)}"></a>'
                        f'<figcaption>{escape(label)}</figcaption></figure>')
        html.append('</div></section>')

    for (level, view), pictures in groups.items():
        frames(f'{level} · {view}', [(label, pictures[key]) for key, label in LABELS.items() if key in pictures])
    for track, pictures in motion.items():
        frames(track, sorted(pictures, key=lambda pair: int(pair[0])))
    (output / 'index.html').write_text('\n'.join(html) + '</html>\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('runs', type=Path, nargs='+')
    parser.add_argument('--old-order', type=Path)
    args = parser.parse_args()
    (args.output / 'shots').mkdir(parents=True, exist_ok=True)
    groups, motion = defaultdict(dict), defaultdict(list)
    all_decisions, all_probes, passes = [], [], []
    for run in args.runs:
        manifest = json.loads((run / 'manifest.json').read_bytes())
        all_decisions.extend(decisions(run))
        all_probes.extend(probes(run))
        _, counters = admissions(run)
        passes.extend(dict(run=run.name, **row) for row in counters)
        if manifest['mode'] == 'perf':
            target = args.output / run.name
            target.mkdir(exist_ok=True)
            summarize_timing(run, target, manifest['poses'])
            continue
        order = manifest['order']
        if order not in ('original', 'single'):
            continue
        for path in sorted((run / 'home/base/screenshots').glob('*.jpg')):
            level, shot = path.stem.split('-', 1)
            view, _, label = shot.rpartition('-')
            target = args.output / 'shots' / f'{order}-{path.name}'
            shutil.copyfile(path, target)
            if view in ('pan', 'walk'):
                motion[f'{level} · {view}'].append((label, target))
            else:
                groups[level, view]['single' if order == 'single' else label] = target
    if args.old_order:
        for view in ('top08', '08-close'):
            shot = f'vjun3-test-{view}-E'
            target = args.output / 'shots' / f'old-order-{shot}.jpg'
            shutil.copyfile(args.old_order / f'{shot}.jpg', target)
            groups['vjun3', view]['old-order'] = target
    write_csv(args.output / 'decisions.csv', all_decisions)
    write_csv(args.output / 'probes.csv', all_probes)
    write_csv(args.output / 'comparisons.csv', list(comparisons(all_probes)))
    write_csv(args.output / 'passes.csv', passes)
    gallery(args.output, groups, motion)


if __name__ == '__main__':
    main()
