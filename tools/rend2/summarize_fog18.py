"""Summarize the hidden SP matrix. Run after audit_fog18 has exited."""
import argparse
import csv
import math
import re
import statistics
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageStat


def write_csv(path, rows):
    if rows:
        with path.open('w', newline='', encoding='utf8') as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def delta(a, b):
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3


def summarize(run, dest):
    home = run / 'home/improv'
    log = (home / 'qconsole.log').read_text(errors='replace')
    log = re.sub(r'\^[0-9]', '', log)
    assert 'FOG18_DONE' in log
    dest.mkdir(parents=True, exist_ok=True)
    rows, images, cvars = [], [], []
    current = None
    for line in log.splitlines():
        marker = re.search(r' FOG18_(POST_EXEC|MAP_\w+)$', line)
        if marker:
            current = marker[1]
        if current:
            match = re.search(r'Cvar (\w+) = "([^"]+)"', line)
            if match:
                cvars.append(dict(stage=current, cvar=match[1], value=match[2]))
        if 'FOG18_SAMPLE_' in line:
            current = None
    write_csv(dest/'cvars.csv', cvars)
    for sample in log.split(' FOG18_SAMPLE_')[1:]:
        label = sample.splitlines()[0]
        name, case = label.rsplit('_', 1)
        # Report only the single requested r_lightSceneInfo, before loading another map.
        block = sample.split('Wrote screenshots/', 1)[0]
        reason = re.search(r'LightScene fog local=(.*?) directional=', block)
        owner = re.search(r'Static fog owner=(.*?) configuredGridScale=([^ ]+)', block)
        total = re.search(r'lights: (\d+) in the volume', block)
        for shape in ('point','spot','rect','tube'):
            def fields(pattern):
                m = re.search(pattern, block)
                return m.groups() if m else ('',) * re.compile(pattern).groups
            allowed, off, zero = fields('Fog authored '+shape+r' allowed=(\d+) channelOff=(\d+) zeroScale=(\d+)')
            eligible, submitted, culled, dropped = fields('Local '+shape+r' total=\d+ eligible=(\d+) submitted=(\d+) culled=(\d+) dropped=(\d+)')
            candidates, filtered, outside, shadow, records = fields('Fog upload frame=\d+ '+shape+r' candidates=(\d+) flagsOrArea=(\d+) outside=(\d+) shadowPending=(\d+) records=(\d+)')
            rows.append(dict(map=name, case=case, shape=shape, reason=reason[1] if reason else 'no active local report',
                             owner=owner[1] if owner else '', gridScale=owner[2] if owner else '',
                             allowed=allowed, channelOff=off, zeroScale=zero, eligibleAllChannels=eligible,
                             sceneSubmittedAllChannels=submitted, frontCulled=culled, frontDropped=dropped,
                             volumeCandidates=candidates, flagsOrArea=filtered, outside=outside,
                             pendingShadow=shadow, uploaded=records, allVolumeRecords=total[1] if total else ''))
    write_csv(dest/'volume.csv', rows)
    shots = home/'screenshots'
    for name in dict.fromkeys(r['map'] for r in rows):
        def frame(label):
            with Image.open(shots/(name+'-'+label+'.tga')) as image:
                return image.convert('RGB')
        if not (shots/(name+'-ownerAA.tga')).is_file():
            continue
        for channel, suffix in [('local',''),('sun','-sun'),('baked','-baked'),('lit','-lit')]:
            if not (shots/(name+'-owner'+suffix+'.tga')).exists():
                continue
            installed, clean, owner, repeat = [frame(k+suffix) for k in ('installed','clean','owner','ownerAA')]
            images.append(dict(map=name, channel=channel, installed_owner=delta(installed,owner),
                               clean_owner=delta(clean,owner), repeat_owner=delta(repeat,owner)))
        # Leave all captured pixels at native scale, including very dark diagnostic views.
        width, height = frame('installed').size
        sheet = Image.new('RGB', (3*width, 2*(height+22)), '#252525')
        draw = ImageDraw.Draw(sheet)
        for col, label in enumerate(('installed','clean','owner')):
            for idx, (kind, suffix) in enumerate([('dynamic scattering',''), ('final','-lit')]):
                if (shots/(name+'-'+label+suffix+'.tga')).exists():
                    y = idx*(height+22)
                    draw.text((col*width+6,y+3), label+' | '+kind, fill='white')
                    sheet.paste(frame(label+suffix), (col*width,y+22))
        sheet.save(dest/(name+'.png'))
    write_csv(dest/'frames.csv', images)
    if (run/'resources.json').is_file():
        (dest/'resources.json').write_bytes((run/'resources.json').read_bytes())


def compare_runs(run, dest, peers):
    rows = []
    for label, path, first, second in peers:
        shots = Path(path)/'home/improv/screenshots'
        for peer in sorted(shots.glob('*-'+second+'.tga')):
            name = peer.name[:-len('-'+second+'.tga')]
            base = run/'home/improv/screenshots'/(name+'-'+first+'.tga')
            if base.is_file():
                with Image.open(base) as a, Image.open(peer) as b:
                    rows.append(dict(map=name, profile=label, reference=first, comparison=second,
                                     meanAbsRGB8=delta(a.convert('RGB'), b.convert('RGB'))))
    write_csv(dest/'comparisons.csv', rows)


def timings(run, dest):
    text = (run/'home/improv/qconsole.log').read_text(errors='replace')
    if 'FOG18_DONE' not in text:
        raise ValueError('incomplete timing run')
    rows = []
    for map_block in text.split(' FOG18_MAP_')[1:]:
        name = map_block.splitlines()[0]
        for owner in (0, 1):
            cpu = map_block.split(f' FOG18_CPU_{owner}')[1].split(f' FOG18_GPU_{owner}')[0]
            gpu = map_block.split(f' FOG18_GPU_{owner}')[1].split(f' FOG18_END_{owner}')[0]
            metrics = [('CPU_material',cpu,r'CPU material emitters: ([0-9.]+) ms'),
                       ('CPU_list',cpu,r'CPU build: ([0-9.]+) ms'),
                       ('GPU_lists',gpu,r'Froxel fog light lists: ([0-9.]+)ms'),
                       ('GPU_inject',gpu,r'Froxel fog inject: ([0-9.]+)ms'),
                       ('GPU_main',gpu,r'Main View [0-9]+: ([0-9.]+)ms')]
            for metric, window, pattern in metrics:
                values = sorted(float(x) for x in re.findall(pattern,window))
                rows.append(dict(map=name,owner=owner,metric=metric,n=len(values),
                                 p50_ms=statistics.median(values) if values else '',
                                 p95_ms=values[math.ceil(.95*len(values))-1] if values else ''))
    write_csv(dest/'timing.csv',rows)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('run', type=Path)
    ap.add_argument('output', type=Path)
    ap.add_argument('--compare', action='append', nargs=4, default=[],
                    metavar=('LABEL','RUN','REFERENCE_SHOT','OTHER_SHOT'))
    ap.add_argument('--timing-run', type=Path)
    args = ap.parse_args()
    summarize(args.run,args.output)
    compare_runs(args.run,args.output,args.compare)
    if args.timing_run:
        timings(args.timing_run,args.output)
