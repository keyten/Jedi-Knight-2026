"""Audit local Jedi Academy stock and official input PBR packs, with review sheets."""
import argparse
from collections import Counter, defaultdict
from io import BytesIO
import json
from pathlib import Path
import re
import struct
import sys
from zipfile import ZipFile

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from rend2_pbr_inventory import parse_shader_file

EXTENSIONS = ('.png', '.tga', '.jpg', '.jpeg', '.dds')
SUFFIXES = ('_specgloss', '_rmo', '_orm')
EXPLICIT = {'specmap', 'specularmap', 'rmomap', 'rmosmap', 'moxrmap', 'mosrmap', 'ormmap', 'ormsmap'}
SCALARS = {'specularreflectance', 'specularexponent', 'gloss', 'roughness', 'specularscale'}
IMAGE_DIRECTIVES = {'map', 'clampmap', 'animmap', 'clampanimmap', 'oneshotanimmap', 'videomap'}
SURFACE_RGBGEN = {'lightingdiffuse', 'lightingdiffuseentity', 'vertex', 'exactvertex', 'vertexlit', 'exactvertexlit'}

def normalized(name):
    key = name.lower().replace('\\', '/').strip('"')
    for ext in EXTENSIONS:
        if key.endswith(ext):
            return key[:-len(ext)]
    return key

def open_archives(paths):
    return [ZipFile(path) for path in paths]

def members(archives):
    return {name.lower(): (z, name) for z in archives for name in z.namelist() if not name.endswith('/')}

def images(files):
    result = defaultdict(list)
    for name, entry in files.items():
        if name.endswith(EXTENSIONS):
            result[normalized(name)].append(entry)
    return result

def entry_name(entry):
    archive, name = entry
    return f'{Path(archive.filename).name}:{name}'

def read(entry):
    archive, name = entry
    return archive.read(name)

def comments(text):
    return re.sub(r'(?s)/\*.*?\*/|(?m://[^\n]*)', '', text)

def directives(block):
    rows = [line.lower().split() for line in block.splitlines() if line.strip()]
    return {row[0]: row[1:] for row in rows}

def definitions(files):
    result = defaultdict(list)
    script_paths = [name for name in files if name.startswith('shaders/') and name.endswith('.shader')]
    effective = [str(Path(name).with_suffix('.mtr')).replace('\\', '/') for name in script_paths]
    scripts = [(mtr, files[mtr]) if mtr in files else (shader, files[shader])
               for shader, mtr in zip(script_paths, effective)]
    for name, entry in scripts:
        for key, body in parse_shader_file(comments(read(entry).decode('latin1'))):
            stages = [directives(m[1]) for m in re.finditer(r'\{([^{}]*)\}', body)]
            root = directives(re.sub(r'\{[^{}]*\}', '', body))
            flags = re.findall(r'(?im)^\s*surfaceparm\s+(\w+)', body)
            result[key].append(dict(file=name, stages=stages, root=root, flags=[f.lower() for f in flags]))
    return result

def shader_uses(files):
    uses = defaultdict(set)
    for name, entry in files.items():
        refs = []
        if name.endswith('.bsp') and name.startswith('maps/'):
            raw = read(entry)
            if raw[:4] == b'RBSP':
                offset, size = struct.unpack_from('<ii', raw, 16)
                refs = [raw[i:i+64].split(b'\0', 1)[0].decode('latin1') for i in range(offset, offset+size, 72)]
        elif name.endswith('.skin'):
            refs = [line.split(',', 1)[1].strip() for line in comments(read(entry).decode('latin1')).splitlines() if ',' in line]
        elif name.endswith('.md3'):
            raw = read(entry)
            if raw[:4] == b'IDP3':
                surfaces, _, _, _, offset, _ = struct.unpack_from('<6i', raw, 84)
                for _ in range(surfaces):
                    _, _, count, _, _, _, shader_offset, _, _, end = struct.unpack_from('<10i', raw, offset+68)
                    refs.extend(raw[i:i+64].split(b'\0', 1)[0].decode('latin1')
                                for i in range(offset+shader_offset, offset+shader_offset+68*count, 68))
                    offset += end
        elif name.endswith('.glm'):
            raw = read(entry)
            if raw[:4] == b'2LGM':
                lods, count, offset = struct.unpack_from('<3i', raw, 148)
                if 164 <= lods <= len(raw) and 0 <= count <= (lods-164)//144:
                    for _ in range(count):
                        refs.append(raw[offset+68:offset+132].split(b'\0', 1)[0].decode('latin1'))
                        children = struct.unpack_from('<i', raw, offset+140)[0]
                        offset += 144 + 4*children
        for ref in refs:
            if ref:
                uses[normalized(ref)].add(name)
    return uses

def one(item, key):
    return (item.get(key) or [''])[0]

def texture_status(tex, installed, first, second=()):
    for suffix in SUFFIXES:
        if tex+suffix in installed:
            if tex+suffix in second:
                return 'second_pack'
            return 'first_pack' if tex+suffix in first else 'stock_companion'
    return 'missing'

def shader_kind(name, shader):
    root, stages, flags = shader['root'], shader['stages'], set(shader['flags'])
    mat = one(root, 'q3map_material') or one(root, 'material')
    label = name.rsplit('/', 1)[-1]
    if 'skyparms' in root or 'sky' in flags or name.startswith(('textures/skies/', 'textures/sky/')):
        return 'sky'
    if {'nodraw', 'skip', 'hint', 'areaportal', 'clusterportal', 'origin', 'trigger', 'playerclip', 'monsterclip', 'botclip'} & flags:
        return 'compiler_or_collision'
    if 'lava' in flags or re.search(r'(?:^|[/_])lava', name):
        return 'lava'
    if {'water', 'slime'} & flags or mat == 'water':
        return 'water_or_slime'
    if mat in {'glass', 'bpglass', 'shatterglass'} or 'refract' in root or (re.search(r'glass|window', label) and
        ('trans' in flags or any(one(s, 'blendfunc') in {'blend','gl_src_alpha'} for s in stages))):
        return 'glass'
    if 'fogparms' in root or 'fog' in flags:
        return 'fog'
    if name.startswith(('gfx/', 'effects/', 'ui/', 'menu/', 'fonts/', 'levelshots/', 'icons/', 'models/weapons2/saber/')):
        return 'fx_ui'
    if not stages:
        return 'no_color_stage'
    if name.startswith('textures/system/'):
        return 'compiler_or_collision'
    return 'surface_or_legacy_effect'

def stage_refs(stage):
    for keyword in IMAGE_DIRECTIVES:
        values = stage.get(keyword, [])
        if not values:
            continue
        paths = values[1:] if 'animmap' in keyword else values[:1]
        return [normalized(v) for v in paths if v and not v.startswith(('$', '*'))]
    return []

def shader_record(name, shader, installed, pbr, second, uses):
    root, stages = shader['root'], shader['stages']
    has_lightmap = any(one(s,'map').startswith('$lightmap') for s in stages)
    converted = any(one(s,'alphagen') == 'lightingspecular' for s in stages)
    blockers = []
    if converted:
        blockers.append('legacy_lightingSpecular')
    if 'deformvertexes' in root:
        blockers.append('deformVertexes')
    if any(one(s,'alphagen') == 'portal' for s in stages):
        blockers.append('portal_alpha')
    if any(one(s,'tcgen') not in ('', 'texture', 'base', 'lightmap', 'environment', 'vector') for s in stages):
        blockers.append('unsupported_tcGen')
    if any(one(s,'alphagen') == 'vertex' and 'blendfunc' in s for s in stages):
        blockers.append('vertex_alpha_multipass')
    rows = []
    for index, stage in enumerate(stages, 1):
        refs = stage_refs(stage)
        if not refs:
            continue
        detail = 'detail' in stage or 'surfacesprites' in stage or 'glow' in stage
        detail = detail or one(stage,'tcgen') == 'environment' or one(stage,'alphagen') == 'lightingspecular'
        role = 'overlay' if detail else 'lit_candidate' if has_lightmap or one(stage,'rgbgen') in SURFACE_RGBGEN else 'lighting_unverified'
        authored = [f'{key}:{one(stage,key)}' for key in sorted(EXPLICIT & stage.keys())]
        explicit_ok = any(one(stage,key).startswith('$') or normalized(one(stage,key)) in installed
                          for key in EXPLICIT & stage.keys())
        paths = {}
        for ref in refs:
            status = texture_status(ref, installed, pbr, second)
            if explicit_ok:
                status = 'explicit_map'
            elif authored:
                status = 'explicit_map_unresolved'
            elif status == 'missing' and SCALARS & stage.keys():
                status = 'scalar_only'
            if ref not in installed and status == 'missing':
                status = 'source_unresolved'
            paths[ref] = status
        rows.append(dict(stage=index, role=role, textures=paths, explicit=authored))
    kind = shader_kind(name, shader)
    relevant = [v for row in rows if row['role'] != 'overlay' for v in row['textures'].values()]
    if kind != 'surface_or_legacy_effect':
        status = kind
    elif not relevant:
        status = 'no_surface_texture'
    elif blockers:
        status = 'legacy_path_review'
    elif all(v in {'first_pack','second_pack','stock_companion','explicit_map'} for v in relevant):
        status = 'maps_present'
    elif any(v in {'first_pack','second_pack','stock_companion','explicit_map'} for v in relevant):
        status = 'partial'
    elif not any(row['role'] == 'lit_candidate' for row in rows):
        status = 'lighting_unverified'
    else:
        status = 'missing_maps'
    return dict(script=shader['file'], material=one(root,'q3map_material') or one(root,'material'),
                kind=kind, status=status, blockers=blockers, stages=rows, references=sorted(uses))

def load_image(inst, key):
    entry = sorted(inst[key], key=lambda e: (Path(e[0].filename).name, -EXTENSIONS.index(Path(e[1]).suffix.lower())))[-1]
    with Image.open(BytesIO(read(entry))) as im:
        return im.convert('RGBA')

def sheet(inst, keys, outfile):
    cols, size, gap = 6, 128, 14
    can = Image.new('RGB',(cols*(size+gap), ((len(keys)+cols-1)//cols)*(size+32)), (33,36,42))
    draw = ImageDraw.Draw(can)
    for i,key in enumerate(keys):
        x, y = i%cols*(size+gap), i//cols*(size+32)
        image = load_image(inst, key)
        image.thumbnail((size,size))
        can.paste(image, (x+(size-image.width)//2,y), image)
        label = key.rsplit('/',1)[-1]
        draw.text((x+4,y+size+2), f'{i+1:02} {label[:19]}', fill='white')
    can.save(outfile, quality=90)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('base', type=Path)
    ap.add_argument('out', type=Path)
    ap.add_argument('--supplement', type=Path)
    ap.add_argument('--no-sheets', action='store_true')
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    stock_files = members(open_archives([args.base/f'assets{i}.pk3' for i in range(4)]))
    pack_files = members(open_archives([args.base/f'assets8_pbr{i}.pk3' for i in range(1,4)]))
    stock, pbr = images(stock_files), images(pack_files)
    overlay = members(open_archives([args.supplement])) if args.supplement else {}
    combined = {**stock_files, **pack_files, **overlay}
    installed, second = images(combined), images(overlay)
    stock_shaders, shaders = definitions(stock_files), definitions(combined)
    mask_sources=set()
    if 'pbr_sources/manifest.json' in overlay:
        manifest=json.loads(read(overlay['pbr_sources/manifest.json']))
        mask_sources.update(manifest.get('coverage_repair',{}).get('legacy_specular_masks',{}).values())
        for texture,row in manifest['textures'].items():
            path=row.get('rmo_path')
            if path is None:
                continue
            alias=normalized(path)
            definition_stages=(stage for d in shaders.get(texture,()) for stage in d['stages'])
            if alias not in second or not any(
                texture in stage_refs(stage) and normalized(one(stage,'rmomap'))==alias
                for stage in definition_stages
            ):
                raise ValueError(f'Missing explicit companion stage for {texture}: {path}')
            second[texture+'_rmo']=installed[texture+'_rmo']=second[alias]
    uses = shader_uses(stock_files)
    records = {key: [shader_record(key, d, installed, pbr, second, uses.get(key, ())) for d in defs] for key, defs in sorted(shaders.items())}
    for key in sorted(stock_shaders.keys()-shaders.keys()):
        records[key] = [dict(script=d['file'], material='', kind='missing_definition', status='missing_definition',
                             blockers=[], stages=[], references=sorted(uses.get(key, ()))) for d in stock_shaders[key]]
    texture_refs = defaultdict(set)
    for key, defs in records.items():
        for d in defs:
            for s in d['stages']:
                for v in s['textures']:
                    texture_refs[v].add((key,s['role'],d['kind']))
    tex_records = {}
    for key, entries in sorted(stock.items()):
        matched = sorted(texture_refs[key])
        direct = sorted(uses.get(key, ()))
        status = texture_status(key, installed, pbr, second)
        typ = 'world_or_model_candidate' if key.startswith(('textures/', 'models/')) else 'other_image_namespace'
        if key in mask_sources or key.startswith(('textures/sky/', 'textures/skies/', 'textures/common/', 'textures/system/',
                           'textures/decals/', 'textures/flares/', 'models/weaphits/')) or (
                matched and all(m[2] != 'surface_or_legacy_effect' or m[1] == 'overlay' for m in matched) and not direct):
            typ = 'special_or_overlay'
        tex_records[key] = dict(status=status, scope=typ, files=[entry_name(e) for e in entries],
            existing_companions=[entry_name(e) for suffix in SUFFIXES for e in installed.get(key+suffix, ())],
            referenced_by=matched, direct_references=direct, replacement=key in pbr)
    implicit = {key: dict(status=texture_status(key,installed,pbr,second), references=sorted(uses[key]),
                          image_exists=key in installed)
                for key in sorted(uses.keys()-records.keys())}
    summary = dict(
        stock_images=len(stock), stock_script_files=len({d['file'] for defs in stock_shaders.values() for d in defs}),
        stock_shader_names=len(stock_shaders), stock_definitions=sum(map(len,stock_shaders.values())),
        first_pack_mtr=sorted(k for k in pack_files if k.endswith('.mtr')),
        effective_names=len(shaders), effective_definitions=sum(map(len,shaders.values())), duplicates=sum(len(ds)>1 for ds in shaders.values()),
        textures_by_scope={scope:dict(Counter(row['status'] for row in tex_records.values() if row['scope']==scope))
                           for scope in sorted({r['scope'] for r in tex_records.values()})},
        shader_definitions_by_status=dict(Counter(d['status'] for defs in records.values() for d in defs)),
        implicit_reference_status=dict(Counter(r['status'] if r['image_exists'] else 'source_unresolved' for r in implicit.values()))
    )
    (args.out/'coverage.json').write_text(json.dumps(dict(summary=summary,textures=tex_records, shaders=records,
        implicit_shader_references=implicit), ensure_ascii=False, indent=2),encoding='utf-8')
    (args.out/'uncovered-textures.txt').write_text('\n'.join(
        f'{key}\t{r["scope"]}\t{",".join(r["files"])}' for key,r in tex_records.items() if r['status']=='missing')+'\n',encoding='utf-8')
    (args.out/'uncovered-shaders.txt').write_text('\n'.join(
        [f'{key}\t{d["status"]}\t{d["script"]}\t'+','.join(f'{t}:{s}' for st in d['stages'] for t,s in st['textures'].items())
          for key,defs in records.items() for d in defs if d['status']!='maps_present']+
        [f'{key}\timplicit_{"missing_map" if d["image_exists"] else "unresolved_image"}\t'+','.join(d['references'])
          for key,d in implicit.items() if d['status']=='missing'])+'\n',encoding='utf-8')
    for folder in (() if args.no_sheets else ('textures/hoth/', 'textures/yavin/')):
        keys = [k for k,r in tex_records.items() if k.startswith(folder) and r['status']=='missing']
        slug = folder.split('/')[1]
        for j in range(0,len(keys),42):
            (args.out/f'{slug}-{j//42+1}.txt').write_text('\n'.join(keys[j:j+42])+'\n',encoding='utf-8')
            sheet(installed, keys[j:j+42], args.out/f'{slug}-{j//42+1}.jpg')
    print(json.dumps(summary,indent=2))

if __name__ == '__main__':
    main()
