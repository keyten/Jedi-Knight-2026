"""Audit local Jedi Academy assets and build the Rend2 surface emission PK3."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import csv
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import struct
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'pbr-overhaul-2'))
from audit import comments, directives, normalized, read, shader_uses, stage_refs


PACKAGE = 'zzzz_stock_emissive.pk3'
SCRIPTS = re.compile(r'^shaders/.+\.shader$')
EMISSIVE_KEYS = {'emissivemap', 'emissivecolor', 'emissivescale', 'emissivenits',
                 'emissiveluminance', 'glow'}
ADDITIVE = {('add',), ('gl_one', 'gl_one'), ('gl_src_alpha', 'gl_one'),
            ('gl_one', 'gl_one_minus_src_color')}
PROFILES = {
    # Reference-white nits, then smoothstep bounds for peak RGB and chroma.
    'lamp': (3000, (.47, .82), None),
    'bright_lamp': (4500, (.52, .85), None),
    'soft_lamp': (1600, (.36, .78), None),
    'tinted_lamp': (2800, (.36, .74), (.08, .31)),
    'screen': (400, (.20, .63), None),
    'panel': (320, (.30, .68), (.13, .40)),
    'indicator': (180, (.32, .72), (.19, .48)),
    'neon': (1050, (.24, .71), None),
    'window': (340, (.35, .69), None),
    'energy': (1250, (.29, .68), (.12, .43)),
}
SIGNAL = re.compile(r'light|lamp|bulb|neon|glow|screen|monitor|console|computer|control|'
                    r'terminal|display|holo|indicator|button|switch|led\d|sign|'
                    r'panel|torch|flame|lava|reactor|energy|power|engine|thrust|'
                    r'window|alarm|electric|emissi|lit(?:_|\d|$)|luma|lasers?|cell|'
                    r'consol|readout|radar|interface|traffic|candle|sconce|teleport')
EXCLUDE = re.compile(r'_(?:n|nh|h|s|orms?|rmos?|moxr|mosr|specgloss|normal|roughness|'
                     r'metallic|ao|height|puddle|pbr|sss|material|transmission)(?:\d*)$')


def source_name(source):
    return f'{Path(source[0].filename).name}:{source[1]}'


def members(archives):
    # FS_ListFiles traverses the highest-priority archive first, with ZIP order
    # inside each archive. Rend2 then scans that list in reverse script order.
    files = {}
    for archive in reversed(archives):
        for name in archive.namelist():
            if not name.endswith('/'):
                files.setdefault(name.replace('\\', '/').lower(), (archive, name))
    return files


def declarations(text):
    stack = []
    for match in re.finditer(r'/\*.*?\*/|//[^\n]*|"[^"\n]*"|[{}]|[^\s{}]+', text, re.S):
        token = match[0]
        if token.startswith(('/', '#')):
            continue
        if token == '{':
            stack.append(match.end())
            if len(stack) == 1:
                stages = []
        elif token == '}':
            if not stack:
                raise ValueError('Unexpected shader closing brace')
            start = stack.pop()
            if stack:
                stages.append((start, match.start()))
            else:
                yield name, root_start, start, match.end(), stages
        elif not stack:
            name, root_start = normalized(token), match.start()
    if stack:
        raise ValueError('Unclosed shader declaration')


def definitions(files):
    result = defaultdict(list)
    texts = {}
    scripts = [key for key in files if SCRIPTS.fullmatch(key)]
    for script in reversed(scripts):
        mtr = script[:-7] + '.mtr'
        path = mtr if mtr in files and read(files[mtr]) else script
        text = read(files[path]).decode('latin1')
        texts[path] = text
        for name, start, opening_end, end, spans in declarations(text):
            stages = [directives(comments(text[a:b])) for a, b in spans]
            root = directives(re.sub(r'\{[^{}]*\}', '', comments(text[opening_end:end-1])))
            result[name].append(dict(path=path, start=start, end=end, spans=spans, stages=stages, root=root))
    return result, texts


def resolve(files, key, requested=''):
    if requested.lower() in files:
        return files[requested.lower()]
    return next((files[key + '.' + ext] for ext in ('jpg', 'png', 'tga') if key + '.' + ext in files), None)


def load(source):
    with Image.open(BytesIO(read(source))) as im:
        return im.convert('RGBA')


def visual_candidate(key):
    if not key.startswith(('models/', 'textures/')) or EXCLUDE.search(key.rsplit('/', 1)[-1]):
        return False
    return not key.startswith(('models/weaphits/', 'models/effects/', 'textures/system/',
                               'textures/skies/', 'textures/sky/', 'textures/flares/', 'textures/common/'))


def covered(definition):
    return any(stage.keys() & EMISSIVE_KEYS or tuple(stage.get('blendfunc', ())) in ADDITIVE and
               not set(stage) & {'detail', 'surfacesprites'} and
               not {'portal', 'lightingspecular'} & set(stage.get('alphagen', ())) and
               not {'environment', 'environmentmapped', 'lightmap'} & set(stage.get('tcgen', ())) and
               not {'lightingdiffuse', 'lightingdiffuseentity'} & set(stage.get('rgbgen', ()))
               for stage in definition['stages'])


def image_paths(files):
    return {normalized(path) for path in files if path.endswith(('.jpg', '.png', '.tga', '.dds', '.jpeg'))}


def scan(files, stock, defs):
    refs = shader_uses(files)
    stock_refs = shader_uses(stock)
    stock_images = image_paths(stock)
    uses = defaultdict(list)
    known = defaultdict(list)
    for name, variants in defs.items():
        definition = variants[0]
        material_uses = refs.get(name, set())
        already = covered(definition)
        for index, stage in enumerate(definition['stages']):
            for key in stage_refs(stage):
                row = dict(material=name, stage=index, source=definition['path'], refs=sorted(material_uses))
                (known if already else uses)[key].append(row)
    for name in refs.keys() - defs.keys():
        uses[name].append(dict(material=name, stage=None, source=None, refs=sorted(refs[name])))

    rows = []
    for key in sorted(image_paths(files)):
        source = resolve(files, key)
        evidence = [key.rsplit('/', 1)[-1]]
        for usage in uses[key]:
            evidence.append(usage['material'].rsplit('/', 1)[-1])
            evidence.extend(Path(ref).stem for ref in usage['refs'] if ref.endswith(('.md3', '.glm')))
        hinted = any(SIGNAL.search(value) for value in evidence)
        if not hinted:
            hinted = any('q3map_surfacelight' in defs[u['material']][0]['root']
                         for u in uses[key] if u['stage'] is not None)
        rows.append(dict(texture=key, source=source_name(source) if source else None,
                         stock=key in stock_images, uses=uses[key], existing=known[key],
                         signal=hinted, eligible=visual_candidate(key)))
    summary = dict(stock_images=len(stock_images), all_images=len(rows),
                   stock_material_refs=len(stock_refs), all_material_refs=len(refs),
                   shader_names=len(defs), stock_assets=dict(count_assets(stock)),
                   all_assets=dict(count_assets(files)))
    return rows, summary


def count_assets(files):
    return Counter(Path(path).suffix[1:] for path in files
                   if path.endswith(('.md3', '.glm', '.gla', '.skin', '.bsp', '.ase', '.mdr', '.md4')))


def sheet(files, rows, out, name, columns=8, per_page=80):
    width, height = 160, 99
    for first in range(0, len(rows), per_page):
        page = rows[first:first+per_page]
        canvas = Image.new('RGB', (columns*width, ((len(page)+columns-1)//columns)*height), '#262626')
        draw = ImageDraw.Draw(canvas)
        for i, row in enumerate(page):
            if isinstance(row, tuple):
                number, key = row
            else:
                number, key = first+i, row['texture']
            source = resolve(files, key)
            if source is None:
                continue
            im = load(source)
            im.thumbnail((width-8, height-30))
            x, y = (i%columns)*width, (i//columns)*height
            canvas.paste(im, (x+(width-im.width)//2, y), im)
            draw.text((x+3, y+69), f'{number}  {key.rsplit("/", 2)[-2]}', fill='white')
            draw.text((x+3, y+83), key.rsplit('/', 1)[-1][:26], fill='#d4d4d4')
        canvas.save(out / f'{name}-{first//per_page+1:02}.jpg', quality=85)


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf8')


def pixel_score(source):
    picture = load(source)
    picture.thumbnail((112, 112))
    values = np.asarray(picture, dtype=np.float32) / 255
    rgb = values[:, :, :3]
    peak = rgb.max(axis=2)
    chroma = peak - rgb.min(axis=2)
    opaque = values[:, :, 3] > .75
    hot = (peak > .69) & (chroma > .36) & opaque
    blurred = np.asarray(Image.fromarray(np.uint8(peak*255)).filter(ImageFilter.GaussianBlur(2.5))) / 255
    contrast = np.clip(peak-blurred, 0, 1)
    bright = (rgb.min(axis=2) > .73) & (contrast > .13) & opaque
    color_score = np.mean(contrast[hot]*chroma[hot]) * min(1, np.sqrt(hot.mean()/.008)) if hot.any() else 0
    white_score = np.mean(contrast[bright]) * min(1, np.sqrt(bright.mean()/.012)) if bright.any() else 0
    return float(color_score), float(white_score)


def smoothstep(values, bounds):
    low, high = bounds
    t = np.clip((values-low)/(high-low), 0, 1)
    return t*t*(3-2*t)


def srgb_to_linear(rgb):
    return np.where(rgb <= .04045, rgb/12.92, ((rgb+.055)/1.055)**2.4)


def linear_to_srgb(rgb):
    return np.where(rgb <= .0031308, rgb*12.92, 1.055*rgb**(1/2.4)-.055)


def synthesize(source, recipe):
    nits, cutoff, chroma_cutoff = PROFILES[recipe['profile']]
    picture = load(source)
    values = np.asarray(picture, dtype=np.float32) / 255
    rgb = values[:, :, :3]
    peak = rgb.max(axis=2)
    saturation = peak - rgb.min(axis=2)
    weight = smoothstep(peak, recipe.get('cutoff', cutoff))
    if chroma_cutoff:
        weight *= smoothstep(saturation, recipe.get('chroma', chroma_cutoff))
    weight *= values[:, :, 3]
    if 'uv' in recipe:
        support = np.zeros(peak.shape, dtype=np.float32)
        for u0, v0, u1, v1 in recipe['uv']:
            support[round(v0*picture.height):round(v1*picture.height),
                    round(u0*picture.width):round(u1*picture.width)] = 1
        weight *= support
    emission = srgb_to_linear(rgb) * weight[:, :, None]
    # Shift the brightest emitting channel to reference white. Keep sRGB hue
    # and relative per-pixel luminance, including black housings and frames.
    peak_linear = float(np.max(emission))
    if peak_linear < .001:
        raise ValueError('Empty mask for ' + source_name(source))
    emission /= peak_linear
    pixels = np.uint8(np.rint(linear_to_srgb(emission).clip(0, 1)*255))
    return Image.fromarray(pixels), recipe.get('nits', nits), {
        'dimensions': list(picture.size), 'nonblack_fraction': round(float(np.any(pixels > 0, axis=2).mean()), 5),
        'peak_luminance_fraction': round(float((emission @ np.array([.2126, .7152, .0722])).max()), 5),
    }


def package(files, defs, rows, args, summary):
    recipes = json.loads(args.recipes.read_text(encoding='utf8'))
    audits = {r['texture']: r for r in rows}
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    payloads = {}
    records = []
    assignments = {}
    for key, recipe in sorted(recipes.items()):
        audit = audits[key]
        for use in audit['uses']:
            material = use['material']
            if material in assignments or not use['refs'] or material in recipe.get('skip', []):
                continue
            stage_index = use['stage']
            request = ''
            if stage_index is not None:
                stage = defs[material][0]['stages'][stage_index]
                request = (stage.get('map') or stage.get('clampmap') or [''])[0]
                if not request or stage.get('rgbgen', [])[:1] == ['wave'] or stage.keys() & {'detail', 'surfacesprites'}:
                    continue
                if set(stage.get('tcgen', ())) - {'texture', 'base'} or set(stage.get('alphagen', ())) & {'portal', 'lightingspecular'}:
                    continue
            if max(len(key), len(material)) >= 64:
                raise ValueError('Material path exceeds MAX_QPATH: ' + material)
            source = resolve(files, key, request)
            mask_source = resolve(files, recipe.get('source', key)) if 'source' in recipe else source
            short = sha256(source_name(mask_source).encode()).hexdigest()[:10]
            name = f'textures/rend2_emissive/{key.rsplit("/", 1)[-1][:22]}_{short}.png'
            if name not in payloads:
                mask, nits, stats = synthesize(mask_source, recipe)
                if len(name) >= 64:
                    raise ValueError(name)
                image = BytesIO()
                mask.save(image, format='PNG', optimize=True)
                payloads[name] = image.getvalue(), nits, stats
            _, nits, stats = payloads[name]
            assignments[material] = (key, name, nits)
            records.append(dict(material=material, diffuse=key, diffuse_source=source_name(source),
                                mask=name, mask_source=source_name(mask_source), nits=nits, profile=recipe['profile'],
                                references=use['refs'], stage_index=stage_index, **stats))
    manifest = 'shaders/stock_surfaces.emissive'
    path = output/PACKAGE
    with ZipFile(path.with_suffix('.building'), 'w') as archive:
        lines = ['// material diffuse emissiveMap emissiveNits']
        lines.extend(f'{material} {key} {name} {nits}' for material, (key, name, nits) in sorted(assignments.items()))
        archive.writestr(ZipInfo(manifest), '\n'.join(lines)+'\n', compress_type=ZIP_DEFLATED)
        for name, (data, _, _) in sorted(payloads.items()):
            archive.writestr(ZipInfo(name), data)
    with ZipFile(path.with_suffix('.building')) as archive:
        assert archive.testzip() is None
        assert len(archive.namelist()) == 1 + len(payloads)
        for name in payloads:
            with Image.open(BytesIO(archive.read(name))) as mask:
                assert mask.mode == 'RGB' and max(v[1] for v in mask.getextrema()) == 255
    path.with_suffix('.building').replace(path)
    summary.update(materials=len(assignments), masks=len(payloads), package_sha256=sha256(path.read_bytes()).hexdigest(),
                   unapplied=[key for key in sorted(recipes) if not any(r['diffuse'] == key for r in records)])
    dump(output/'coverage.json', dict(summary=summary, materials=sorted(records, key=lambda r: r['material'])))
    installed = {row['diffuse'] for row in records}
    with (output/'texture-audit.tsv').open('w', encoding='utf-8', newline='') as stream:
        log = csv.writer(stream, delimiter='\t')
        log.writerow(('texture', 'source', 'stock', 'decision', 'material_references', 'existing_shader_emission'))
        for row in rows:
            status = ('added' if row['texture'] in installed else 'existing' if row['existing'] else
                      'review_candidate' if 'candidate' in row else 'no_surface_usage' if not row['uses'] else
                      'outside_surface_scope' if not row['eligible'] else 'no_positive_fixture_evidence')
            log.writerow((row['texture'], row['source'], int(row['stock']), status,
                          '|'.join(sorted({u['material'] for u in row['uses']})),
                          '|'.join(sorted({u['material'] for u in row['existing']}))))
    if args.compare:
        pairs = [(label, key) for i, (key, mask, _) in enumerate(assignments.values())
                 for label, key in ((f'{i} src', key), (f'{i} mask', mask[:-4]))]
        with ZipFile(path) as archive:
            previews = {**files, **{name: (archive, name) for name in payloads}}
            sheet(previews, pairs, args.work, 'comparison', per_page=64)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path, help='GameData/base with the installed PK3 stack')
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--survey', action='store_true')
    parser.add_argument('--pixel-survey', action='store_true')
    parser.add_argument('--recipes', type=Path, default=HERE/'recipes.json')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--compare', action='store_true')
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        archives = [stack.enter_context(ZipFile(p)) for p in sorted(args.base.glob('*.pk3'), key=lambda p:p.name.lower())
                    if p.name.lower() != PACKAGE.lower()]
        stock_archives = [a for a in archives if re.fullmatch(r'assets[0-3]\.pk3', Path(a.filename).name.lower())]
        if len(stock_archives) != 4:
            parser.error('All four original assets0–3.pk3 archives are required')
        stock, files = members(stock_archives), members(archives)
        defs, texts = definitions(files)
        rows, summary = scan(files, stock, defs)
        candidates = [row for row in rows if row['signal'] and row['eligible'] and row['source'] and
                      (row['uses'] or row['stock'] and not row['existing'])]
        for i, row in enumerate(candidates):
            row['candidate'] = i
        summary['candidates'] = len(candidates)
        summary['archives'] = [Path(a.filename).name for a in archives]
        dump(args.work/'inventory.json', dict(summary=summary, textures=rows))
        dump(args.work/'candidates.json', candidates)
        print(json.dumps(summary, indent=2))
        if args.survey:
            sheet(files, candidates, args.work, 'candidates')
        if args.pixel_survey:
            for row in rows:
                if row['eligible'] and row['uses'] and row['source'] and not row['signal']:
                    row['pixel_score'], row['white_score'] = pixel_score(resolve(files, row['texture']))
            pixels = sorted((r for r in rows if r.get('pixel_score', 0) > .08),
                            key=lambda r: (-r['pixel_score'], r['texture']))
            dump(args.work/'pixel-candidates.json', pixels)
            sheet(files, pixels[:400], args.work, 'pixels')
            white = sorted((r for r in rows if r.get('white_score', 0) > .19),
                           key=lambda r: (-r['white_score'], r['texture']))
            dump(args.work/'white-candidates.json', white)
            sheet(files, white[:400], args.work, 'white')
            print('Pixel contrast candidates:', len(pixels), 'colored and', len(white), 'neutral')
        if args.output:
            print(package(files, defs, rows, args, summary))
            print(json.dumps({k: summary[k] for k in ('materials', 'masks', 'unapplied', 'package_sha256')}, indent=2))


if __name__ == '__main__':
    main()
