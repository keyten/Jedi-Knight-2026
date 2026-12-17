"""Build the remaining stock Jedi Academy character materials for Rend2."""
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
import json
import re
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from PIL import Image, ImageDraw, ImageFilter, ImageChops

from inventory import (
    ROOT, DEST, base, base_z, stock_z, files, stock_files, im, refs, variants, defs,
    normalized, read, shaders, texture, pbr,
    definitions, members, groups, one,
)

PACK = 'zzzzz_stock_character_materials.pk3'
EXISTING_SSS = ROOT / 'tools/skinsss/zz_skinsss_test.pk3'
IMPLICIT = 'shaders/stock_character_materials.shader'
GENERATED = 'models/char_materials'

# These legacy stages keep their authored effects. They need a model-lit
# color stage for Rend2 to bind the pre-existing PBR maps.
MODEL_LIGHTING = {
    'models/players/protocol/' + name
    for name in ('imp_arm_torso', 'imp_hand', 'imp_head', 'imp_leg')
} | {'models/players/stormpilot/helmet'}

OUTSIDE_NPC = {'lambdashuttle','rocks','ships','swoop','tie_bomber','tie_fighter','x-wing','z-95'}
STOCK_PLACEHOLDERS = {'[nomaterial]', 'models/players/jedi_hm/robes01_hands'}
VISOR = 'models/players/saboteur/saboteur_face_plate'
CAP = 'models/players/stormtrooper/caps'
FX_REFS = {'gfx/misc/ion_shield'}
CUT = 'textures/common/caps'
PANEL = 'textures/kejim/switch_brokena'
PBR_ROUGHNESS = {CUT: .72, PANEL: .53}

def png(image):
    buffer = BytesIO()
    image.save(buffer, format='PNG', optimize=True)
    return buffer.getvalue()

def mask_image(img, polygons, omit_alpha):
    size = img.size
    shapes = [s.strip() for s in polygons.split(';') if s.strip()]
    includes = any(s[0] == '+' for s in shapes)
    mask = Image.new('L', size, 0 if includes else 255)
    draw = ImageDraw.Draw(mask)
    for op in ('+', '-'):
        for shape in shapes:
            if shape[0] != op:
                continue
            vertices = [tuple(float(v) for v in p.split(',')) for p in shape[1:].split()]
            draw.polygon([(round(x * (size[0] - 1) / 100), round(y * (size[1] - 1) / 100))
                          for x, y in vertices], fill=255 if op == '+' else 0)
    # Feather within 1.5 stock texels. Keep the interior and excluded UV islands exact.
    mask = mask.filter(ImageFilter.GaussianBlur(min(1.5, max(size) / 380)))
    if omit_alpha:
        # The later untinted pass contains the paint, jewelry or hardware.
        # Exclude its filtered edges too, so the diffusion cannot show through it.
        alpha = img.getchannel('A').filter(ImageFilter.MaxFilter(3))
        mask = ImageChops.multiply(mask, alpha.point([255 if a < 8 else 0 for a in range(256)]))
    return mask

def edited_stage(old, finish, lines):
    indent = re.search(r'(?:^|\n)([ \t]*)\{\s*$', old[:finish]).group(1)
    block = ''.join(indent + '\t' + line + '\n' for line in lines)
    return block

def write_zip(path, payload):
    with ZipFile(path, 'w') as zipfile:
        for name, data in sorted(payload.items()):
            assert '\\' not in name and len(name) < 64
            info = ZipInfo(name, (2026, 12, 12, 0, 0, 0))
            zipfile.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=8)
    with ZipFile(path) as zipfile:
        assert zipfile.testzip() is None
        assert len(zipfile.namelist()) == len(set(zipfile.namelist()))

def lit_overlays(ref, index):
    if index < 0:
        return []
    return [d for _, _, d in defs[ref][1][2][index+1:]
            if one(d, 'rgbgen') in ('lightingdiffuse', 'lightingdiffuseentity')
            and one(d, 'blendfunc') in ('gl_src_alpha', 'blend')]

def main():
    plans = json.loads((DEST / 'mask-recipes.json').read_text())
    covered_by_test = set()
    with ZipFile(EXISTING_SSS) as old:
        script = old.read('shaders/zz_skinsss_test.shader').decode('ascii')
        for name, (_, _, stages) in shaders(script):
            for _, _, stage in stages:
                if 'skinmask' in stage:
                    assert one(stage,'skinmask')+'.png' in old.namelist()
                    covered_by_test.add(name)
    assert not covered_by_test & plans.keys()

    package, changes, added, sss = {}, defaultdict(dict), {}, []
    masks, covered_by_overlay = {}, []
    def map_for(key, recipe, omit_alpha):
        uv = recipe.get('uv') or plans.get(recipe.get('same_uv_as'), {}).get('uv')
        if not uv and not omit_alpha:
            return ''
        image = texture(key)
        # The generator doesn't copy diffuse pixels into the mask.
        recipe_key = (uv or '', image.size, key if omit_alpha else '')
        if recipe_key not in masks:
            mask = mask_image(image, uv or '', omit_alpha)
            extrema = mask.getextrema()
            if omit_alpha and sum(mask.histogram()[32:]) < image.width * image.height / 200:
                # Tiny edge islands show up where UV padding meets an
                # opaque top layer. Skip them instead of calling that skin.
                masks[recipe_key] = None
                return None
            assert extrema[0] == 0 and extrema[1] > 32, f'mask {key}: {extrema}'
            path = GENERATED + '/s_' + sha256(mask.tobytes()).hexdigest()[:14] + '.png'
            package[path] = png(mask.convert('RGB'))
            masks[recipe_key] = path
        return masks[recipe_key]

    def modify(ref, index, lines):
        assert ref not in covered_by_test
        if ref not in defs:
            assert ref in im and index == -1
            original = added.setdefault(ref, ['map ' + ref, 'rgbGen lightingDiffuse'])
            original.extend(lines)
            return
        path, (_, _, stages) = defs[ref]
        left, right, d = stages[index]
        assert not any(line.split()[0].lower() in d for line in lines), (ref, index, lines)
        changes[path].setdefault((left, right), []).extend(lines)

    for key, recipe in sorted(plans.items()):
        refs_to_edit = [(ref,i) for ref,i,layer in sorted(variants[key]) if layer == 'base']
        if 'only_alias_suffix' in recipe:
            refs_to_edit = [(ref,i) for ref,i in refs_to_edit if ref.endswith(recipe['only_alias_suffix'])]
        strength = recipe['scatter']
        by_ref = {}
        for ref, index in refs_to_edit:
            # A later alpha layer already receives zero SSS. Put the mask on
            # just the underlying opaque model-lit color.
            if index < 0 or one(defs[ref][1][2][index][2], 'blendfunc') in ('', 'gl_one'):
                by_ref.setdefault(ref,index)
        assert by_ref, key
        for ref,index in sorted(by_ref.items()):
            overlays = lit_overlays(ref,index) if strength else []
            if overlays:
                assert len(overlays) == 1 and normalized(one(overlays[0], 'map')) == key, ref
                assert not {'alphagen','tcmod','tcgen'} & overlays[0].keys(), ref
            mask = map_for(key, recipe, bool(overlays))
            if mask is None:
                covered_by_overlay.append(ref)
                continue
            lines = [f'skinScatter {strength:g}']
            if mask:
                lines += [f'skinMask {mask}']
            modify(ref,index,lines)
            sss.append(dict(shader=ref,diffuse=key,stage=index,map=mask,scatter=strength,
                paint_overlay_mask=bool(overlays)))

    for ref in MODEL_LIGHTING:
        _, (_, _, stages) = defs[ref]
        assert 'rgbgen' not in stages[0][2]
        modify(ref,0,['rgbGen lightingDiffuse'])

    for image, roughness in PBR_ROUGHNESS.items():
        assert not pbr({}, image)
        path = image + '_rmo.png'
        rgba = texture(image)
        widths = rgba.size
        channel = Image.new('L', widths, round(255 * roughness))
        # Metallic points in the droid panel are distinct from its paint and
        # indicator diodes. Preserve luminance as albedo and leave AO neutral.
        if image == PANEL:
            lum = rgba.convert('L')
            high = lum.filter(ImageFilter.GaussianBlur(3))
            detail = ImageChops.subtract(lum, high, scale=1, offset=128)
            channel = ImageChops.add(channel,detail.point([128 + round((v-128)*.26) for v in range(256)]),offset=-128)
        mask = Image.new('L', widths, 0)
        package[path] = png(Image.merge('RGB', (channel, mask, Image.new('L', widths, 255))))
    modify(CAP,0,['rgbGen lightingDiffuse'])

    if added:
        package[IMPLICIT] = ('// Rend2 SSS annotations for stock implicit character materials.\n\n' +
            '\n\n'.join(f'{name}\n{{\n\t{{\n' + ''.join(f'\t\t{l}\n' for l in directives) + '\t}\n}'
                       for name, directives in sorted(added.items())) + '\n').encode('ascii')
    for path, entries in changes.items():
        script = read(files[path]).decode('latin1')
        for (start,end), lines in sorted(entries.items(),reverse=True):
            line_start = script.rfind('\n',start,end) + 1
            if script[line_start:end].strip():
                # A compact stage can put its closing brace on a directive line.
                script = script[:end] + '\n\t\t' + '\n\t\t'.join(lines) + '\n\t' + script[end:]
            else:
                block = edited_stage(script,start+1,lines)
                script = script[:line_start] + block + script[line_start:]
        list(shaders(script))
        package[path[:-7]+'.mtr' if path.endswith('.shader') else path] = script.encode('latin1')

    output = DEST / PACK
    write_zip(output,package)

    installed = stock_z + base_z + [ZipFile(EXISTING_SSS),ZipFile(output)]
    merged = members(installed)
    _, effective = definitions(installed,merged)
    for item in sss:
        key, mask, scatter = (item[k] for k in ('shader','map','scatter'))
        assert any((one(d,'skinmask') == mask and one(d,'skinscatter') == f'{scatter:g}')
                   for _,_,d in effective[key][1][2]), key
        if mask:
            assert mask in merged
    for image in PBR_ROUGHNESS:
        assert image + '_rmo.png' not in files
        assert image + '_rmo.png' in merged
    assert not set(package) & set(f for f in files if not f.endswith(('.mtr','.shader')))
    records = []
    for diffuse, uses in sorted(variants.items()):
        for ref,index,role in sorted(uses):
            owners = sorted({groups(path) for path in refs[ref]} - {''})
            if not set(owners) - OUTSIDE_NPC:
                status = 'vehicle_or_prop'
            elif ref in STOCK_PLACEHOLDERS:
                status = 'stock_placeholder'
            elif ref in FX_REFS:
                status = 'effect'
            elif ref == VISOR:
                status = 'transparent_visor'
            elif role == 'overlay':
                status = 'effect_or_overlay'
            elif diffuse in PBR_ROUGHNESS:
                status = 'new_rmo'
            else:
                d = defs[ref][1][2][index][2] if index >= 0 else {}
                material = pbr(d,diffuse)
                status = 'existing_pbr' if material else 'unresolved'
            records.append(dict(character=owners,shader=ref,stage=index,diffuse=diffuse,pbr=status))
    count = Counter(r['pbr'] for r in records)
    assert not count['unresolved'], [r for r in records if r['pbr']=='unresolved']
    audit = dict(
        package=output.name, sha256=sha256(output.read_bytes()).hexdigest(),
        inputs=[p.name for p in base],
        stock_npc_scripts=sum(path.endswith('.npc') for path in stock_files),
        stock_model_directories=len({groups(path) for path in stock_files if path.startswith('models/players/')
                                     and path.endswith(('.skin','.md3','.glm'))}),
        stock_skins=sum(path.startswith('models/players/') and path.endswith('.skin') for path in stock_files),
        stock_models=sum(path.startswith('models/players/') and path.endswith(('.glm','.md3')) for path in stock_files),
        stock_shader_refs=len(refs), unique_sss_maps=len({value for value in masks.values() if value}), sss_overrides=sss,
        sss_from_test_pack=sorted(covered_by_test), sss_hidden_by_tint_overlay=sorted(covered_by_overlay),
        pbr_new=sorted(PBR_ROUGHNESS), pbr_lighting_repairs=sorted(MODEL_LIGHTING), pbr_counts=count,
        pbr_stages=records)
    (DEST/'coverage.json').write_text(json.dumps(audit,indent=2)+'\n',encoding='ascii')
    print(output, '-', len(package), 'files,', audit['unique_sss_maps'], 'masks,',
          len(sss), 'SSS stage overrides, PBR:', dict(count))
    print(audit['sha256'])

if __name__ == '__main__':
    main()
