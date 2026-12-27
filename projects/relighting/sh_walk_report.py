"""Pair the actual SP sampler results, distinguishing fallbacks from accepted SH."""
from collections import Counter
import csv
import json
from pathlib import Path
import re
import sys


def read(run):
    out = {}
    done = set()
    m = None
    with (run/'home/base/qconsole.log').open(errors='replace') as log:
        for line in log:
            if ' WALK_' in line:
                m = line.split(' WALK_')[1].strip()
                legacy = None
            elif ' DONE_' in line:
                if m != line.split(' DONE_')[1].strip():
                    raise ValueError(line)
                done.add(m)
                m = None
            elif m and ' GridLegacy ' in line:
                legacy = max(map(float, line.split(' GridLegacy ')[1].split()))
            elif m and ' GridPlayerFit ' in line:
                fits, blocked, fraction = map(float, line.split(' GridPlayerFit ')[1].split())
                standing = not fits and not blocked and fraction < 1
            elif m and ' Grid probe (' in line:
                p, dc, status = re.search(r'probe \((.+?)\).* L2=(\S+).* status=(\S+)', line).groups()
                if (m, p) in out:
                    raise ValueError('Duplicate probe '+line)
                out[m, p] = (standing, status, float(dc), legacy)
                legacy = None
    return out, done


def compare(before, after, output):
    a, maps = read(before)
    b, other = read(after)
    if not a.keys() <= b.keys() or maps != other or len(maps) != 34:
        raise ValueError('Incomplete campaign')
    for m in maps:
        hot = after/(m+'.hot.json')
        if hot.exists() and any((m, point) not in b for point in json.loads(hot.read_text())):
            raise ValueError('Incomplete hotspot test on '+m)
        for run, samples in [(before, a), (after, b)]:
            expected = sum(len(path.read_text().splitlines())
                           for path in run.glob('home/base/'+m+'_walk[0-9]*.cfg'))
            if expected != sum(key[0] == m for key in samples):
                raise ValueError('Missing probe output on '+m)
    with output.open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow('map xyz standing oldStatus newStatus oldDC newDC legacyMax'.split())
        totals = Counter()
        for m in sorted(maps):
            counts = Counter()
            for key, (valid, status, dc, legacy) in b.items():
                if key[0] != m:
                    continue
                if key not in a:
                    writer.writerow([*key, int(valid), 'hot', status, '', dc, legacy])
                    counts['hotNodes'] += 1
                    counts['hotStanding'] += int(valid)
                    counts['hotConfirmed'] += int(valid and dc > 1 and status == 'accepted')
                    continue
                old_fit, old_status, old, _ = a[key]
                writer.writerow([*key, int(valid and old_fit), old_status, status, old, dc, legacy])
                counts['total'] += 1
                if not valid or not old_fit:
                    continue
                counts['standing'] += 1
                if old_status == 'accepted' and old < .001:
                    counts['darkBefore'] += 1
                if status == 'accepted':
                    counts['accepted'] += 1
                    counts['darkAfter'] += int(dc < .001)
                    counts['brightAfter'] += int(dc > 1)
                else:
                    counts[status] += 1
                    if not legacy:
                        counts['missingLegacy'] += 1
            totals.update(counts)
            print(m, dict(counts))
        print('all', dict(totals))
        if totals['darkAfter'] or totals['missingLegacy'] or not totals['accepted']:
            raise ValueError('Unresolved dark probes or no SH coverage')


if __name__ == '__main__':
    compare(*map(Path, sys.argv[1:]))
