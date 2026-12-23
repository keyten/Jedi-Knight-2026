"""Summarize linear SP fog readbacks and check the slice integration."""
import argparse
import csv
import math
from pathlib import Path
import re

from summarize_fog27a import camera_matches, mae, read_shot

SAMPLE = re.compile(r'FOG27T_SAMPLE (\w+) ([\w-]+)')
VOXEL = re.compile(r'Fog probe voxel (\w+) (\d+) (.*)')
COMPOSITE = re.compile(r'Fog probe composite (\w+) (\w+) (.*)')
CAMERA = re.compile(r'maps/[^ ]+ \((-?\d+) (-?\d+) (-?\d+)\) : (-?\d+)')
PROFILE = re.compile(r'Fog probe frame=(.*)')


def read(run):
    samples = {}
    current = None
    for line in (run / 'home/base/qconsole.log').read_text(errors='replace').splitlines():
        match = SAMPLE.search(line)
        if match:
            name, label = match.groups()
            current = dict(map=name, case=label, column={}, composite={})
            samples[name, label] = current
        if 'FOG27T_END ' in line:
            current = None
        if current is None:
            continue
        match = CAMERA.search(line)
        if match:
            current['viewpos'] = ' '.join(match.groups())
        match = PROFILE.search(line)
        if match:
            tokens = ['frame=' + match[1].split()[0], *match[1].split()[1:]]
            current.update(dict(token.split('=', 1) for token in tokens))
        match = VOXEL.search(line)
        if match:
            layer, z, v = match.groups()
            current['column'].setdefault(layer, {})[int(z)] = list(map(float, v.split()))
        match = COMPOSITE.search(line)
        if match:
            ray, what, v = match.groups()
            current['composite'].setdefault(ray, {})[what] = list(map(float, v.split()))
    return samples


def integrate(sample):
    """Recreate Beer-Lambert integration from the uploaded half-float inputs."""
    data = sample['column']
    layers = int(sample['slices'])
    nz, fz = float(sample['near']), float(sample['far'])
    ray = float(sample['rayScale'])
    if layers != len(data['integrated']):
        raise ValueError('Incomplete volume')
    debug = int(sample['debug'])
    sigma_off = 30 <= debug <= 32 or debug == 73
    running_s, running_t, scalar_t = [0.] * 3, [1.] * 3, 1.
    errors_s, errors_t = [], []
    front = 0.
    for z in range(layers):
        back = fz if z + 1 == layers else nz * (fz / nz) ** ((z + 1) / layers)
        step = (back - front) * ray
        front = back
        src = data['source'][z]
        scatter = data['dynamic'][z]
        ext = data['extinction'][z][:3] if 'extinction' in data else [src[3]] * 3
        if sigma_off:
            ext = [0.] * 3
        scalar_t *= math.exp(-max(0., 0. if sigma_off else src[3]) * step)
        for c, sigma in enumerate(ext):
            tau = max(0., sigma) * step
            response = -math.expm1(-tau) / tau if tau else 1.
            running_s[c] += (src[c] + scatter[c]) * step * response * running_t[c]
            running_t[c] *= math.exp(-tau)
        actual = data['integrated'][z]
        actual_t = data['transmittance'][z][:3] if 'transmittance' in data else [actual[3]] * 3
        errors_s += [abs(a - b) for a, b in zip(actual[:3], running_s)]
        errors_t += [abs(a - b) for a, b in zip(actual_t, running_t)]
        errors_t.append(abs(actual[3] - scalar_t))
    return max(errors_s), max(errors_t)


def write_csv(path, rows):
    if rows:
        with path.open('w', newline='', encoding='utf-8') as handle:
            table = csv.DictWriter(handle, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
            table.writeheader()
            table.writerows(rows)


def summarize(run, out):
    import json
    poses = json.loads((run / 'manifest.json').read_text())['poses']
    samples = read(run)
    summary, voxels, pairs = [], [], []
    for sample in samples.values():
        name, label = sample['map'], sample['case']
        row = {k: v for k, v in sample.items() if k not in ('column', 'composite')}
        row['camera_ok'] = camera_matches({'viewpos': row.get('viewpos')}, poses.get(name))
        shader_views = sample['composite']
        row['captured'] = 'surface' in shader_views
        data = sample['column']
        if 'integrated' in data and 'source' in data and 'dynamic' in data:
            row['max_integrator_S_error'], row['max_integrator_T_error'] = integrate(sample)
        for plane, colors in shader_views.items():
            if {'black', 'white', 'T', 'depth'} <= colors.keys():
                row[plane + '_depth'] = colors['depth'][1]
                row[plane + '_depth_buffer'] = colors['depth'][0]
                for c, channel in enumerate('rgb'):
                    row[f'{plane}_S_{channel}'] = colors['black'][c]
                    row[f'{plane}_T_{channel}'] = colors['T'][c]
                row[plane + '_white_black_error'] = max(
                    abs(w - b - t) for w, b, t in zip(colors['white'][:3], colors['black'][:3], colors['T'][:3]))
                if 'before' in colors and 'after' in colors:
                    row[plane + '_production_composite_error'] = max(
                        abs(a - (b * t + fog)) for a, b, t, fog in
                        zip(colors['after'][:3], colors['before'][:3], colors['T'][:3], colors['black'][:3]))
        summary.append(row)
        for layer, values in data.items():
            for z, rgba in values.items():
                voxels.append(dict(map=name, case=label, layer=layer, slice=z,
                                   r=rgba[0], g=rgba[1], b=rgba[2], a=rgba[3]))
    for (name, label), sample in samples.items():
        for first, second in (('A', 'AA'), ('A', 'Anomodel'), ('A', 'Anobaked'),
                              ('Anomodel', 'Cmuted'), ('C', 'Cmuted'), ('A', 'C'),
                              ('C', 'Cphysical')):
            if not label.startswith(first) or label[len(first):] not in ('', '-x33', '-x67'):
                continue
            suffix = label[len(first):]
            other_label = second + suffix
            other = samples.get((name, other_label))
            if not other or not sample['composite'] or not other['composite']:
                continue
            a, b = sample['composite']['surface'], other['composite']['surface']
            same_depth = abs(a['depth'][1] - b['depth'][1]) <= .05
            valid = all(camera_matches({'viewpos': s.get('viewpos')}, poses.get(name)) for s in (sample, other))
            t = max(abs(u - v) for u, v in zip(a['T'][:3], b['T'][:3]))
            sa = sample['column'].get('source', {})
            sb = other['column'].get('source', {})
            sigma = max((abs(sa[z][3] - sb[z][3]) for z in sa.keys() & sb.keys()), default=None)
            luminance = lambda rgb: sum(w*c for w, c in zip((.2126, .7152, .0722), rgb))
            lost = luminance(a['black']) - luminance(b['black'])
            pairs.append(dict(map=name, first=label, second=other_label, camera_ok=valid,
                              same_depth=same_depth, depth_a=a['depth'][1], depth_b=b['depth'][1],
                              max_T_delta=t, max_sigma_t_delta=sigma, linear_S_luma_a=luminance(a['black']),
                              linear_S_luma_b=luminance(b['black']), linear_S_luma_a_minus_b=lost,
                              image_mae=mae(read_shot(run, name, label), read_shot(run, name, other_label))))
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / 'probe.csv', summary)
    write_csv(out / 'voxels.csv', voxels)
    write_csv(out / 'pairs.csv', pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    summarize(args.run, args.out)


if __name__ == '__main__':
    main()
