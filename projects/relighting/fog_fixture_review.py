"""Offline fixture inventory for 27K9. Does not grant fog or publish lighting."""
import csv
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

ROOT = Path('projects/relighting/lightscene')
OUT = Path('build/air11')
FLAGS = ('efx', 'efxBounce', 'bounceProxy', 'transmissionProxy', 'environmentFill', 'replacedBy')
NON_FIXTURE = re.compile(r'crystal|ore_light|lava|grime|screen|console|glass|bacta|heater|tracklight|trim|panel1f1dark')


def closest(center, boxes):
    # Distance to a shell's bounds, not just its center. Includes native fallback.
    return min((math.sqrt(sum(max(0, lo[i]-v, v-hi[i])**2 for i, v in enumerate(center))), idx)
               for idx, lo, hi in boxes) if boxes else (float('inf'), None)


def classify(src, boxes, assets):
    origin, emitter = src['origin'], src['emitter']
    family = origin.get('model') or origin.get('shader') or origin['kind']
    shape = emitter['kind']
    if any(src.get(f) for f in FLAGS):
        return 'excluded', None, None
    if origin.get('model') in assets or src['id'].startswith('tank-neck-'):
        return 'model-shell', None, None
    if shape == 'tube':
        center = [(a+b)/2 for a,b in zip(emitter['start'],emitter['end'])]
    else:
        center = emitter['center']
    distance, index = closest(center, boxes)
    if distance < 48:
        return 'check-shell', index, round(distance, 2)
    if not src['channels']['fog'] or src.get('fogScale', 1) <= 0:
        return 'fog-off', None, None
    if NON_FIXTURE.search(family) or (family == 'manual' and shape != 'spot'):
        return 'review', None, None
    if shape == 'spot':
        return 'spot', None, None
    if shape == 'rect' and emitter.get('direction'):
        w,h = sorted(emitter['size'])
        if h > 192:
            return 'review', None, None
        return ('strip' if h > 3*w else 'panel'), None, None
    return 'soft', None, None


def main():
    boxes = defaultdict(list)
    for r in map(json.loads, (Path('build/air7')/'surfaces.jsonl').read_text().splitlines()):
        if r['model'] != 0:
            continue
        pts = list(zip(*(v[:3] for v in r['xyzst'])))
        boxes[r['map']].append((r['surface'], list(map(min, pts)), list(map(max, pts))))
    with ZipFile('build/fog-families/beam-shapes.pk3') as z:
        assets = json.loads(z.read('lighting/beam-shapes.json'))['assets']
    with ZipFile('build/hoth3-atmos/fog-accents-v2.pk3') as z:
        accents = {d['map']: d for d in (json.loads(z.read(k)) for k in z.namelist())}
    totals = Counter()
    fields = ['map','source','origin','family','shape','fog','accent','status','nearSurface','distance']
    OUT.mkdir(parents=True,exist_ok=True)
    with ZipFile('build/lighting-rc/improv_20_lightscene.pk3') as z, (OUT/'fixtures.csv').open('w', newline='') as f:
        writer = csv.writer(f,lineterminator='\n')
        writer.writerow(fields)
        for path in sorted(z.namelist()):
            if not path.endswith('.lightscene.json'):
                continue
            raw = z.read(path)
            doc = json.loads(raw)
            m = doc['map']
            lib = accents.get(m)
            if lib and lib['sceneSha256'] != hashlib.sha256(raw).hexdigest():
                raise ValueError(m)
            ids = {entry['id'] for entry in lib['accents']} if lib else set()
            for src in doc['sources']:
                status, index, distance = classify(src, boxes[m], assets)
                origin = src['origin']
                family = origin.get('model') or origin.get('shader') or origin['kind']
                writer.writerow([m,src['id'],origin['kind'],family,src['emitter']['kind'],int(src['channels']['fog']),
                                 int(src['id'] in ids),status,index,distance])
                totals[status] += 1
    rows = list(csv.DictReader((OUT/'fixtures.csv').open()))
    with (ROOT/'air11-fixtures.csv').open('w', newline='') as f:
        w = csv.writer(f,lineterminator='\n')
        w.writerow(['map','sources',*sorted(totals)])
        for m in sorted({r['map'] for r in rows}):
            count = Counter(r['status'] for r in rows if r['map']==m)
            w.writerow([m,sum(count.values()),*(count[k] for k in sorted(totals))])
    print(totals)


if __name__ == '__main__':
    main()
