"""Validate the shipping SP sampler against the original player-fit holdout set."""
from collections import Counter
import csv
import json
from pathlib import Path
import sys

from .sh_walk_report import read


def verify(reference, run, output):
    values, completed = read(run)
    with reference.open() as f:
        rows = [r for r in csv.DictReader(f) if r.get('oldStatus') != 'hot']
    original = {(r['map'], r['xyz']): r for r in rows}
    maps = {m for m, p in original}
    if len(maps) != 34 or not maps <= completed or not original.keys() <= values.keys():
        raise ValueError('Incomplete campaign')
    totals = Counter()
    per_map = {}
    issues = []
    for (m, p), r in original.items():
        counts = per_map.setdefault(m, Counter())
        valid, status, dc, legacy = values[m, p]
        old = r['newStatus']
        counts['positions'] += 1
        if r['standing'] != '1':
            if valid and (status != 'accepted' or dc < .001):
                issues.append((m, p, 'new fit', status, dc))
            continue
        counts['standingBefore'] += 1
        counts['standingBoth'] += int(valid)
        if old != 'accepted':
            counts[old] += 1
            counts['recovered'] += int(status == 'accepted' and dc >= .001)
        if old == 'style':
            off = values['off_'+m, p]
            counts['styleFallbackWhenOff'] += int(off[1] == 'style')
            if off[1] != 'style':
                issues.append((m, p, 'unexpected switch-off result', off[1], off[2]))
        if status != 'accepted' or dc < .001:
            issues.append((m, p, old, status, dc))
        if dc > 1:
            counts['bright'] += 1
        counts['accepted'] += int(status == 'accepted')
    for counts in per_map.values():
        totals.update(counts)
    out = dict(total=totals, maps=per_map, issues=issues)
    output.write_text(json.dumps(out, indent=2, sort_keys=True)+'\n')
    print(dict(totals), len(issues), issues[:12])
    if issues:
        raise ValueError('See coverage report')


if __name__ == '__main__':
    verify(*map(Path, sys.argv[1:]))
