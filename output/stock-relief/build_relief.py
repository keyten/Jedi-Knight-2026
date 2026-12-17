"""Build the missing stock Jedi Academy Rend2 relief maps and per-asset audit."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'pbr-overhaul-2'))
from audit import (definitions, images, members, normalized, one, read, shader_kind,
                   shader_uses, stage_refs, SURFACE_RGBGEN)
from repair_coverage import preserved, stage_edits
from rend2_pbr_inventory import classify


PACKAGE = 'assetsA_stock_relief.pk3'
LONG_TEXTURE = 'models/weapons2/blaster_pistol/blaster_pistol_inview_alpha'
LONG_NORMAL = 'textures/rend2_relief/pistol_inview_alpha_n.png'
LONG_SCRIPT = 'shaders/weapons.mtr'
SHALLOW_AFTER_REVIEW = {
    'textures/bespin/basic', 'textures/bespin/basic2',
    'textures/factory/outside_floor1', 'textures/factory/outside_rock1b',
    'textures/h_evil/basicrocknew', 'textures/h_evil/evil_basic2a',
    'textures/h_evil/newstonewall', 'textures/h_evil/newstonewall1',
    'textures/hoth/h_tile', 'textures/hoth/h_tile_02',
    'textures/korriban/k_basic', 'textures/korriban/k_basic2', 'textures/korriban/k_basic3',
    'textures/nar_hideout/floortile', 'textures/quicktrip/modern_qt_basestone',
    'textures/quicktrip/qt_basestone', 'textures/rift/blackrock2', 'textures/rift/blackrock2_gold',
    'textures/rift/carvedwall', 'textures/rift/stone_rimb',
    'textures/yavin/darkrock', 'textures/yavin/stone_tile2', 'textures/yavin/temple_stone2',
    'textures/yavin/temple_stonea',
}
REVIEWED_EFFECTS = {
    'models/map_objects/h_evil/p1a': 'animated',
    'models/map_objects/h_evil/rg1': 'animated',
    'models/weapons2/golan_arms/projectile': 'ui_fx',
    'models/weapons2/merr_sonn/projectile': 'ui_fx',
    'textures/korriban/rockdetail2': 'overlay',
    'textures/yavin/lshadow': 'overlay',
}
PROFILE_OVERRIDES = {'models/players/snowtrooper/snowtrooper_cape': 'cloth'}
OPACITY = {(), ('gl_one', 'gl_zero')}
MODULATE = {('filter',), ('gl_dst_color', 'gl_zero'), ('gl_zero', 'gl_src_color')}
NORMAL_KEYS = {'normalmap', 'normalheightmap', 'heightmap'}
PACKED_KEYS = {'specmap', 'specularmap', 'rmomap', 'rmosmap', 'moxrmap', 'mosrmap', 'ormmap', 'ormsmap'}
DATA_KEYS = NORMAL_KEYS | PACKED_KEYS | {'emissivemap', 'foliagetransmissionmap', 'flowmap',
                                        'roughnessmap', 'opacitymap', 'puddlemap', 'distortionmap'}
TOOL_FLAGS = {'nodraw', 'skip', 'hint', 'areaportal', 'clusterportal', 'origin', 'trigger',
              'playerclip', 'monsterclip', 'botclip', 'donotenter'}
STONE = re.compile(r'brick|cobble|flagstone|masonry|stone|rock|boulder|slate|cliff|crag|cavewall')
GROUND = re.compile(r'sand|dirt|gravel|snow|mud|terrain|ground|rubble|soil|grass')
TILE = re.compile(r'tile|paver|cobb|brick|ashlar|flagstone')
STRUCTURAL = re.compile(r'treadplate|diamondplate|rivet|ribbed|corrugat|carved|relief|ruintrim|stonecarv')
SMOOTH = re.compile(r'polish|smooth|marble|screen|monitor|display|holo|sign|label|button|indicator|laser|energy|envmap|lightbulb')
THIN = re.compile(r'grate|grating|chainlink|fence|wiremesh|leaf|leaves|foliage|fern|vine|webbing')
AUXILIARY = re.compile(r'(?:^|[_/-])(?:glow|flare|spec|sprite|icon|mask|overlay|decal|chrome|envmap)(?:[_/0-9.-]|$)|(?:glow|_spec|_emissive)[0-9]*$')
MODEL_FLAT = re.compile(r'(?:^|[_/-])(?:eyes?|teeth|mouth|caps?|icon|shadow|pupils?)(?:[_/0-9.-]|$)')
EXCLUSION = {
    'ui_fx': 'Интерфейс, спрайт или экранный эффект. У изображения нет освещаемой поверхности с собственным рельефом.',
    'sky': 'Небо и окружение. Смещение UV исказит направление взгляда и стыки skybox.',
    'fog': 'Туман задаётся объёмом рассеяния. У него нет поверхности для tangent-space normal или POM.',
    'liquid': 'Поверхность жидкости зависит от времени и оптики. Высота из цветового кадра нарушила бы движение и отражения.',
    'glass': 'Гладкое или преломляющее стекло. Цветовая маска характеризует прозрачность и загрязнение, из неё не следует геометрический рельеф.',
    'tools': 'Коллизия, служебная кисть, освещение или редакторская метка. Самостоятельной видимой поверхности нет.',
    'data': 'Технический вход другого шейдера. Его значения уже интерпретируются как параметры, маска или освещение.',
    'overlay': 'Свечение, отражение, декаль, detail или вспомогательная стадия. Самостоятельное смещение UV нарушило бы совмещение слоёв.',
    'animated': 'Цветовая анимация. Автоподстановка Rend2 привязывает одну карту нормалей к первой текстуре, поэтому рельеф всех кадров должен быть общим или синхронизированным отдельно.',
    'thin': 'Тонкая или вырезанная альфой поверхность. POM смещает образец цвета относительно контура, а внешний силуэт задаётся геометрией/альфой.',
    'smooth': 'Гладкая или печатная поверхность. Яркость задаёт краску, отражение или изображение и не определяет высоту.',
    'organ': 'Глаз, зубы, рот или срез модели. Форму передаёт сетка, а контраст атласа в основном относится к цвету или запечённому свету.',
    'model': 'Модельный UV-атлас. Слабые нормали допустимы, POM на швах и изогнутых деталях смещает рисунок относительно геометрии.',
    'pattern': 'Нет достаточных признаков глубоких швов или выпуклостей. Текстура пригодна для микрорельефа, значительную глубину по ней подтвердить нельзя.',
    'stages': 'Несколько цветовых слоёв, движущиеся UV или смешивание. Слои должны сохранять регистрацию с базой.',
    'flat': 'На видимых пикселях практически отсутствует локальная структура. Карта, выведенная из цвета, усилила бы артефакты и шум.',
    'legacy': 'Стадия требует отдельного пути Rend2 либо здесь не определяется освещаемое использование. Наличие sidecar само по себе не подключает нормаль.',
    'unresolved': 'Исходник или определение отсутствует в проверенном наборе. Невозможно проверить материал по имени ссылки.',
    'authored_stage': 'В стадии задана явная нормаль. Автоподстановка _nh сюда не применяется. Дополнительный POM потребовал бы изменить авторское определение.',
    'visual_shallow': 'При просмотре видны мелкое зерно, окраска или запечённый свет, а уверенных глубоких швов или сколов нет. Достаточно обычной нормали.',
    'visual_emissive': 'Светящаяся вставка и рамка находятся в одном атласе. Для них нужен отдельный профиль глубины. Карта из цвета выдвинула бы яркое свечение вместе с рамкой.',
}
SPECIAL = {'fx_ui': 'ui_fx', 'sky': 'sky', 'fog': 'fog', 'lava': 'liquid',
           'water_or_slime': 'liquid', 'glass': 'glass', 'compiler_or_collision': 'tools'}
PRIOR = {'character_icon': 'ui_fx', 'emission_or_overlay': 'overlay', 'decal_or_detail': 'overlay',
         'animated_fx': 'animated', 'glass': 'glass', 'shader_data_input': 'data',
         'emission_mask': 'data', 'engine_helper': 'tools', 'fx_ui': 'ui_fx',
         'environment_lookup': 'overlay', 'sky': 'sky', 'translucent_shading_review': 'overlay'}
EXTENSIONS = ('jpg', 'png', 'tga')
IMAGE_KEYS = ('map', 'clampmap', 'animmap', 'clampanimmap', 'oneshotanimmap', 'videomap')


def entry(files, stem, requested=''):
    extension = requested.lower().rsplit('.', 1)[-1]
    order = (extension,) + tuple(ext for ext in EXTENSIONS if ext != extension)
    return next((files[stem + '.' + ext] for ext in order if ext in EXTENSIONS
                 and stem + '.' + ext in files), None)


def label(source):
    return f'{Path(source[0].filename).name}:{source[1]}' if source else ''


def picture(source):
    with Image.open(BytesIO(read(source))) as image:
        return image.convert('RGBA')


def kind(name, definition):
    flags = set(definition['flags'])
    if flags & TOOL_FLAGS:
        return 'tools'
    if 'surfaceparm' in definition['root'] and flags & {'noimpact', 'nomarks'} and not definition['stages']:
        return 'tools'
    return SPECIAL.get(shader_kind(name, definition), '')


def stage_info(name, definition, index, stage):
    stages = definition['stages']
    refs = stage_refs(stage)
    directive = next((key for key in IMAGE_KEYS if key in stage), '')
    blend = tuple(stage.get('blendfunc', ()))
    rgb = one(stage, 'rgbgen')
    alpha = one(stage, 'alphagen')
    tcgen = one(stage, 'tcgen')
    alpha_test = 'alphafunc' in stage
    lightmap = any(one(other, 'map').startswith('$lightmap') or
                   one(other, 'tcgen').startswith('lightmap') for other in stages)
    special = kind(name, definition)
    mixed = bool(blend and blend not in OPACITY and blend not in MODULATE)
    if special:
        role = special
    elif 'animmap' in directive or directive == 'videomap':
        role = 'animated'
    elif ((index > 0 and blend in MODULATE)
          or {'glow', 'detail', 'surfacesprites'} & stage.keys() or (tcgen.startswith('environment')
            or alpha in {'portal', 'lightingspecular'} or blend in {('add',), ('gl_one', 'gl_one')})):
        role = 'overlay'
    elif lightmap or rgb in SURFACE_RGBGEN:
        role = 'surface'
    elif mixed or any(t in rgb for t in ('wave', 'entity')):
        role = 'overlay'
    else:
        role = 'legacy'
    blockers = []
    if 'deformvertexes' in definition['root']:
        blockers.append('deformVertexes')
    if any(one(other, 'alphagen') == 'portal' for other in stages):
        blockers.append('alphaGen portal')
    if any(one(other, 'alphagen') == 'lightingspecular' for other in stages):
        blockers.append('alphaGen lightingSpecular / r_autoPBRConvert')
    if mixed and index == 0:
        blockers.append('blend / fog color adjust possible')
    if tcgen and tcgen not in {'texture', 'base', 'vector', 'environment', 'environmentmapped'} and not tcgen.startswith('lightmap'):
        blockers.append('tcGen')
    overlay = any(('glow' in other or len(stage_refs(other)) > 0)
                  for other in stages if other is not stage)
    explicit = {key: one(stage, key) for key in sorted(stage.keys() & DATA_KEYS)}
    return dict(index=index+1, role=role, refs=refs, explicit=explicit, blockers=blockers,
                material=one(definition['root'], 'q3map_material') or one(definition['root'], 'material'),
                cutout=alpha_test or 'q3map_alphashadow' in definition['root'],
                layer=overlay or mixed or bool(stage.get('tcmod')) or tcgen not in ('', 'texture', 'base'),
                clamp=directive == 'clampmap', requested=one(stage, directive),
                packed_scalar=bool(stage.keys() & {'specularreflectance', 'specularexponent',
                                                   'gloss', 'roughness', 'specularscale'}))


def category(key, use, direct, auxiliary, previous):
    leaf = key.rsplit('/', 1)[-1]
    if key in REVIEWED_EFFECTS:
        return REVIEWED_EFFECTS[key]
    surface = any(u['role'] == 'surface' for u in use) or direct
    if key.startswith(('textures/skies/', 'textures/sky/', 'env/')):
        return 'sky'
    if key.startswith(('textures/system/', 'textures/editor/', 'textures/caulk/', 'maps/', 'lightmaps/')):
        return 'tools'
    if key.startswith(('textures/decals/', 'textures/flares/')):
        return 'overlay'
    if not key.startswith(('textures/', 'models/')) and not surface:
        return 'ui_fx'
    if key.startswith(('models/weaphits/', 'models/effects/', 'models/players/_humanoid/')) and not surface:
        return 'ui_fx'
    roles = {u['role'] for u in use}
    if not surface:
        if auxiliary and 'legacy' not in roles:
            return 'data'
        if key in previous and previous[key].get('reason') in PRIOR:
            return PRIOR[previous[key]['reason']]
        for role in ('animated', 'glass', 'liquid', 'fog', 'tools', 'sky', 'ui_fx', 'overlay'):
            if roles and roles <= {'glass', 'liquid', 'fog', 'tools', 'sky', 'ui_fx', 'overlay', 'animated'} and role in roles:
                return role
        if AUXILIARY.search(leaf) or re.search(r'^icon|^portrait|^hud|^levelshot', leaf):
            return 'overlay'
    if key.startswith('textures/common/') and not surface and not roles & {'surface', 'legacy'}:
        return 'tools'
    if key.startswith('models/') and MODEL_FLAT.search(leaf):
        return 'organ'
    if SMOOTH.search(leaf):
        return 'smooth'
    return ''


def profile(key, use, previous_profiles):
    leaf = key.rsplit('/', 1)[-1]
    if key in PROFILE_OVERRIDES:
        return PROFILE_OVERRIDES[key]
    materials = {u['material'] for u in use}
    recipes = ' '.join(previous_profiles)
    if TILE.search(leaf) or materials & {'marble', 'tiles'}:
        return 'masonry'
    if STONE.search(leaf) or materials & {'rock', 'concrete'}:
        return 'stone'
    if GROUND.search(leaf) or materials & {'dirt', 'sand', 'gravel', 'snow', 'mud', 'shortgrass', 'longgrass'}:
        return 'ground'
    if STRUCTURAL.search(leaf):
        return 'machined'
    if 'wood' in leaf or materials & {'solidwood', 'hollowwood'} or 'wood' in recipes:
        return 'wood'
    model_type, _ = classify(key, key)
    if model_type in {'skin', 'cloth', 'hair', 'leather', 'plastic'}:
        return model_type
    if 'fabric' in recipes or materials & {'fabric', 'carpet', 'canvas'}:
        return 'cloth'
    if 'metal' in recipes or model_type == 'metal' or materials & {'solidmetal', 'hollowmetal'}:
        return 'metal'
    if THIN.search(leaf):
        return 'thin'
    return 'generic'


def pom_reason(key, use, profile_name, cutout, alpha):
    if cutout or alpha or THIN.search(key.rsplit('/', 1)[-1]):
        return 'thin'
    if key.startswith('models/'):
        return 'model'
    if any(u['layer'] or u['clamp'] or u['role'] in {'animated', 'glass', 'liquid'}
           for u in use if u['role'] != 'overlay'):
        return 'stages'
    if profile_name not in {'masonry', 'stone', 'machined'}:
        return 'pattern'
    if not any(u['role'] == 'surface' and not u['blockers'] for u in use) and use:
        return 'legacy'
    return ''


def blur(field, radius, wrap):
    if not wrap:
        return np.asarray(field.filter(ImageFilter.GaussianBlur(radius)), dtype=np.float32) / 255
    a = np.asarray(field)
    margin = max(1, int(radius * 4 + 1))
    extended = Image.fromarray(np.pad(a, margin, mode='wrap'))
    blurred = extended.filter(ImageFilter.GaussianBlur(radius))
    return np.asarray(blurred.crop((margin, margin, margin + field.width, margin + field.height)),
                      dtype=np.float32) / 255


def derivative(height, axis, wrap):
    if wrap:
        return (np.roll(height, -1, axis=axis) - np.roll(height, 1, axis=axis)) * .5
    return np.gradient(height, axis=axis)


def normalized_height(height, contrast, limits=(.02, .98)):
    low, high = np.quantile(height, limits)
    span = max(float(high - low), .016)
    return np.clip((height - (low + high) / 2) / span * contrast + .5, .04, .96)


def from_normals(rgb):
    # Project the tangent slopes onto a periodic, integrable height field.
    # The RGB stored in the authored map is carried through byte-for-byte.
    v = rgb.astype(np.float32) / 127.5 - 1
    z = v[:, :, 2].clip(.36)
    sx, sy = -v[:, :, 0] / z, -v[:, :, 1] / z
    fy = np.sin(2 * np.pi * np.fft.fftfreq(z.shape[0]))[:, None]
    fx = np.sin(2 * np.pi * np.fft.rfftfreq(z.shape[1]))[None, :]
    denom = fx**2 + fy**2
    projected = -1j * (fx * np.fft.rfft2(sx) + fy * np.fft.rfft2(sy)) / np.maximum(denom, 1e-7)
    return np.fft.irfft2(projected, s=z.shape)


MATERIAL_PARAMS = {
    'masonry': (.82, .76), 'stone': (.74, .63), 'ground': (.63, .47), 'machined': (.73, .58),
    'metal': (.43, .46), 'wood': (.62, .54), 'cloth': (.39, .27), 'leather': (.46, .32),
    'skin': (.34, .23), 'hair': (.32, .25), 'plastic': (.35, .26), 'thin': (.37, .27), 'generic': (.48, .35),
}


def synthesize(source, profile_name, wrap, alpha, pom, authored_rgb):
    if authored_rgb is not None:
        field = from_normals(authored_rgb)
        if np.quantile(field, .98) - np.quantile(field, .02) < .34:
            return None, 'flat'
        height = normalized_height(field, .72)
        return Image.fromarray(np.dstack((authored_rgb, np.rint(height * 255).astype('uint8')))), 'integrated_authored_normal'
    source.thumbnail((512, 512), Image.Resampling.LANCZOS)
    width, height = source.size
    if min(width, height) < 4:
        return None, 'flat'
    color = np.asarray(source.convert('RGB'), dtype=np.float32) / 255
    coverage = np.asarray(source.getchannel('A'), dtype=np.float32) / 255 if alpha else np.ones((height, width), dtype=np.float32)
    if (coverage > .6).sum() < 10:
        return None, 'flat'
    # Bright chromatic paint contributes less than neutral intensity structure.
    luminance = np.log2(.13 + .27*color[:, :, 0] + .62*color[:, :, 1] + .11*color[:, :, 2])
    chroma = color.max(axis=2) - color.min(axis=2)
    luminance -= .23 * chroma
    low, high = np.quantile(luminance[coverage > .6], (.005, .995))
    if high - low < .045:
        return None, 'flat'
    luminance = ((luminance - low) / max(high - low, .30)).clip(0, 1)
    if alpha:
        luminance = coverage * luminance + (1-coverage) * np.median(luminance[coverage > .6])
    field = Image.fromarray(np.rint(luminance * 255).astype('uint8'))
    local = blur(field, .68, wrap)
    medium = blur(field, max(1.3, min(width, height) / 72), wrap)
    broad = blur(field, max(4., min(width, height) / 15), wrap)
    relief, strength = MATERIAL_PARAMS[profile_name]
    # Remove broad illumination, retain mortar/creases, and limit compression noise.
    detail = (.68*(local - medium) + .90*(medium - broad))
    if profile_name == 'masonry':
        detail += .40 * np.minimum(medium - broad, 0)
    if profile_name in {'skin', 'cloth', 'hair', 'plastic', 'metal'}:
        detail = .94*(local - medium) + .34*(medium - broad)
    if np.quantile(detail[coverage > .6], .98) - np.quantile(detail[coverage > .6], .02) < .014:
        return None, 'flat'
    depth = normalized_height(detail, relief)
    if alpha:
        wrap = False
    dx = -derivative(depth, 1, wrap) * strength * 4.4
    dy = -derivative(depth, 0, wrap) * strength * 4.4
    if alpha:
        # Keep RGB in transparent texels flat and attenuate normal across the alpha edge.
        fade = coverage * blur(source.getchannel('A'), 1.1, False)
        dx *= fade
        dy *= fade
    length = np.sqrt(1.0 + dx*dx + dy*dy)
    rgb = np.rint(np.stack((dx/length, dy/length, 1/length), axis=2)*127 + 128).clip(0, 255).astype('uint8')
    if pom:
        # The ray march should follow the larger structural features. RGB also carries
        # microtexture, which is too fine to reliably sample as ray-marched height.
        field = .30*(local - medium) + 1.10*(medium - broad)
        if profile_name == 'masonry':
            field += .35 * np.minimum(medium - broad, 0)
        displacement = normalized_height(field, relief)
        rgb = np.dstack((rgb, np.rint(displacement * 255).astype('uint8')))
    return Image.fromarray(rgb), 'local_relief_' + profile_name


def png(image):
    buffer = BytesIO()
    image.save(buffer, format='PNG', compress_level=4)
    return buffer.getvalue()


def pack_member(archive, member, payload, compression=ZIP_STORED):
    item = ZipInfo(member, date_time=(2026, 12, 10, 0, 0, 0))
    item.compress_type = compression
    archive.writestr(item, payload)


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def pistol_shader(source):
    original = read(source).decode('latin1')
    def edit(body):
        pattern = r'(?im)^([ \t]*)(?:map|clampMap)[ \t]+' + re.escape(LONG_TEXTURE) + r'\s*$'
        revised, count = re.subn(pattern, lambda match:
            match[0].rstrip() + '\n' + match[1] + 'normalMap ' + LONG_NORMAL, body)
        if count != 1:
            raise ValueError('Expected one color stage in the long-path pistol material')
        return revised
    revised = stage_edits(original, LONG_TEXTURE, edit)
    preserved(original, revised, {LONG_TEXTURE})
    return revised.encode('latin1')


def write_reports(out, summary, textures, shaders):
    dump(out/'coverage.json', dict(summary=summary, textures=textures, shaders=shaders))
    with (out/'exclusions.tsv').open('w', encoding='utf-8-sig', newline='\n') as stream:
        print('Объект\tИмя\tКарта\tКод\tОбоснование', file=stream)
        for name, row in textures.items():
            for feature in ('normal', 'pom'):
                reason = row.get(feature + '_reason')
                if reason:
                    print(f'Текстура\t{name}\t{feature}\t{reason}\t{EXCLUSION[reason]}', file=stream)
        for name, rows in shaders.items():
            for row in rows:
                reason = row.get('reason')
                if reason:
                    print(f'Шейдер\t{name} [{row["source"]}]\tстадия\t{reason}\t{EXCLUSION[reason]}', file=stream)
                for stage in row['stages']:
                    if stage['role'] != 'surface' or stage['blockers'] or stage['unresolved_refs']:
                        code = ('unresolved' if stage['unresolved_refs'] else
                                'legacy' if stage['blockers'] else stage['role'])
                        detail = EXCLUSION[code]
                        if stage['blockers']:
                            detail += ' Признаки в определении: ' + ', '.join(stage['blockers']) + '.'
                        for ref in stage['refs']:
                            print(f'Стадия\t{name} #{stage["index"]} → {ref}\tпривязка\t{code}\t{detail}', file=stream)
    dump(out/'summary.json', summary)


def build(base, out, supplement, stock_base, plan_only):
    out.mkdir(parents=True, exist_ok=True)
    paths = sorted(base.glob('*.pk3'), key=lambda p:p.name.lower())
    if supplement:
        paths = [p for p in paths if p.name.lower() != supplement.name.lower()] + [supplement]
        paths.sort(key=lambda p:p.name.lower())
    paths = [p for p in paths if p.name.lower() != PACKAGE.lower()]
    stock_paths = [(stock_base or base)/f'assets{i}.pk3' for i in range(4)]
    with ExitStack() as stack:
        open_pk3 = lambda p: stack.enter_context(ZipFile(p))
        stock = members([open_pk3(p) for p in stock_paths])
        archives = [open_pk3(p) for p in paths]
        files = members(archives)
        loose = sorted(p.relative_to(base).as_posix() for kind_dir in ('textures', 'models', 'shaders')
                       for p in (base/kind_dir).rglob('*') if p.is_file())
        if loose:
            print('Loose files in base require separate load-order review:', len(loose), flush=True)
        previous = {}
        recipes = {}
        if 'pbr_sources/manifest.json' in files:
            manifest = json.loads(read(files['pbr_sources/manifest.json']))
            previous = manifest.get('exceptions', {})
            recipes = manifest.get('textures', {})
        stock_images = images(stock)
        stock_defs = definitions(stock)
        effective_defs = definitions(files)
        stock_refs = shader_uses(stock)
        referenced = defaultdict(list)
        sky_images = set()
        auxiliary = set()
        shader_rows = defaultdict(list)
        for key, defs in effective_defs.items():
            for definition in defs:
                source = label(files[definition['file']])
                stages = [stage_info(key, definition, i, stage) for i, stage in enumerate(definition['stages'])]
                sky = definition['root'].get('skyparms', [])
                for stem in (sky[:1] + sky[2:3]):
                    if stem not in {'-', 'full'}:
                        sky_images.update(normalized(stem) + '_' + face for face in ('rt', 'lf', 'ft', 'bk', 'up', 'dn'))
                for stage in stages:
                    auxiliary.update(normalized(path) for path in stage['explicit'].values())
                    for ref in stage['refs']:
                        referenced[ref].append(dict(shader=key, source=source, **stage))
                decl = [s for s in stages if s['refs']]
                if key in stock_defs or key in stock_refs:
                    row = dict(source=source, stages=decl, referenced_by=sorted(stock_refs[key]))
                    if not any(s['role'] == 'surface' for s in decl):
                        row['reason'] = kind(key, definition) or (
                            'legacy' if any(s['role'] == 'legacy' for s in decl) else 'overlay' if decl else 'tools')
                    shader_rows[key].append(row)
        for key in sorted(stock_defs.keys() - effective_defs.keys()):
            for decl in stock_defs[key]:
                shader_rows[key].append(dict(source=label(stock[decl['file']]), stages=[], reason='unresolved'))
        implicit = stock_refs.keys() - effective_defs.keys()
        textures = {}
        generated = {}
        counts = Counter()
        work = out/(PACKAGE + '.building')
        archive = stack.enter_context(ZipFile(work, 'w')) if not plan_only else None
        for key in sorted(stock_images.keys()):
            use = referenced[key]
            direct = key in implicit
            diffuse = entry(files, key) or entry(stock, key)
            requested = {s['requested'] for s in use if s['role'] == 'surface'}
            variants = {label(entry(files, key, name)) for name in requested} - {''}
            if len(variants) == 1:
                diffuse = next((entry(files, key, name) for name in sorted(requested) if entry(files, key, name)), diffuse)
            old_n = entry(files, key + '_n')
            old_nh = entry(files, key + '_nh')
            old_pbr = next((x for suffix in ('_specgloss', '_rmo', '_orm')
                            for x in [entry(files, key + suffix)] if x), None)
            explicit = {channel: sorted({label(entry(files, normalized(path), path))
                        for u in use if u['role'] in {'surface', 'legacy'}
                        for k, path in u['explicit'].items() if k in keys} - {''})
                        for channel, keys in [('normal', NORMAL_KEYS), ('packed', PACKED_KEYS)]}
            row = dict(source=label(diffuse), stock=[label(s) for s in stock_images[key]],
                       usages=len(use), direct_references=sorted(stock_refs[key]) if direct else [],
                       packed=label(old_pbr), explicit={k:v for k,v in explicit.items() if v})
            why = 'sky' if key in sky_images else category(key, use, direct, key in auxiliary, previous)
            if why or not diffuse:
                why = why or 'unresolved'
                row.update(normal=label(old_nh or old_n) or 'excluded', normal_reason=why,
                           pom=label(old_nh) or 'excluded', pom_reason=why)
            else:
                src = picture(diffuse)
                alpha = src.getchannel('A').getextrema()[0] < 240
                cutout = any(u['cutout'] for u in use)
                subset = [u for u in use if u['role'] == 'surface']
                authored = bool(subset) and not direct and all(
                    any(k in NORMAL_KEYS and entry(files, normalized(path), path)
                        for k,path in u['explicit'].items()) for u in subset)
                authored_height = authored and all(any(k in {'heightmap','normalheightmap'}
                    and entry(files, normalized(path), path) for k,path in u['explicit'].items()) for u in subset)
                recipe = profile(key, use, recipes.get(key, {}).get('profiles', ()))
                no_pom = pom_reason(key, use, recipe, cutout, alpha)
                if key in SHALLOW_AFTER_REVIEW:
                    no_pom = 'visual_emissive' if key == 'textures/yavin/stone_tile2' else 'visual_shallow'
                if len(variants) > 1:
                    no_pom = 'stages'
                if authored and not authored_height:
                    no_pom = no_pom or 'authored_stage'
                row.update(profile=recipe, alpha=alpha, lightall_candidates=sum(not u['blockers'] for u in subset),
                           normal=label(old_nh or old_n) or ('explicit' if authored else 'pending'),
                           pom=label(old_nh) or ('explicit' if authored_height else 'pending'))
                if key in {'textures/common/lav1'}:
                    no_pom = 'liquid'
                if row['pom'] == 'pending' and no_pom:
                    row.update(pom='excluded', pom_reason=no_pom)
                create_pom = row['pom'] == 'pending'
                if row['normal'] == 'pending' or create_pom:
                    authored_rgb = None
                    if create_pom and old_n:
                        authored_rgb = np.asarray(picture(old_n).convert('RGB'))
                    result, method = synthesize(src, recipe, not (alpha or cutout or any(u['clamp'] for u in use)),
                                                alpha, create_pom, authored_rgb)
                    if result is None:
                        if row['normal'] == 'pending':
                            row.update(normal='excluded', normal_reason='flat')
                        if create_pom:
                            row.update(pom='excluded', pom_reason='flat')
                    else:
                        path = LONG_NORMAL if key == LONG_TEXTURE else key + ('_nh.png' if create_pom else '_n.png')
                        assert len(path) < 64, path
                        if archive:
                            payload = png(result)
                            pack_member(archive, path, payload)
                        generated[path] = (key, result.size, result.mode)
                        row.update(normal=path, method=method)
                        if key == LONG_TEXTURE:
                            row['explicit_normal_script'] = LONG_SCRIPT
                        if create_pom:
                            row['pom'] = path
                            if not old_n:
                                # Eager r_genNormalMaps looks for _n before the lightall
                                # stage is assembled. Prevent a redundant generated map
                                # and avoid its baked-light brightening of the albedo.
                                fallback = key + '_n.png'
                                normal = result.convert('RGB')
                                if archive:
                                    pack_member(archive, fallback, png(normal))
                                generated[fallback] = (key, normal.size, normal.mode)
                                row['eager_normal_fallback'] = fallback
                if (not row['packed'] and not explicit['packed'] and (subset or direct)
                        and not any(u['packed_scalar'] for u in subset)
                        and recipe in {'masonry', 'stone', 'ground', 'wood', 'cloth', 'plastic', 'skin', 'leather'}):
                    roughness = {'masonry': .78, 'stone': .82, 'ground': .89, 'wood': .72,
                                 'cloth': .86, 'plastic': .54, 'skin': .58, 'leather': .68}[recipe]
                    path = key + '_rmo.png'
                    if len(key + '_rmo_ORMS') < 64:
                        rmo = Image.new('RGB', (8, 8), (round(roughness*255), 0, 255))
                        if archive:
                            pack_member(archive, path, png(rmo))
                        generated[path] = (key, rmo.size, rmo.mode)
                        row['packed'] = path
                        row['packed_method'] = 'dielectric_profile_neutral_ao'
            textures[key] = row
            counts['normal_' + ('generated' if row['normal'] in generated else 'excluded' if row['normal'] == 'excluded' else 'existing')] += 1
            counts['pom_' + ('generated' if row['pom'] in generated else 'excluded' if row['pom'] == 'excluded' else 'existing')] += 1
            if len(textures) % 1000 == 0:
                print('Textures', len(textures), dict(counts), flush=True)
        for key in sorted(implicit):
            row = dict(source='неявная регистрация', stages=[], referenced_by=sorted(stock_refs[key]))
            if key.startswith(('*', '$', '[')) or key in ('<off>', 'nodraw', 'noshader', 'null', 'none'):
                row['reason'] = 'tools'
            elif key not in textures:
                row['reason'] = 'unresolved'
            shader_rows[key].append(row)
        for key, rows in shader_rows.items():
            for row in rows:
                if not row['stages'] and key in textures:
                    texture = textures[key]
                    row['implicit_maps'] = {k:texture[k] for k in ('normal','pom','packed')}
                    if not row.get('reason') and texture.get('normal_reason'):
                        row['reason'] = texture['normal_reason']
                for stage in row['stages']:
                    stage['maps'] = {ref: {k:textures[ref][k] for k in ('normal','pom','packed')}
                                     if ref in textures else dict(normal=label(entry(files, ref+'_nh') or entry(files, ref+'_n')),
                                                                  pom=label(entry(files, ref+'_nh')),
                                                                  packed=label(entry(files, ref+'_rmo')))
                                     for ref in stage['refs']}
                    stage['unresolved_refs'] = [ref for ref in stage['refs']
                                                if not entry(files, ref) and ref not in files
                                                and ref + '.roq' not in files]
                    stage['explicit_sources'] = {k: label(entry(files, normalized(v), v))
                                                 for k,v in stage['explicit'].items()}
                    if LONG_NORMAL in generated and key == LONG_TEXTURE and LONG_TEXTURE in stage['refs']:
                        stage['explicit_sources']['normalmap'] = PACKAGE + ':' + LONG_NORMAL
        scripts = {LONG_SCRIPT: pistol_shader(files.get(LONG_SCRIPT) or files['shaders/weapons.shader'])} if LONG_NORMAL in generated else {}
        summary = dict(archives=[dict(name=p.name, bytes=p.stat().st_size) for p in paths],
                       stock_textures=len(textures), stock_shader_names=len(stock_defs),
                       audit_shader_names=len(shader_rows), audit_shader_rows=sum(map(len, shader_rows.values())),
                       loose_files=loose, decisions=dict(counts), generated_members=len(generated),
                       generated_rmo=sum(n.endswith('_rmo.png') for n in generated), shader_overrides=sorted(scripts),
                       normal_reasons=dict(Counter(r['normal_reason'] for r in textures.values() if 'normal_reason' in r)),
                       pom_reasons=dict(Counter(r['pom_reason'] for r in textures.values() if 'pom_reason' in r)))
        if archive:
            for name in generated:
                if name in files:
                    raise RuntimeError('Unexpected PK3 file replacement: ' + name)
            for name, body in scripts.items():
                pack_member(archive, name, body, ZIP_DEFLATED)
            pack_member(archive, 'stock_relief/manifest.json',
                        json.dumps(dict(summary=summary, generated=generated), ensure_ascii=False).encode('utf-8'),
                        ZIP_DEFLATED)
            archive.close()
            with ZipFile(work) as check:
                if check.testzip() is not None or set(check.namelist()) != set(generated) | set(scripts) | {'stock_relief/manifest.json'}:
                    raise RuntimeError('PK3 integrity check failed')
                for path, (_, size, mode) in generated.items():
                    with Image.open(BytesIO(check.read(path))) as image:
                        if image.size != size or image.mode != mode:
                            raise RuntimeError('Invalid PNG layout: ' + path)
                        image.verify()
            work.replace(out/PACKAGE)
        write_reports(out, summary, textures, dict(sorted(shader_rows.items())))
    print(json.dumps(summary, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('base', type=Path, help='Rend2 base directory')
    cli.add_argument('out', type=Path)
    cli.add_argument('--supplement', type=Path, help='Add assets9 if it is outside base')
    cli.add_argument('--stock-base', type=Path, help='Separate stock input directory if needed')
    cli.add_argument('--plan-only', action='store_true', help='Compute audit without writing a PK3')
    args = cli.parse_args()
    build(args.base, args.out, args.supplement, args.stock_base, args.plan_only)
