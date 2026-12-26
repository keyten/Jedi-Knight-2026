"""Verify installed Improv lighting and retain its small, byte-exact authoring inputs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent / 'improv'
PACKS = ('improv_20_lightscene.pk3', 'improv_21_spot_masks.pk3', 'improv_30_content.pk3')


def digest(data):
    return sha256(data).hexdigest()


def verify_grids(archive):
    maps = sorted(n[5:-16] for n in archive.namelist() if n.endswith('.lightscene.json'))
    if len(set(maps)) != 34 or len(maps) != 34:
        raise ValueError('Expected 34 campaign maps')
    count = 0
    for m in maps:
        prefix = f'maps/{m}/lighting/'
        meta = json.loads(archive.read(prefix + 'grid.json'))
        scene = archive.read(f'maps/{m}.lightscene.json')
        data = json.loads(scene)
        count += len(data['sources'])
        if data['map'] != m or data['bspSha256'] != meta['bspSha256']:
            raise ValueError(f'BSP mismatch for {m}')
        for key, payload in [('sceneSha256', scene),
                             ('arraySha256', archive.read(prefix + 'grid.bin')),
                             ('placementSha256', archive.read(prefix + 'grid.pos')),
                             ('materialSha256', archive.read(prefix + 'grid.rho'))]:
            if not payload or digest(payload) != meta[key]:
                raise ValueError(f'{m}: {key} mismatch')
        for extension in ('sh1', 'oc1', 'od2'):
            if not archive.getinfo(prefix + 'grid.' + extension).file_size:
                raise ValueError(f'{m}: empty {extension}')
    bad = archive.testzip()
    if bad is not None:
        raise ValueError(f'Failed ZIP integrity check: {bad}')
    print(f'{len(maps)} verified SH grids, {count} sources')


def collect(base):
    files = {}
    for name in PACKS:
        with ZipFile(base / name) as archive:
            if name == PACKS[0]:
                verify_grids(archive)
            for path in archive.namelist():
                if not re.fullmatch(r'(?:maps/[\w-]+\.lightscene\.json|lighting/[\w/-]+\.json|'
                                    r'lighting/cookies/[\w-]+\.png|improv(?:-lighting)?\.cfg|'
                                    r'mapcfg/[\w-]+\.cfg|effects/env/kor_fire_[a-z]+\.efx)', path):
                    continue
                files[path] = archive.read(path)
                if path.startswith('lighting/spot-masks/'):
                    mask = json.loads(files[path])
                    if digest(files[f"maps/{mask['map']}.lightscene.json"]) != mask['sceneSha256']:
                        raise ValueError(f'Stale binding: {path}')
            if name == PACKS[2]:
                # Record just the lighting choices, not the game's entity lumps.
                choices = {}
                for m in ('kor1', 'kor2'):
                    entities = re.findall(rb'\{[^{}]*\}', archive.read(f'maps/{m}.ent'))
                    assignments = []
                    for i, entity in enumerate(entities):
                        fields = {k.lower(): v for k, v in re.findall(rb'"([^"]+)"\s*"([^"]*)"', entity)}
                        fx = fields.get(b'fxfile', b'').lower()
                        if fx.startswith((b'env/kor_fire_', b'env/small_fire')):
                            assignments.append(dict(entity=i, origin=fields[b'origin'].decode(), fx=fx.decode()))
                    choices[m] = assignments
                files['korriban-fire.json'] = (json.dumps(choices, indent=2) + '\n').encode()
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path, nargs='?', default=Path('../OpenJK/build-rend2/base'))
    parser.add_argument('--write', action='store_true', help='Update the tracked snapshot after verification')
    args = parser.parse_args()
    files = collect(args.base)
    for name, data in files.items():
        dest = ROOT / name
        if args.write:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        if dest.read_bytes() != data:
            raise ValueError(f'Changed input: {name}')
    extras = [p for p in ROOT.rglob('*') if p.is_file() and p.name not in ('.gitattributes', 'README.md')
              and p.relative_to(ROOT).as_posix() not in files]
    if extras:
        raise ValueError(f'Unexpected files in snapshot: {extras}')
    print(f'{len(files)} lighting inputs, {sum(map(len, files.values()))} bytes, no baked grids')


if __name__ == '__main__':
    main()
