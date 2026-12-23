"""Summarize the raw 27A SP logs and screenshot pairs."""
import argparse
import collections
import csv
import json
import math
from pathlib import Path
import re
import statistics

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageStat


SHOTS = (('final', ''), ('sun / 3', '-sun'), ('light list / 4', '-list'), ('baked / 5', '-baked'))
CASES = ('baseline', 'repeat', 'owner', 'guarded', 'nostatic')
STAMP = re.compile(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) ')
COMPOSITION = re.compile(r'Fog composition isolation=(\d+) baselineSuppressed=(\d+)')
RECORDS = re.compile(r'Fog records (\w+): (\d+) (\d+) (\d+) (\d+)')
TIMER = re.compile(r'([A-Za-z][A-Za-z0-9 +()/_-]*?): ([\d.]+)ms')
CPU = re.compile(r'fr:(\d+)\s+all:\s*(\d+)\s+sv:\s*(-?\d+).*?\brf:\s*(\d+)\s+bk:\s*(\d+)')
VIEWPOS = re.compile(r'^maps/([^ ]+) \((-?\d+) (-?\d+) (-?\d+)\) : (-?\d+)')
CVAR = re.compile(r'Cvar (\w+) = "([^"]*)"')


def write_csv(path, rows):
    if not rows:
        return
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open('w', newline='', encoding='utf-8') as out:
        writer = csv.DictWriter(out, fields)
        writer.writeheader()
        writer.writerows(rows)


def read_log(run, poses):
    stats = {}
    timings = []
    loading = {}
    cvars = {}
    shot = None
    timing = None
    name = None
    time_map = None
    sample = None
    window = 0
    windows = collections.defaultdict(list)
    postcfg = False
    shader_stages = collections.defaultdict(list)
    for raw in (run / 'home/base/qconsole.log').read_text(errors='replace').splitlines():
        prefix = STAMP.match(raw)
        stamp = prefix[1] if prefix else ''
        line = re.sub(r'\^[0-9]', '', raw[len(prefix[0]):] if prefix else raw)
        if line.startswith('FOG27_'):
            parts = line.split()
            tag = parts[0][6:]
            if tag == 'LOAD':
                time_map = parts[1]
                loading[time_map] = {'start': stamp}
                cvars[time_map] = {}
                timing = None
            elif tag == 'MAPCFG':
                loading[parts[1]]['post_mapcfg'] = stamp
                postcfg = True
            elif tag == 'CAMERA':
                postcfg = False
            elif tag == 'READY':
                loading[parts[1]]['ready'] = stamp
            elif tag in ('CPU', 'GPU', 'END'):
                timing, name = tag, parts[1]
                sample = parts[2] if len(parts) > 2 else ''
                window = int(parts[3]) if len(parts) > 3 else 0
            elif tag == 'SHOT':
                shot = (parts[1], parts[2])
                stats[shot] = {'map': shot[0], 'shot': shot[1], 'froxel': 0}
            elif tag == 'CASE':
                shot = None
        if postcfg and time_map:
            cv = CVAR.search(line)
            if cv:
                cvars[time_map][cv[1]] = cv[2]
        if time_map and ('[map load]' in line or 'driver warmup' in line or 'GLSL:' in line):
            shader_stages[time_map].append(line)
        if shot:
            pose = VIEWPOS.search(line)
            if pose:
                stats[shot]['viewpos'] = ' '.join(pose.groups()[1:])
            comp = COMPOSITION.search(line)
            if comp:
                stats[shot].update(froxel=1, isolation=int(comp[1]), baseline_suppressed=int(comp[2]))
            records = RECORDS.search(line)
            if records:
                for shape, count in zip(('point', 'spot', 'rect', 'tube'), records.groups()[1:]):
                    stats[shot][records[1] + '_' + shape] = int(count)
            if line.startswith('Wrote screenshots/'):
                shot = None
        if timing in ('CPU', 'GPU'):
            pose = VIEWPOS.search(line)
            if pose:
                windows[(name, sample, timing, window)].append(' '.join(pose.groups()[1:]))
        if timing == 'CPU':
            record = CPU.search(line)
            if record:
                frame, all_ms, sv, rf, bk = map(int, record.groups())
                timings.append(dict(map=name, sample=sample, window=window, scope='engine', frame=frame, total=all_ms,
                                    server=sv, front=rf, back=bk))
        elif timing == 'GPU':
            values = {
                re.sub(r'^(Main View) \d+$', r'\1', key.strip()): float(value)
                for key, value in TIMER.findall(line)
            }
            if values:
                timings.append(dict(map=name, sample=sample, window=window, scope='gpu_queries', **values))
    for row in timings:
        name = row['map']
        tag = 'CPU' if row['scope'] == 'engine' else 'GPU'
        found = windows[(name, row['sample'], tag, row['window'])]
        row['camera_ok'] = poses.get(name) is None or (
            len(found) >= 2 and all(camera_matches({'viewpos': p}, poses[name]) for p in found)
        )
    return stats, timings, loading, cvars, shader_stages


def label_tile(canvas, image, xy, label, gain=1, missing='Capture unavailable'):
    x, y = xy
    tile_w, tile_h = 280, 158
    d = ImageDraw.Draw(canvas)
    d.text((x + 6, y + 4), label, fill='#e0e9f0')
    if image is None:
        d.text((x + 6, y + 82), missing, fill='#babfc9')
        return
    if gain != 1:
        image = ImageEnhance.Brightness(image).enhance(gain)
    canvas.paste(image.resize((tile_w, tile_h), Image.Resampling.LANCZOS), (x, y + 20))


def read_shot(run, name, label):
    path = run / 'home/base/screenshots' / f'{name}-{label}.tga'
    if not path.is_file():
        path = path.with_suffix('.png')
    if path.is_file():
        with Image.open(path) as shot:
            return shot.convert('RGB')


def mae(first, second):
    if first is None or second is None:
        return None
    return round(statistics.mean(ImageStat.Stat(ImageChops.difference(first, second)).mean), 5)


def camera_matches(stamp, expected):
    actual = stamp.get('viewpos')
    if not actual or expected is None:
        return True
    xyz = list(map(int, actual.split()))
    yaw_error = abs((xyz[3] - expected[3] + 180) % 360 - 180)
    return all(abs(a - b) < 2 for a, b in zip(xyz[:3], expected[:3])) and yaw_error < 2


def visual(run, out, manifest, stats):
    metrics = []
    for name, expected in manifest['poses'].items():
        def valid(label):
            return camera_matches(stats.get((name, label), {}), expected)

        def shot(label):
            return read_shot(run, name, label) if valid(label) else None

        tile_w, step = 280, 182
        canvas = Image.new('RGB', (tile_w * len(CASES), step * 6), '#141c23')
        for column, case in enumerate(CASES):
            for index, (tag, suffix) in enumerate(SHOTS):
                label = 'fixed-' + case + suffix
                image = shot(label)
                inactive = suffix and not stats.get((name, label), {}).get('froxel')
                gain = {'-list': 32, '-baked': 8}.get(suffix, 1)
                caption = f'{case} | {tag}' + (f' | {gain}x' if gain > 1 else '')
                label_tile(canvas, None if inactive else image,
                           (tile_w * column, step * index), caption, gain,
                           missing=('Froxel pass unavailable' if inactive else
                                    'Capture unavailable' if valid(label) else 'Camera moved'))
            label_tile(canvas, shot('game-' + case), (tile_w * column, step * 4),
                       f'{case} | gameplay exposure')
        for col, (layer, gain) in enumerate((('authored', 32), ('gameplay', 32))):
            label = 'fixed-owner-' + layer
            image = shot(label) if stats.get((name, label), {}).get('froxel') else None
            label_tile(canvas, image, (tile_w * col, step * 5), f'{layer} only | {gain}x')
        canvas.save(out / (name + '.jpg'), quality=90)
        for mode in ('fixed', 'game'):
            for label, suffix in (SHOTS if mode == 'fixed' else SHOTS[:1]):
                baseline = shot(f'{mode}-baseline{suffix}')
                if suffix and not stats.get((name, f'{mode}-baseline{suffix}'), {}).get('froxel'):
                    continue
                row = dict(map=name, exposure=mode, view=label)
                for case in CASES[1:]:
                    row[case] = mae(baseline, shot(f'{mode}-{case}{suffix}'))
                metrics.append(row)
    write_csv(out / 'images.csv', metrics)


def percentile(values, p):
    return values[min(len(values) - 1, math.ceil(len(values) * p) - 1)]


def timing_summary(timing):
    groups = collections.defaultdict(list)
    for row in timing:
        if not row['camera_ok']:
            continue
        meta = {'map', 'sample', 'scope', 'frame', 'window', 'camera_ok'}
        for key, value in row.items():
            if key not in meta and isinstance(value, (int, float)):
                groups[(row['map'], row['sample'], row['scope'], key)].append(value)
    for (map_name, sample, scope, key), values in sorted(groups.items()):
        values.sort()
        tail = values[-max(1, math.ceil(len(values) * .01)):]
        one_low = round(1000.0 / statistics.mean(tail), 2) if scope == 'engine' and key == 'total' and tail[0] > 0 else ''
        yield dict(map=map_name, sample=sample, scope=scope, measure=key, samples=len(values),
                   p50=round(statistics.median(values), 4), p95=percentile(values, .95),
                   p99=percentile(values, .99), engine_1pct_low=one_low)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((args.run / 'manifest.json').read_text())
    stats, timings, loading, cvars, stages = read_log(args.run, manifest['poses'])
    write_csv(args.out / 'records.csv', list(stats.values()))
    write_csv(args.out / 'timing-raw.csv', timings)
    write_csv(args.out / 'timing.csv', list(timing_summary(timings)))
    (args.out / 'load-and-cvars.json').write_text(json.dumps(
        dict(load=loading, cvars=cvars, stages=stages), indent=2), encoding='utf-8')
    if manifest['mode'] == 'visual':
        visual(args.run, args.out, manifest, stats)


if __name__ == '__main__':
    main()
