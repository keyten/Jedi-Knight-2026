"""Build a 27E gallery and compare linear readbacks from one or more hidden runs."""
import argparse
from collections import defaultdict
from html import escape
import json
from pathlib import Path
import re
import shutil

from PIL import Image, ImageChops, ImageStat

from summarize_fog27t import read, summarize_timing, write_csv

ADMISSION = re.compile(r'FOG27E_ADMISSION (\w+) ([\w-]+)')
SOURCE = re.compile(r'Fog accent (\S+) reach=(\S+) gpu=(-?\d+) scale=(\S+): (.*)')
RECORDS = re.compile(r'Fog records (\w+): (.*)')
EMITTER_TIME = re.compile(r'CPU material emitters: ([\d.]+) ms')
BUILD_TIME = re.compile(r'CPU (?:build|binning): ([\d.]+) ms')
LABELS = ('A', 'E000', 'C', 'E010', 'E', 'E050', 'E-minus', 'diff')


def luma(rgb):
    return sum(a * b for a, b in zip(rgb, (.2126, .7152, .0722)))


def admissions(run):
    current = None
    rows, passes = [], []
    for line in (run / 'home/base/qconsole.log').read_text(errors='replace').splitlines():
        match = ADMISSION.search(line)
        if match:
            current = dict(zip(('map', 'capture'), match.groups()))
            passes.append(current)
        elif 'FOG27E_ADMISSION_END' in line:
            current = None
        if current is None:
            continue
        match = SOURCE.search(line)
        if match:
            tag, reach, gpu, scale, reason = match.groups()
            rows.append(dict(map=current['map'], capture=current['capture'], id=tag, reach=reach,
                             gpu_index=gpu, effective_weight=scale, reason=reason))
        match = RECORDS.search(line)
        if match:
            current['records_' + match[1]] = match[2]
        for key, pattern in (('emitter_cpu_ms', EMITTER_TIME), ('lists_cpu_ms', BUILD_TIME)):
            match = pattern.search(line)
            if match:
                current[key] = match[1]
    return rows, passes


def max_delta(first, second):
    return max((abs(a - b) for a, b in zip(first, second)), default=None)


def measurements(run):
    rows = []
    samples = read(run)
    for (name, label), sample in samples.items():
        surface = sample['composite'].get('surface', {})
        if 'black' not in surface or 'T' not in surface:
            rows.append(dict(map=name, capture=label, available=False, viewpos=sample.get('viewpos', '')))
            continue
        prefix, ray = label.rsplit('-', 1)
        prefix = re.sub(r'-(A|C|E000|E010|E050|E-minus|E)$', '', prefix)
        control = samples.get((name, f'{prefix}-A-{ray}'), {})
        baseline = control.get('composite', {}).get('surface', {})
        rgb = surface['black'][:3]
        transmittance = surface['T'][:3]
        depth = surface['depth'][1]
        same_depth = 'depth' in baseline and abs(depth - baseline['depth'][1]) <= .05
        same_view = bool(sample.get('viewpos')) and sample['viewpos'] == control.get('viewpos')
        comparable = same_depth and same_view
        sa, sb = (row.get('column', {}).get('source', {}) for row in (control, sample))
        da, db = (row.get('column', {}).get('dynamic', {}) for row in (control, sample))
        rows.append(dict(
            map=name, capture=label, available=True, viewpos=sample.get('viewpos', ''),
            depth=depth, same_depth=same_depth, same_view=same_view,
            R=rgb[0], G=rgb[1], B=rgb[2], luma=luma(rgb), TR=transmittance[0],
            TG=transmittance[1], TB=transmittance[2],
            delta_luma=luma(rgb) - luma(baseline['black']) if comparable else None,
            max_T_delta=max_delta(transmittance, baseline['T']) if comparable else None,
            max_pre_fog_RGB_delta=max_delta(surface.get('before', [])[:3], baseline.get('before', [])[:3])
                if comparable else None,
            max_static_source_delta=max((max_delta(sa[z], sb[z]) for z in sa.keys() & sb.keys()), default=None)
                if comparable else None,
            max_dynamic_source_delta=max((max_delta(da[z][:3], db[z][:3]) for z in da.keys() & db.keys()), default=None)
                if comparable else None))
    return rows


def prepare_images(run, output, groups):
    for image in sorted((run / 'home/base/screenshots').glob('*.jpg')):
        match = re.fullmatch(r'(\w+)-(.+?)-(A|C|E000|E010|E050|E-minus|E)(-\d+)?', image.stem)
        if not match:
            continue
        name, view, mode, step = match.groups()
        key = (name, view + (step or ''))
        path = output / 'shots' / image.name
        shutil.copyfile(image, path)
        groups[key][mode] = path


def gallery(output, groups):
    diffs = []
    media = ['<!doctype html><html lang="ru"><meta charset="utf-8"><title>LightScene 27E</title>',
             '<style>body{margin:2rem auto;max-width:96rem;padding:0 1rem;background:#14191e;color:#eaedf1;'
             'font:16px system-ui}a{color:#acd6ff}.views{display:grid;grid-template-columns:repeat(auto-fit,'
             'minmax(min(22rem,100%),1fr));gap:.7rem}figure{margin:0}img{width:100%;display:block}'
             'section{margin:2rem 0}figcaption{padding:.4rem 0}</style>',
             '<h1>LightScene 27E</h1><p>game — среда карты, test — отдельная тестовая дымка, '
             'auto — движение с игровой экспозицией. Разность кадров усилена в 8 раз.</p>',
             '<p><a href="probes.csv">Линейные пробы</a> · <a href="admission.csv">Отбор ламп</a> · '
             '<a href="passes.csv">Списки источников и время CPU</a> · '
             '<a href="image-diffs.csv">Разность кадров</a></p>']
    for (name, view), frames in sorted(groups.items()):
        if 'A' in frames and 'E' in frames:
            with Image.open(frames['A']) as a, Image.open(frames['E']) as e:
                delta = ImageChops.difference(a.convert('RGB'), e.convert('RGB'))
                stats = ImageStat.Stat(delta)
                diffs.append(dict(map=name, camera=view, mean_rgb8=sum(stats.mean) / 3,
                                  max_rgb8=max(max(band) for band in stats.extrema)))
                frames['diff'] = output / 'shots' / f'{name}-{view}-diff.png'
                delta.point(lambda value: min(255, value * 8)).save(frames['diff'])
        media.append(f'<section><h2>{escape(name)} · {escape(view)}</h2><div class="views">')
        for mode in LABELS:
            if mode not in frames:
                continue
            label = {'E000': 'E · 0', 'E010': 'E · 0,10', 'E050': 'E · 0,50',
                     'E-minus': 'E без выбранной лампы', 'diff': '|E − A| × 8'}.get(mode, mode)
            rel = escape(frames[mode].relative_to(output).as_posix())
            media.append(f'<figure><a href="{rel}"><img loading="lazy" src="{rel}" alt="{label}"></a>'
                         f'<figcaption>{label}</figcaption></figure>')
        media.append('</div></section>')
    (output / 'index.html').write_text('\n'.join(media) + '</html>\n', encoding='utf-8')
    write_csv(output / 'image-diffs.csv', diffs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('runs', type=Path, nargs='+')
    args = parser.parse_args()
    output = args.output
    (output / 'shots').mkdir(parents=True, exist_ok=True)
    probes, chosen, passes = [], [], []
    groups = defaultdict(dict)
    for run in args.runs:
        manifest = json.loads((run / 'manifest.json').read_text())
        admission, counters = admissions(run)
        chosen += [dict(run=run.name, **row) for row in admission]
        passes += [dict(run=run.name, **row) for row in counters]
        if manifest['mode'] == 'perf':
            timing = output / run.name
            timing.mkdir(exist_ok=True)
            summarize_timing(run, timing, manifest['poses'])
        else:
            probes += [dict(run=run.name, **row) for row in measurements(run)]
            prepare_images(run, output, groups)
    write_csv(output / 'probes.csv', probes)
    write_csv(output / 'admission.csv', chosen)
    write_csv(output / 'passes.csv', passes)
    gallery(output, groups)


if __name__ == '__main__':
    main()

