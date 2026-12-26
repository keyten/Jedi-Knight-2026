"""Package the AIR13 luminaire library on top of unchanged AIR12 atmosphere data."""
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from hashlib import sha256
import json

LIBRARY = Path(__file__).parent / 'lightscene/fixtures13'
MAPS = ('hoth3', 'vjun1', 'vjun2', 'vjun3')


def build(base, scene, output, *, library=LIBRARY, maps=MAPS, expected='fa44c3935cac72b5d57e69c64cd8d2194f0e2f5d50c73379f3b8fb51510820b1'):
    if sha256(base.read_bytes()).hexdigest() != expected:
        raise ValueError('Unexpected input atmosphere archive')
    with ZipFile(base) as air, ZipFile(scene) as rc:
        data = {name: air.read(name) for name in air.namelist()}
        for name in maps:
            doc = json.loads((library / (name + '.json')).read_bytes())
            raw = rc.read(f'maps/{name}.lightscene.json')
            level = json.loads(raw)
            if (doc['map'] != name or doc['sceneSha256'] != sha256(raw).hexdigest()
                    or doc['bspSha256'] != level['bspSha256']):
                raise ValueError(name)
            by_id = {s['id']: s for s in level['sources']}
            seen = set()
            for item in doc['fixtures']:
                key = item['id']
                s = by_id[key]
                origin = s['origin']
                if (key in seen or not s['channels']['fog'] or not s['channels']['shadows']
                        or not 0 <= item['startWorld'] <= 32 or not 1 <= item['edgeWorld'] <= 32
                        or not 0 <= item['spread'] <= .5 or not item['startWorld'] + item['edgeWorld'] < item['reachWorld'] <= min(256, s['rangeWorld'])
                        or not 0 <= item['density'] <= .0001 or not 0 < item['strength'] <= 3):
                    raise ValueError(key)
                seen.add(key)
                if 'modelBinding' in item:
                    link = item['modelBinding']
                    if origin['model'] != link['path'] or origin['entity'] != link['entity'] or not link['shellFree']:
                        raise ValueError(key)
                elif origin['surface'] != item['surface'] or origin['shader'] != item['family'] or item['shellSurface'] != -1:
                    raise ValueError(key)
            payload = (json.dumps(doc, allow_nan=False, separators=(',', ':')) + '\n').encode()
            if len(payload) > 128*1024 or len(seen) > 256:
                raise ValueError(f'{name} exceeds SP fixture capacity')
            data[f'lighting/fixture-beams/{name}.json'] = payload
    output.parent.mkdir(exist_ok=True, parents=True)
    with ZipFile(output, 'w') as pack:
        for path, payload in sorted(data.items()):
            pack.writestr(ZipInfo(path), payload, compress_type=ZIP_DEFLATED)
    print(output, sha256(output.read_bytes()).hexdigest())


if __name__ == '__main__':
    build(Path('build/air12/air-27z-v11.pk3'), Path('build/lighting-rc/improv_20_lightscene.pk3'),
          Path('build/air13/air-27z-v12.pk3'))
