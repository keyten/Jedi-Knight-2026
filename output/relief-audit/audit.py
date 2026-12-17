"""Inventory the effective assets of one local Rend2 base directory."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import csv
from functools import lru_cache
from io import BytesIO
import json
from pathlib import Path
import re
import struct
import sys
from zipfile import ZipFile

from PIL import Image, ImageDraw

OUTPUT = Path(__file__).resolve().parent
sys.path[:0] = [str(OUTPUT.parent / folder) for folder in ('stock-relief', 'pbr-overhaul-2')]
from audit import comments, definitions, normalized, one
from bsp_coverage import surfaces
from build_relief import (IMAGE_KEYS, SHALLOW_AFTER_REVIEW, THIN, category,
                          profile, stage_info)

LOADABLE = ('.jpg', '.png', '.tga')
KEYS = ('normalmap', 'normalheightmap', 'heightmap')
IMAGE_SUFFIX = re.compile(
    r'_(?:n|nh|rmo|orm|orms|rmos|specgloss|roughness|metalness|ao|height|depth|normal|displacement)$'
)
OFF = {'*off', 'off', 'none', 'nodraw', 'null', '-', '[nomaterial]'}
RELIEF = re.compile(
    r'brick|cobble|flagstone|masonry|carv|engrave|gravel|rubble|cliff|rock|crag|'
    r'ruin|(?:stone|floor|wall).*tile|tile.*(?:floor|stone)|paver|rivet|ribbed|'
    r'corrugat|treadplate|diamondplate|groove|vent|grill|grate|recess|track'
)
PRINTED = re.compile(r'(?<![a-z])(?:paint|stripe|stencil|logo|label|decal|poster|stain|sign|blood)')
MODEL_DETAIL = re.compile(r'bolt|gears?|rivets?|tracks?|tread|ribbed|carv|rock|rubble|vent|armor|armour')
NON_RELIEF = {
    'textures/mp/s_metalc': 'Гладкий окрашенный металл. Альфа управляет слоем отражения.',
    'textures/mp/s_metalc_dark': 'Тот же гладкий металл с более тёмной окраской.',
    'textures/impdetention/interference2': 'Изображение помех. Контраст описывает сигнал.',
    'textures/kejim/flatwhite': 'Однотонный вспомогательный материал.',
    'textures/mp/black': 'Однотонный фон.',
    'textures/hoth/hothsky': 'Однотонный фон.',
    'textures/danger/scorch': 'След копоти на другом материале.',
    'textures/danger/numbers': 'Печатная маркировка.',
    'models/map_objects/desert/vent_grime': 'Альфа грязи поверх вентиляции.',
    'models/map_objects/factory/fgen_beam2': 'Светящаяся стадия генератора.',
    'models/map_objects/wedge/blue': 'Однотонная заливка.',
    'models/weapons2/concussion/power32': 'Энергетический слой.',
}
VISUAL_NORMAL = {
    'textures/cairn/vdoor': ('add_normal', 'Рельсы, кромки и швы. Жёлтые полосы оставить плоскими.'),
    'models/players/jedi_tf/head_02': ('add_normal', 'Мягкая нормаль лица и отдельная обработка UV губ, век и волос.'),
    'textures/kejim/mp_barrel': ('optional_normal', 'Атлас обшивки. Мелкие стыки и крепёж, геометрия задаёт форму.'),
    'models/map_objects/rail/chair': ('optional_normal', 'Атлас кресла. Слабые швы и износ, если кресло видно вблизи.'),
    'textures/doomgiver/deathcon2a': ('optional_normal', 'Атлас консоли. Фаски рамок отдельно от светящихся и печатных элементов.'),
}
VISUAL_HEIGHT = {
    'textures/vjun/vent2': ('add_height', 'Глубина между вертикальными ламелями.'),
    'textures/vjun/vent': ('add_height', 'Углубления под горизонтальными ламелями.'),
    'textures/desert/vent_tube': ('add_height', 'Неглубокие стыки и края металлических секций.'),
    'textures/rail/large_vent': ('add_height', 'Повторяющиеся углубления между рёбрами.'),
    'textures/rail/large_vent_panel': ('add_height', 'Утопленные панели и фаски рамки.'),
    'textures/desert/concrete_wall_tall_vent': ('review_height', 'Углубить только узкую вентиляционную щель, бетон оставить на базовой плоскости.'),
    'textures/desert/vent_plate': ('review_height', 'POM для глухих углублений. Для сквозных отверстий нужна альфа или сетка.'),
    'textures/cairn/vdoor': ('review_height', 'После нормали проверить неглубокую высоту рельсов на плоских участках.'),
    'textures/hoth/h_basicwall_2': ('review_height', 'Проверить профиль поперечных рёбер.'),
    'textures/hoth/floorpanel_02': ('review_height', 'Фаски между плитами. Держать глубину небольшой.'),
    'textures/quicktrip/qt_wall2': ('review_height', 'Сколы и трещины камня читаются крупнее зерна. Проверить в масштабе карты.'),
    'textures/korriban/door': ('review_layers', 'Стык плит и центральный орнамент. Сохранить совмещение стадий.'),
    'textures/vjun/vader_floor': ('review_layers', 'Фаски восьмиугольных элементов. Сверить маску и базовую стадию.'),
    'textures/factory/basewall_vent': ('review_layers', 'Углубления верхней и нижней вентиляции плюс центральная накладка.'),
    'textures/rift/basewall_ornate': ('review_layers', 'Выступ рамки и кольцевой орнамент. Проверить совмещение слоёв.'),
    'textures/rift/basepiller': ('review_layers', 'Крупная лепнина. POM только там, где профиль не формирует силуэт.'),
    'textures/rift/thin_trim2': ('review_layers', 'Приподнятая окантовка с кольцом. Позолоту отделить от профиля.'),
    'textures/cairn/wall02_reactor': ('review_layers', 'Вертикальные полости. Сохранить регистрацию слоёв.'),
    'textures/hoth/blast_panel4': ('review_layers', 'Неглубокие щели в металлическом кожухе.'),
    'textures/rocky_ruins/grate_light': ('review_layers', 'Неглубокая рамка вокруг ламп. Свечение и непрозрачную рамку сводить отдельно.'),
    'models/map_objects/factory/vent': ('review_model', 'Высота допустима на плоской части атласа, вдали от UV-швов.'),
    'models/map_objects/desert/vent': ('review_model', 'Углубление щели на плоской части. Внешние грани остаются в сетке.'),
    'models/map_objects/bounty/rockets': ('none', 'Изогнутый атлас ракет и модели с собственным силуэтом.'),
    'models/map_objects/bounty/rockets_fake': ('none', 'Раздельные UV-острова. Использовать сетку и существующую нормаль.'),
    'models/items/rockets': ('none', 'Отдельные UV-острова на изогнутой геометрии.'),
    'models/items/metallic_bolts': ('none', 'Выемки на головке уже читаются сеткой и нормалью.'),
    'models/map_objects/ships/falcon_landing_gear': ('none', 'Атлас раздельных участков сложной формы. Фактические отверстия задавать сеткой.'),
}


def entries(base, stack):
    files = {}
    archives = []
    for path in sorted(base.glob('*.pk3'), key=lambda p: p.name.lower()):
        archive = stack.enter_context(ZipFile(path))
        archives.append({'name': path.name, 'bytes': path.stat().st_size})
        for item in archive.infolist():
            if not item.is_dir():
                files[item.filename.lower()] = (archive, item.filename)
    loose = []
    for path in sorted(base.rglob('*')):
        if path.is_file() and path.suffix.lower() != '.pk3':
            name = path.relative_to(base).as_posix()
            if name.lower().startswith(('maps/', 'models/', 'shaders/', 'textures/')):
                loose.append(name)
                files.setdefault(name.lower(), (None, path))
    return files, archives, loose


def payload(entry):
    archive, name = entry
    return archive.read(name) if archive else name.read_bytes()


def location(entry):
    if not entry:
        return ''
    archive, name = entry
    return f'{Path(archive.filename).name}:{name}' if archive else f'loose:{name.name}'


def find_image(files, stem, requested=''):
    ext = Path(requested).suffix.lower()
    for suffix in dict.fromkeys((ext, *LOADABLE)):
        if suffix in LOADABLE and (item := files.get(stem + suffix)):
            return item
    return None


def text64(raw, offset):
    return normalized(raw[offset:offset+64].split(b'\0', 1)[0].decode('latin1'))


def model_surfaces(raw, extension):
    if extension == '.md3' and raw[:4] == b'IDP3':
        count, _, _, _, offset, _ = struct.unpack_from('<6i', raw, 84)
        for _ in range(count):
            surface = text64(raw, offset+4)
            shaders = struct.unpack_from('<i', raw, offset+76)[0]
            start = struct.unpack_from('<i', raw, offset+92)[0]
            end = struct.unpack_from('<i', raw, offset+104)[0]
            if not (0 < end <= len(raw)-offset):
                raise ValueError('MD3 surface offset')
            for i in range(shaders):
                yield surface, text64(raw, offset+start+68*i), False
            if not shaders:
                yield surface, '', False
            offset += end
    elif extension == '.glm' and raw[:4] == b'2LGM':
        _, count, offset = struct.unpack_from('<3i', raw, 148)
        for _ in range(count):
            surface, shader = text64(raw, offset), text64(raw, offset+68)
            flags = struct.unpack_from('<I', raw, offset+64)[0]
            children = struct.unpack_from('<i', raw, offset+140)[0]
            if not (0 <= children <= (len(raw)-offset-144)//4):
                raise ValueError('GLM hierarchy offset')
            yield surface, shader, bool(flags & 1)
            offset += 144+4*children
    else:
        raise ValueError('unsupported model signature')


def references(files):
    rows = []
    models = defaultdict(lambda: defaultdict(set))
    errors = []
    domains = Counter()
    for name, entry in sorted(files.items()):
        ext = Path(name).suffix
        if ext not in {'.bsp', '.glm', '.md3', '.skin'}:
            continue
        domains[ext] += 1
        try:
            if ext == '.bsp':
                for material, count in surfaces(payload(entry)).items():
                    rows.append(('BSP', name, '', normalized(material), count, 'draw surface'))
            elif ext in {'.glm', '.md3'}:
                domain = 'GLM' if ext == '.glm' else 'MD3'
                for surface, material, bolt in model_surfaces(payload(entry), ext):
                    if bolt or surface.startswith(('tag_', '*')):
                        continue
                    models[Path(name).parent.as_posix()][surface].add(domain)
                    if material and material not in OFF:
                        rows.append((domain, name, surface, material, 1, 'embedded'))
        except (ValueError, IndexError, struct.error) as exc:
            errors.append([name, str(exc)])
    for name, entry in sorted(files.items()):
        if not name.endswith('.skin'):
            continue
        raw = comments(payload(entry).decode('latin1'))
        for line in raw.splitlines():
            if ',' not in line:
                continue
            surface, material = (normalized(v.strip()) for v in line.split(',', 1))
            if not surface or not material or material in OFF or surface.startswith(('tag_', '*')):
                continue
            matches = models[Path(name).parent.as_posix()].get(surface) or {'SKIN'}
            for domain in sorted(matches):
                rows.append((domain, name, surface, material, 1, 'skin alternative'))
    return sorted(set(rows)), dict(domains), errors


@lru_cache(maxsize=None)
def measure(entry, channel):
    if not entry:
        return 'missing', '', '', ''
    try:
        with Image.open(BytesIO(payload(entry))) as image:
            if channel == 'A':
                band = image.convert('RGBA').getchannel('A')
            else:
                band = image.convert('RGB').getchannel('R')
            histogram = band.histogram()
            low = next(i for i, n in enumerate(histogram) if n)
            high = next(i for i in range(255, -1, -1) if histogram[i])
            total = band.width * band.height
            average = sum(i*n for i, n in enumerate(histogram))/total
            sigma = (sum(n*(i-average)**2 for i, n in enumerate(histogram))/total)**.5
            return ('variable' if high > low else 'constant', low, high, round(sigma, 2))
    except (OSError, ValueError):
        return 'decode_error', '', '', ''


def shell_flag(definition):
    if not definition:
        return ''
    return 'yes' if 'pomsilhouette' in definition['root'] else ''


def file_maps(files, key, directives):
    n = find_image(files, key+'_n') if len(key)+2 < 64 else None
    nh = find_image(files, key+'_nh') if len(key)+3 < 64 else None
    explicit = {k: one(directives, k) for k in KEYS if one(directives, k)}
    resolved = {k: find_image(files, normalized(value), value) for k, value in explicit.items()}
    invalid = [v for k, v in explicit.items() if not resolved[k]]
    if resolved.get('heightmap'):
        height = resolved['heightmap']
        normal = resolved.get('normalmap') or resolved.get('normalheightmap') or height
        mode, channel = 'heightMap', 'R'
    elif resolved.get('normalheightmap'):
        normal = height = resolved['normalheightmap']
        mode, channel = 'normalHeightMap', 'A'
    elif resolved.get('normalmap'):
        normal, height, mode, channel = resolved['normalmap'], None, 'normalMap', ''
    else:
        normal, height = nh or n, nh
        mode, channel = ('_nh', 'A') if nh else ('_n', '') if n else ('', '')
    status, lo, hi, sigma = measure(height, channel) if height else ('missing', '', '', '')
    if any(k in explicit and not resolved[k] for k in ('normalmap', 'normalheightmap')):
        normal, height, mode, status, lo, hi, sigma = None, None, 'explicit_error', 'missing', '', '', ''
    return dict(normal_file=location(normal), height_file=location(height), normal_binding=mode,
                height_status=status, height_min=lo, height_max=hi, height_sigma=sigma,
                normal_sidecar=location(n), nh_sidecar=location(nh),
                explicit_missing=' | '.join(invalid))


def asset_class(key, info, use, source, auxiliary, sky, implicit=False):
    roles = {s['role'] for s in info}
    if not key or key.startswith('$'):
        return 'tools'
    if key in sky:
        return 'sky'
    if key.startswith(('textures/colors/', 'gfx/colors/')) or key in NON_RELIEF:
        return 'reviewed_flat_or_special'
    if auxiliary and not implicit and 'surface' not in roles:
        return 'data'
    if IMAGE_SUFFIX.search(key) and not implicit and not roles:
        return 'data'
    return category(key, info, implicit, auxiliary, {}) or (
        'unresolved' if not source else
        'legacy' if use and 'surface' not in roles and not implicit else
        'physical' if use or roles & {'surface', 'legacy'} else 'unconfirmed')


def recommendation(key, info, kind, usage, maps):
    role = info['role']
    if not key:
        return 'none', 'none', 'tools'
    if role in {'overlay', 'animated', 'glass', 'liquid', 'fog', 'tools', 'sky', 'ui_fx'}:
        return 'none', 'none', role
    if kind not in {'physical', 'legacy', 'unconfirmed'}:
        return 'none', 'none', kind
    if not usage:
        normal = 'review_usage'
    elif role == 'legacy' or info['blockers']:
        normal = 'check_binding'
    elif maps['normal_file']:
        normal = 'present'
    else:
        normal = 'add_normal'
    model = bool(usage.keys() & {'MD3', 'GLM', 'SKIN'}) and not usage.get('BSP')
    leaf = key.rsplit('/', 1)[-1]
    recipe = profile(key, [info], ())
    if maps['height_status'] == 'variable':
        return normal, 'present' if not info['blockers'] and role != 'legacy' else 'check_binding', 'height_data'
    if key in VISUAL_NORMAL and usage and not maps['normal_file']:
        normal = VISUAL_NORMAL[key][0]
    if key in VISUAL_HEIGHT and usage:
        return normal, VISUAL_HEIGHT[key][0], 'visual_review'
    if key in SHALLOW_AFTER_REVIEW:
        return normal, 'none', 'visual_shallow'
    if info['cutout'] or THIN.search(leaf):
        return normal, 'none', 'thin'
    if PRINTED.search(leaf):
        return normal, 'none', 'smooth'
    if info['layer'] or info['clamp']:
        return normal, 'none', 'stages'
    if not usage:
        return normal, 'none', 'unconfirmed'
    if model:
        if key.startswith(('models/players/', 'models/characters/', 'models/weapons/')) or recipe in {
                'skin', 'cloth', 'hair', 'leather', 'plastic'}:
            return normal, 'none', 'model'
        return normal, 'review_model' if MODEL_DETAIL.search(leaf) else 'none', 'model'
    if RELIEF.search(leaf) or recipe in {'masonry', 'stone', 'machined'}:
        return normal, 'check_binding' if role == 'legacy' or info['blockers'] else 'review_height', 'physical_depth'
    return normal, 'none', 'pattern'


def csv_write(name, rows):
    with (OUTPUT / name).open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, rows[0].keys(), dialect='excel-tab')
        writer.writeheader()
        writer.writerows(rows)


def audit(base, stack):
    files, archives, loose = entries(base, stack)
    img_files = {key: value for key, value in files.items() if Path(key).suffix in
                 (*LOADABLE, '.dds', '.jpeg', '.bmp', '.pcx', '.webp', '.exr')}
    imgs = defaultdict(list)
    for member in img_files:
        imgs[str(Path(member).with_suffix('')).replace('\\', '/')].append(member)
    refs, asset_counts, errors = references(files)
    use = defaultdict(Counter)
    by_material = defaultdict(set)
    for domain, asset, surface, material, count, _ in refs:
        use[material][domain] += count
        by_material[material].add(asset)
    # FS enumeration is high to low; Rend2 concatenates it backwards.
    # definitions() receives the effective file dictionary in low-to-high order.
    script_files = dict(sorted(files.items(), key=lambda p: (
        (p[1][0] is not None, Path(p[1][0].filename).name.lower()) if p[1][0] else (False, ''),
    )))
    defs = definitions(script_files)
    aux, sky = set(), set()
    infos = {}
    by_image = defaultdict(list)
    stage_rows = []
    for name in sorted(defs):
        definition = defs[name][0]
        shader_stages = definition['stages']
        for index, directive in enumerate(shader_stages):
            info = stage_info(name, definition, index, directive)
            if (name == 'models/map_objects/h_evil/alcove_mech' and
                    one(directive, 'alphafunc') == 'lt128' and 'depthwrite' in directive):
                # This stage writes the inverse mask for the effect. The GE128
                # material already binds alcove_mech_n via an explicit normalMap.
                info['role'] = 'overlay'
            infos[name, index] = info
            aux.update(normalized(v) for v in info['explicit'].values())
            for key in info['refs']:
                by_image[key].append(info)
        sk = definition['root'].get('skyparms', [])
        for value in sk[:1]+sk[2:3]:
            if value not in {'-', 'full'}:
                sky.update(normalized(value)+'_'+face for face in ('rt', 'lf', 'ft', 'bk', 'up', 'dn'))
    implicit = set(use)-set(defs)
    referenced_materials = len(use)
    for material in sorted(set(defs) | set(use)):
        definition = defs[material][0] if material in defs else None
        options = []
        if definition:
            for i, directive in enumerate(definition['stages']):
                info = infos[material, i]
                images = info['refs']
                command = next((d for d in IMAGE_KEYS if d in directive), '')
                raw_values = directive.get(command, [])
                if 'animmap' in command:
                    raw_values = raw_values[1:]
                labels = {normalized(value): value for value in raw_values}
                if images:
                    options.extend((i, key, labels.get(key, ''), directive, info) for key in images)
                else:
                    options.append((i, '', '', directive, info))
        if not options:
            is_implicit = definition is None
            info = dict(role='implicit' if is_implicit else 'tools', blockers=[], cutout=False,
                        clamp=False, layer=False, material='')
            options.append((-1, material if is_implicit else '', material, {}, info))
        for index, key, requested, directive, info in options:
            diffuse = find_image(files, key, requested) if key else None
            kind = asset_class(key, [info], use[material], diffuse, key in aux, sky, material in implicit)
            maps = file_maps(files, key, directive)
            normal, pom, reason = recommendation(key, info, kind, use[material], maps)
            primary = (info['role'] in {'surface', 'legacy', 'implicit'} and kind in
                       {'physical', 'legacy', 'unresolved', 'unconfirmed'})
            stage_rows.append(dict(
                material=material, stage=index, texture=key, color_file=location(diffuse),
                shader_file=location(files[definition['file']]) if definition else '',
                competing_definitions=len(defs.get(material, ())), role=info['role'], category=kind,
                base_candidate=int(primary), bsp_draws=use[material]['BSP'], md3_refs=use[material]['MD3'],
                glm_refs=use[material]['GLM'], other_skin_refs=use[material]['SKIN'],
                assets=' | '.join(sorted(by_material[material])),
                normal=normal, pom=pom, reason=reason, review=(
                    ' '.join(dict.fromkeys([VISUAL_NORMAL.get(key, ('',''))[1],
                                           VISUAL_HEIGHT.get(key, ('',''))[1]])).strip()
                    or NON_RELIEF.get(key, '')),
                blockers=' | '.join(info['blockers']), cutout=int(info['cutout']),
                pom_silhouette=shell_flag(definition), parallax_depth=one(directive, 'parallaxdepth'),
                **maps,
            ))
    stage_by_image = defaultdict(list)
    for row in stage_rows:
        if row['texture']:
            stage_by_image[row['texture']].append(row)
    texture_rows = []
    for key, members in sorted(imgs.items()):
        src = find_image(files, key)
        uses = stage_by_image[key]
        kind = asset_class(key, by_image[key], use.get(key, {}), src, key in aux, sky, key in implicit)
        if not src and kind not in {'data', 'sky'}:
            kind = 'unsupported_format'
        slots = list({r['material'] for r in uses if any(r[c] for c in ('bsp_draws', 'md3_refs', 'glm_refs', 'other_skin_refs'))})
        texture_rows.append(dict(texture=key, category=kind, color_file=location(src),
                                 all_formats=' | '.join(location(files[m]) for m in sorted(members)),
                                 normal=' | '.join(sorted({r['normal'] for r in uses})) or 'no_link',
                                 pom=' | '.join(sorted({r['pom'] for r in uses})) or 'no_link',
                                 material_count=len(slots), referenced_materials=' | '.join(sorted(slots)),
                                 **file_maps(files, key, {})))
    stage_rows.sort(key=lambda r: (-r['bsp_draws'], -(r['md3_refs']+r['glm_refs']), r['material'], r['stage'], r['texture']))
    used = [r for r in stage_rows if r['bsp_draws'] or r['md3_refs'] or r['glm_refs'] or r['other_skin_refs']]
    queue = [r for r in used if r['base_candidate'] and r['color_file'] and
             (r['normal'] in {'add_normal', 'optional_normal', 'check_binding'} or
              r['pom'] in {'add_height', 'review_height', 'review_layers', 'review_model', 'check_binding'} or
              r['explicit_missing'])]
    for file, table in [('materials.tsv', stage_rows), ('textures.tsv', texture_rows), ('queue.tsv', queue)]:
        csv_write(file, table)
    csv_write('references.tsv', [dict(domain=a, asset=b, surface=c, material=d, count=e, source=f)
                                 for a,b,c,d,e,f in refs])
    summary = dict(base=str(base), archives=archives, loose=loose, asset_counts=asset_counts,
                   model_or_bsp_errors=errors, image_files=len(img_files), image_paths=len(imgs),
                   shader_definitions=len(defs), overlapping_names=sum(len(d)>1 for d in defs.values()),
                   material_rows=len(stage_rows), referenced_materials=referenced_materials, referenced_rows=len(used),
                   categories=dict(Counter(r['category'] for r in texture_rows)),
                   normal=dict(Counter(r['normal'] for r in used)), pom=dict(Counter(r['pom'] for r in used)),
                   queue=len(queue), broken_explicit=[r for r in used if r['explicit_missing']],
                   unresolved=[r for r in used if r['texture'] and not r['color_file'] and r['base_candidate']])
    (OUTPUT/'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return queue, used, files


def sheet(rows, files, filename):
    columns, cell_w, cell_h = 6, 178, 137
    if not rows:
        return
    canvas = Image.new('RGB', (columns*cell_w, ((len(rows)+columns-1)//columns)*cell_h), '#191c20')
    draw = ImageDraw.Draw(canvas)
    for i, r in enumerate(rows):
        x, y = i % columns * cell_w, i // columns * cell_h
        file = find_image(files, r['texture'])
        if file:
            try:
                with Image.open(BytesIO(payload(file))) as base:
                    image = base.convert('RGBA')
                    image.thumbnail((cell_w-10, 100))
                    canvas.paste(image, (x+(cell_w-image.width)//2, y+2), image)
            except OSError:
                pass
        folder, leaf = r['texture'].rsplit('/', 1) if '/' in r['texture'] else ('', r['texture'])
        draw.text((x+4, y+104), f'{i+1:02} {leaf[:23]}', fill='white')
        draw.text((x+4, y+118), folder[-25:], fill='#b7cdd5')
    canvas.save(OUTPUT / filename, quality=91)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('base', type=Path)
    args = cli.parse_args()
    with ExitStack() as stack:
        queue, used, files = audit(args.base.resolve(), stack)
        for slug, select in {
            'bsp-height': lambda r: r['pom'] in {'add_height', 'review_height', 'review_layers'},
            'bsp-normal': lambda r: r['normal'] in {'add_normal', 'optional_normal'} and r['bsp_draws'],
            'model-normal': lambda r: r['normal'] == 'add_normal' and (r['md3_refs'] or r['glm_refs']),
            'model-height': lambda r: r['pom'] == 'review_model',
        }.items():
            unique = {r['texture']: r for r in reversed(queue) if select(r)}
            sheet(list(reversed(unique.values()))[:48], files, slug+'.jpg')
    print(f'{len(used)} referenced rows; {len(queue)} queued')
