"""Compare masked hidden SP night captures. See projects/relighting/lightscene/NIGHT.md."""
import json
from pathlib import Path
import zipfile

from PIL import Image, ImageDraw

from report_lightscene_sky import fields


def rows(folder):
    home = folder / 'home/base'
    log = (home / 'qconsole.log').read_text(errors='replace')
    if 'SKY_TEST_DONE' not in log:
        raise ValueError(folder)
    for block in log.split('SKY_TEST_')[1:-1]:
        stem = block.splitlines()[0].strip()
        name, step, view = stem.split('-')
        block = block.split('Wrote screenshots/')[0]
        plan = block.split('LightScene mode=2 map=' + name + ' status=ready', 1)[1]
        for marker in ('Local owner=LightScene world/object localDirect=unbaked',
                       'direct dome=scene disk=scene', 'cookiesFailed=0'):
            if marker not in plan:
                raise ValueError((stem, marker))

        def sample(marker):
            return fields(next(line for line in reversed(block.splitlines()) if marker in line))

        ev, px = sample('EXPOSURE|'), sample('EXPOSURE_PIXELS|')
        if ev['origin'].split(',') != block.split('FX_CAMERA|')[1].split('|')[0].split() or ev['mode'] != 'physical-auto':
            raise ValueError(stem)
        rect = fields(plan.split('Local rect ')[1].splitlines()[0])
        with zipfile.ZipFile(home / 'zz_sky_test.pk3') as z:
            env = json.loads(z.read(f'maps/{name}.lightscene.json'))['environment']
        with Image.open(home / 'screenshots' / (stem + '.tga')) as src:
            img = src.convert('RGB')
        yield img, dict(map=name, view=int(view), step=int(step), run=folder.name,
                        origin=ev['origin'], forward=ev['forward'], ev=float(ev['applied']),
                        target=float(ev['target']), black=float(px['black']), clip=float(px['ldrClip']),
                        dhi=env['dome']['diffuseHorizontalLux'], dni=env['directional']['directNormalLux'],
                        submitted=int(rect['submitted']), eligible=int(rect['eligible']))


def main():
    root = Path('build/relighting')
    out = root / 'night-review'
    out.mkdir(exist_ok=True)
    runs = [list(rows(root / ('joint-' + k))) for k in ('base', 'mid', 'night', 'risk')]
    if [len(r) for r in runs] != [6, 6, 6, 12]:
        raise ValueError('Incomplete camera routes')
    for group in zip(*runs[:3]):
        if len({(r['map'], r['view'], r['origin'], r['forward']) for _, r in group}) != 1:
            raise ValueError('Camera mismatch')
    for filename, items in [('compare', [v for group in zip(*runs[:3]) for v in group if v[1]['step'] != 2]),
                            ('risk', runs[-1])]:
        sheet = Image.new('RGB', (3*384, 4*240), '#161920')
        draw = ImageDraw.Draw(sheet)
        for i, (img, r) in enumerate(items):
            x, y = i%3*384, i//3*240
            sheet.paste(img, (x, y+24))
            draw.text((x+5, y+5), '{map} #{view}   DHI {dhi:.2f}   DNI {dni:.2f}   EV {ev:.1f}   LTC {submitted}/{eligible}'.format(**r))
        sheet.save(out / (filename + '.png'))
    (out / 'metrics.json').write_text(json.dumps([r for run in runs for _, r in run], indent=2))


if __name__ == '__main__':
    main()
