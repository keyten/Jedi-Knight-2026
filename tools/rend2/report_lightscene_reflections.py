"""Check SHA-bound stock probe inventory and paired SSR receiver captures."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import zipfile
from contextlib import ExitStack

from PIL import Image, ImageChops

CLASSES = ('misc_cubemap', 'info_player_deathmatch', 'info_player_start',
           'info_player_duel', 'info_player_intermission')


def check_room(data, digest):
    # A separating brush plane suffices for a convex brush. Test the clear
    # interior down to the receiver. The last unit fades inside the floor.
    source = (Path(__file__).resolve().parents[2]/'shared/rd-rend2/tr_bsp.cpp').read_text(encoding='utf8')
    pattern = r'"'+digest+r'",\s*\{([^}]+)\},\s*([0-9]+)'
    match = re.search(pattern, source)
    if not match:
        return False
    origin = tuple(map(float, match[1].split(',')))
    extent = (float(match[2]), float(match[2]), 55.99)

    def lump(index):
        base, size = struct.unpack_from('<ii', data, 8 + 8*index)
        return memoryview(data)[base:base+size]

    shaders, planes, brushes, sides = map(lump, (1, 2, 8, 9))
    first, count = struct.unpack_from('<ii', lump(7), 32)
    for brush in range(first, first+count):
        start, n, shader = struct.unpack_from('<iii', brushes, 12*brush)
        if not struct.unpack_from('<i', shaders, shader*72+68)[0] & 1:
            continue
        for i in range(start, start+n):
            plane = struct.unpack_from('<i', sides, i*12)[0]
            x, y, z, distance = struct.unpack_from('<ffff', planes, plane*16)
            if sum(a*b - abs(a)*c for a, b, c in zip((x,y,z), origin, extent)) > distance:
                break
        else:
            raise ValueError(f'Room intersects solid brush {brush} on {digest}')
    return True


def inspect_bsp(data, scene):
    if hashlib.sha256(data).hexdigest() != scene['bspSha256']:
        raise ValueError('BSP hash mismatch for '+scene['map'])
    room = check_room(data, scene['bspSha256'])
    offset, size = struct.unpack_from('<ii', data, 8)
    lump = data[offset:offset+size].decode('latin1')
    entities = [dict(re.findall(r'"([^"]+)"\s*"([^"]*)"', body.lower()))
                for body in re.findall(r'\{([^{}]*)\}', lump)]
    for name in CLASSES:
        found = [e for e in entities if e.get('classname') == name]
        if found:
            return name, len(found), found[0].get('origin', 'missing'), int(room)
    return 'none', 0, '-', int(room)


def assignments(log, name):
    # Each map load precedes its two shots. Do not borrow a counter from
    # the previous map when the current map has no assignment pass.
    prefix = log.split('TEST_'+name+'-cube', 1)[0].rsplit('TEST_', 1)[-1]
    if 'LightScene room support=1 validated=1 linear=1 probes=1\n' not in prefix:
        raise ValueError('Expected one stock runtime probe for '+name)
    rows = re.findall(r'LightScene BSP probes surfaces=(\d+) unbounded=(\d+) unmatched=(\d+) assigned=(\d+)', prefix)
    if len(rows) != 1:
        raise ValueError('Expected one BSP assignment pass for '+name)
    total, unbounded, unmatched, assigned = map(int, rows[0])
    if total != unbounded + unmatched + assigned:
        raise ValueError('Inconsistent BSP counts for '+name)
    return total, unbounded, unmatched, assigned


def coverage(root, name, digest, room):
    # SSR debug 11 is the emitter proxy term. With entities off it gives
    # the same background as 8, including non-receiver stages and post FX.
    matches = list(root.glob('tour*/home/OpenJK/screenshots/'+name+'-cube.tga'))
    if len(matches) != 1:
        raise ValueError('Expected one paired survey for '+name)
    path = matches[0]
    log = (path.parents[1]/'qconsole.log').read_text(errors='replace')
    if 'ROOM_DONE' not in log:
        raise ValueError('Incomplete capture '+str(path))
    block = log.split('TEST_'+name+'-cube', 1)[1].split('TEST_', 1)[0]
    if 'bsp='+digest not in block:
        raise ValueError('Capture BSP differs from export for '+name)
    prefix = log.split('TEST_'+name+'-cube', 1)[0].rsplit('TEST_', 1)[-1]
    if prefix.count('room probe ready=1') != room:
        raise ValueError('Room capture mismatch for '+name)
    if 'Local owner=LightScene' not in block or 'localDirect=legacy' not in block:
        raise ValueError('Unexpected ownership '+name)
    def hdr(tag):
        section = log.split('TEST_'+name+'-'+tag, 1)[1].split('TEST_', 1)[0]
        return float(re.findall(r'hdrY=([0-9.e+-]+)', section)[-1])

    def read(tag):
        return Image.open(path.with_name(name+'-'+tag+'.tga')).convert('RGB')
    positive = ImageChops.subtract(read('cube'), read('emitters'))
    channels = positive.split()
    peak = ImageChops.lighter(ImageChops.lighter(*channels[:2]), channels[2])
    histogram = peak.histogram()
    return (*assignments(log, name), sum(histogram[1:]), sum(histogram[3:]), peak.getextrema()[1],
            format(hdr('cube') - hdr('emitters'), '.8g'))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('base', type=Path, help='GameData/base containing assets?.pk3')
    parser.add_argument('captures', type=Path)
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(('map', 'entity', 'count', 'origin', 'room', 'surfaces', 'unbounded', 'unmatched', 'assigned', 'positive_pixels', 'above_2', 'peak_8bit', 'hdr_roi_delta'))
    with ExitStack() as stack:
        files = {}
        for path in sorted(args.base.glob('assets?.pk3')):
            archive = stack.enter_context(zipfile.ZipFile(path))
            for entry in archive.namelist():
                files[entry.lower()] = archive, entry
        exports = sorted(Path('build/relighting/lightscene/maps').glob('*.lightscene.json'))
        if len(exports) != 34:
            raise ValueError('Expected 34 campaign exports')
        for path in exports:
            scene = json.loads(path.read_bytes())
            name = scene['map']
            if 'cubemaps/'+name+'/env.json' in files:
                raise ValueError('Environment override takes priority over BSP entities on '+name)
            archive, entry = files['maps/'+name+'.bsp']
            inventory = inspect_bsp(archive.read(entry), scene)
            writer.writerow((name, *inventory,
                             *coverage(args.captures, name, scene['bspSha256'], inventory[-1])))


if __name__ == '__main__':
    main()
