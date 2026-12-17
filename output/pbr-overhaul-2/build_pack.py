"""Build the visually reviewed Hoth/Yavin batch as a separate rend2 PK3."""
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
import sys
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image, ImageChops, ImageFilter, ImageOps

from audit import images, load_image, members, open_archives, parse_shader_file, read, comments

# Roughness, metalness, micro-roughness variation, and optional detail normal strength.
PROFILES = {
    'snow': (.86, 0, .07, 0), 'rock': (.73, 0, .14, .11), 'ice': (.33, 0, .13, 0),
    'stone': (.79, 0, .11, .09), 'mortar': (.94, 0, .05, 0), 'soil': (.85, 0, .13, .11),
    'mud': (.75, 0, .12, 0), 'moss': (.91, 0, .08, 0), 'leaves': (.53, 0, .09, 0),
    'concrete': (.82, 0, .11, .06), 'bark': (.84, 0, .13, .10),
    'fabric': (.89, 0, .07, 0), 'bare_metal': (.42, 1, .12, .06),
    'painted_metal': (.62, 0, .09, 0), 'rubber': (.78, 0, .05, 0),
    'screen': (.29, 0, .02, 0), 'lamp_lens': (.35, 0, .02, 0),
    'rust': (.87, 0, .11, 0), 'offscreen_glass': (.33, 0, .03, 0),
    'molten_rock': (.44, 0, .08, 0), 'marble': (.51, 0, .07, .04),
}
# Individually inspected images, grouped by the chosen profile. Names are relative to textures/.
SINGLE = {
    'rock': '''hoth/mp_rock yavin/darkrock yavin/rock3 yavin/rockblock yavin/rockwall yavin/temple_stonea
        taspir/taspir_rock2 taspir/taspir_rock5 korriban/os_rock korriban/os_rock2 korriban/os_rock3''',
    'ice': 'hoth/ice2',
    'stone': '''yavin/button_lg yavin/ceiling yavin/goldblock2 yavin/goldblock3 yavin/marbly
        yavin/obsidian_templebasic yavin/obsidian_templebasic_trim yavin/pillar_base01 yavin/stair_trim01
        yavin/stone_pull yavin/stonepanel04 yavin/temple_basicwall4 yavin/temple_basicwall5
        yavin/temple_interiorsmall2 yavin/templewall_1 yavin/tileblock yavin/trim_stone01 yavin/trim_stone03
        yavin/trim_stone04 yavin/trim_stone05 yavin/trim_stone08 yavin/trimblock yavin/triml yavin/trims
        korriban/k_basic2 korriban/k_wall7 korriban/sarc_base imp_mine/kplatek''',
    'soil': 'yavin/lighturth yavin/mudside_b yavin/v_floor',
    'moss': 'yavin/greenblock',
    'bark': 'yavin/treebarkstump',
    'leaves': 'yavin/groundplants yavin/tree1 yavin/tree_leaves',
    'concrete': 'hoth/h_tile yavin/floor yavin/hangar_floor yavin/hangfloor imp_mine/basefloor2',
    'marble': 'korriban/marble_pass',
    'rust': 'taspir/compacter_treads',
    'fabric': 'hoth/bed_cushion',
    'painted_metal': '''hoth/at_at_leg hoth/blast_panel4 hoth/door_02 hoth/h_door_onoff
        yavin/door_met01 yavin/hangdoor yavin/main_display01 yavin/main_display02
        yavin/met_wall01 yavin/metalrandom1worn''',
    'bare_metal': '''hoth/switch_lift yavin/met_grate01 yavin/met_pipe01 yavin/met_trim04
        korriban/chain korriban/orn_grate''',
    'rubber': 'yavin/lift_floor',
    'screen': 'hoth/ion_screen_01 hoth/ion_screen_02 yavin/screen01',
}
# Base profile, overlay profile, mask cue. Each mask is retained in the archive.
MIXED = {
    'hoth/rock_huge_snow': ('rock','snow','blue_snow'),
    'hoth/mp_rock2': ('rock','ice','ice'),
    'hoth/h_door': ('painted_metal','ice','blue_snow'),
    'hoth/blast_panel2_snow': ('painted_metal','snow','snow_panel'),
    'hoth/blast_panel3_snow': ('painted_metal','snow','snow_panel'),
    'hoth/blast_panel4_snow': ('painted_metal','snow','snow_panel'),
    'hoth/beacon_pole': ('painted_metal','ice','frost_base'),
    'hoth/bed_cushion_wall': ('painted_metal','fabric','lower'),
    'hoth/h_control_01': ('painted_metal','screen','screen01'),
    'hoth/h_control_02': ('painted_metal','screen','screen02'),
    'hoth/h_control_03': ('painted_metal','screen','control_glow'),
    'hoth/h_control_04': ('painted_metal','screen','control_glow'),
    'yavin/control01': ('painted_metal','screen','control_glow'),
    'yavin/main_display04': ('painted_metal','screen','display04'),
    'yavin/crate01': ('bare_metal','painted_metal','pigment'),
    'yavin/crate02': ('bare_metal','painted_metal','pigment'),
    'yavin/crate03': ('painted_metal','bare_metal','cool_trim'),
    'yavin/crate03tb': ('painted_metal','bare_metal','cool_trim'),
    'yavin/rock_mayan4': ('rock','mortar','bright_mortar'),
    'yavin/fungal': ('rock','moss','green_growth'),
    'yavin/greenblockh': ('soil','moss','green_growth'),
    'yavin/jung8': ('soil','leaves','green_growth'),
    'yavin/rockmossy': ('rock','moss','dark_growth'),
    'yavin/s_mud2': ('mud','moss','green_growth'),
    'yavin/s_rock4': ('rock','moss','green_growth'),
    'yavin/temple_vines2': ('stone','leaves','green_growth'),
    'yavin/stone_tile2': ('stone','lamp_lens','control_glow'),
    'yavin/met_light01': ('painted_metal','lamp_lens','blue_lens'),
    'yavin/light': ('painted_metal','lamp_lens','round_lens'),
    'yavin/light_blue': ('painted_metal','lamp_lens','round_lens'),
    'taspir/128_128rust': ('bare_metal','rust','rust'),
    'taspir/bigside2': ('painted_metal','rust','rust'),
    'taspir/brace': ('bare_metal','rust','rust'),
    'taspir/siding1_old': ('painted_metal','rust','rust'),
    'taspir/wall_outside': ('painted_metal','rust','rust'),
    'taspir/control1': ('painted_metal','screen','emissive_region'),
    'taspir/control3': ('painted_metal','screen','emissive_region'),
    'taspir/control4': ('painted_metal','offscreen_glass','emissive_region'),
    'taspir/lamp2_bulb': ('painted_metal','lamp_lens','emissive_region'),
    'taspir/lift_switch': ('painted_metal','screen','emissive_region'),
    'taspir/lift_switch_off': ('painted_metal','offscreen_glass','switch_off'),
    'korriban/k_floorlava': ('rock','molten_rock','emissive_region'),
    'korriban/k_seproom_wall': ('stone','bare_metal','gold_inlay'),
    'korriban/k_seproom_wall2': ('stone','bare_metal','gold_inlay'),
    'korriban/k_septerbase': ('stone','bare_metal','gold_inlay'),
}
EMISSIVE = {
    **{f'hoth/h_control_0{i}': (f'hoth/h_control_0{i}_glw', .55) for i in range(1,5)},
    'yavin/control01': ('yavin/control01_glw', .55),
    'yavin/stone_tile2': ('yavin/stone_tile2_glow', .70),
    **{f'taspir/control{i}': (f'taspir/control{i}_glw', .55) for i in (1,3,4)},
    'taspir/lift_switch': ('taspir/lift_switch_glw', .55),
    'taspir/lamp2_bulb': ('taspir/lamp2_bulb_glow', .85),
    'korriban/k_floorlava': ('korriban/k_floorlava_glow', 1.20),
}
DEFERRED = {
    'hoth/at_at_frost': 'Frost overlay. Use as coverage on parent material if UVs and operands match.',
    'hoth/ion_feedtube': 'Animated light overlay; trace parent shader and preserve stage timing.',
    'hoth/hothsky': 'Sky image.',
    'yavin/lshadow': 'Multiplicative projected shadow.',
    'yavin/map': 'Map display overlay.',
    'taspir/ggoo_blue': 'Glowing liquid column; use transmission and masked emission on the rendered container.',
    'korriban/cracktext2': 'Cutout detail overlay; review material with the base stage.',
    'korriban/env_crystal': 'Environment lookup for legacy crystal, not a physical crystal base image.',
    'korriban/rockdetail': 'Multiplicative detail stage.',
    'korriban/rockdetail2': 'Multiplicative detail stage.',
    'yavin/groundplants': 'PBR inputs prepared; original lightingSpecular/blend needs stage-level runtime review.',
    'yavin/tree1': 'PBR inputs prepared; review alpha, leaves and thin-surface transmission on geometry.',
    'yavin/tree_leaves': 'PBR inputs prepared; legacy alpha-blend and leaf transmission need in-game review.',
}
BOXES = {
    'screen01': ((.55,.14,.95,.73),),
    'screen02': ((.40,.17,.62,.73),(.67,.14,.91,.79)),
    'display04': ((.21,.29,.45,.60),(.51,.33,.80,.51)),
    'switch_off': ((.13,.10,.33,.69),(.59,.61,.79,.72)),
}

def encode(im):
    out = BytesIO()
    im.save(out,format='PNG',compress_level=6)
    return out.getvalue()

def threshold(value, start, end):
    return min(1, max(0, (value-start)/(end-start)))

def mask_for(key, im, method, installed):
    w, h = im.size
    lum = im.convert('L')
    if method in ('control_glow', 'emissive_region'):
        mask_name = 'textures/' + EMISSIVE[key][0]
        return ImageOps.autocontrast(load_image(installed,mask_name).convert('L').resize((w,h))).point(
            [int(255*threshold(v,10,75)) for v in range(256)]).filter(ImageFilter.GaussianBlur(.7))
    weights = bytearray(w*h)
    for i, ((r,g,b,a),l) in enumerate(zip(im.getdata(),lum.getdata())):
        x, y = (i%w+.5)/w, (i//w+.5)/h
        excess_green = g-(r+b)/2
        if method == 'blue_snow':
            f = threshold(l,105,181)*threshold(b-r,-9,16)
        elif method == 'ice':
            f = threshold(l,94,153)*threshold(b-r,-14,6)
        elif method == 'snow_panel':
            f = threshold(l,128,207)*threshold(b-r,-13,7)
        elif method == 'frost_base':
            f = threshold(y,.56,.79)*threshold(l,65,146)
        elif method == 'lower':
            f = threshold(y,.47,.60)
        elif method == 'pigment':
            f = threshold(r-b,5,24)
        elif method == 'cool_trim':
            f = threshold(l,68,144)*threshold(b-r,0,13)
        elif method == 'bright_mortar':
            f = threshold(l,80,139)
        elif method in ('green_growth','dark_growth'):
            start,end = (1,13) if method == 'dark_growth' else (2,20)
            f = threshold(excess_green,start,end)*threshold(g-r,-13,5)
        elif method == 'rust':
            f = threshold(r-b,4,25)*threshold(r-g,1,13)
        elif method == 'gold_inlay':
            f = threshold(r-b,31,76)*threshold(g-b,10,45)*threshold(l,65,115)
        elif method == 'blue_lens':
            f = threshold(b-r,30,90)*threshold(l,70,160)
        elif method == 'round_lens':
            f = 1-threshold(((x-.497)**2+(y-.502)**2)**.5,.245,.278)
        else:
            f = float(any(x0<x<x1 and y0<y<y1 for x0,y0,x1,y1 in BOXES[method]))
        weights[i] = round(255*f) if a >= 16 else 0
    radius = 0.9 if method in BOXES or method=='round_lens' else 1.5
    return Image.frombytes('L',(w,h),bytes(weights)).filter(ImageFilter.GaussianBlur(radius))

def profile_maps(luminance, detail, profile):
    rough, metallic, variation, _ = PROFILES[profile]
    roughness = detail.point([round(255*min(1,rough+variation*(v/255-.30))) for v in range(256)])
    return roughness, Image.new('L', luminance.size, round(255*metallic))

def detail_normal(im, strength):
    lum = im.convert('L')
    fine = lum.filter(ImageFilter.GaussianBlur(.8))
    coarse = lum.filter(ImageFilter.GaussianBlur(5))
    height = ImageChops.subtract(fine, coarse, offset=128)
    dx = ImageChops.subtract(ImageChops.offset(height,1,0),ImageChops.offset(height,-1,0),offset=128)
    dy = ImageChops.subtract(ImageChops.offset(height,0,-1),ImageChops.offset(height,0,1),offset=128)
    channel = [min(255,max(0,round(128+(v-128)*strength*4))) for v in range(256)]
    return Image.merge('RGB',(dx.point(channel),dy.point(channel),Image.new('L',im.size,255)))

def patch_script(text, zone):
    for key, (mask, scale) in EMISSIVE.items():
        if key.split('/')[0] != zone:
            continue
        definition = re.compile(r'(?ms)(^textures/'+re.escape(key)+r'\s*\{)(.*?)(^\})')
        def patch(match):
            body = match[2]
            base_line = re.compile(r'(?m)^([ \t]+)map textures/'+re.escape(key)+r'\s*$')
            overlay = re.compile(r'\s*\{[^{}]*\bmap\s+textures/'+re.escape(mask)+r'\b[^{}]*\}')
            body, removed = overlay.subn('',body)
            body, changed = base_line.subn(lambda m:m[0].rstrip()+
                f'\n{m[1]}emissiveMap textures/{mask}\n{m[1]}emissiveScale {scale:.2f}',body)
            if (removed,changed)!=(1,1):
                raise ValueError(f'Unexpected stock stage structure for {key}')
            return match[1]+body.rstrip()+'\n'+match[3]
        text, changes = definition.subn(patch,text)
        if changes != 1:
            raise ValueError('Unexpected number of definitions for '+key)
    return text

def main():
    base, out = map(Path,sys.argv[1:])
    stock = members(open_archives([base/f'assets{i}.pk3' for i in range(4)]))
    first = members(open_archives([base/f'assets8_pbr{i}.pk3' for i in range(1,4)]))
    installed = images({**stock,**first})
    coverage = json.loads((out/'coverage.json').read_text(encoding='utf-8'))
    singles = {key:profile for profile,keys in SINGLE.items() for key in keys.split()}
    if set(singles)&MIXED.keys():
        raise ValueError('Duplicate mixed and single assignments')
    records = {}
    archive_path = out/'assets9_pbr_overhaul_2.pk3'
    tmp = archive_path.with_suffix('.work')
    shader_overrides = {f'shaders/{key.split("/")[0]}.mtr' for key in EMISSIVE}
    with ZipFile(tmp,'w',compression=ZIP_DEFLATED) as archive:
        for key in sorted(singles.keys()|MIXED.keys()):
            name = 'textures/'+key
            if coverage['textures'][name]['status']!='missing':
                raise ValueError('Would overwrite existing PBR data: '+name)
            im = load_image(installed,name)
            lum = im.convert('L')
            low = lum.filter(ImageFilter.GaussianBlur(2.2))
            detail = ImageChops.difference(lum,low).point([min(255,v*11) for v in range(256)])
            paths = [name+'_rmo.png']
            if key in MIXED:
                first_profile,second_profile,method = MIXED[key]
                mask = mask_for(key,im,method,installed)
                first_maps = profile_maps(lum,detail,first_profile)
                second_maps = profile_maps(lum,detail,second_profile)
                roughness,metallic = (Image.composite(b,a,mask) for a,b in zip(first_maps,second_maps))
                mask_path = f'pbr_sources/{key}_mask.png'
                archive.writestr(mask_path,encode(mask))
                paths.append(mask_path)
                recipe = dict(profiles=[first_profile,second_profile],mask=mask_path,method=method,
                              mask_range=list(mask.getextrema()),mask_mean=sum(i*v for i,v in enumerate(mask.histogram()))/(255*lum.width*lum.height))
            else:
                first_profile = singles[key]
                roughness,metallic = profile_maps(lum,detail,first_profile)
                strength = PROFILES[first_profile][3]
                normal = name+'_n.png'
                if strength and name+'_n' not in installed and name+'_nh' not in installed:
                    archive.writestr(normal,encode(detail_normal(im,strength)))
                    paths.append(normal)
                recipe = dict(profiles=[first_profile])
            archive.writestr(paths[0],encode(Image.merge('RGB',(roughness,metallic,Image.new('L',lum.size,255)))))
            records[name] = dict(recipe, output=paths)
        for mtr in sorted(shader_overrides):
            zone = Path(mtr).stem
            shader = read(first.get(mtr) or stock[f'shaders/{zone}.shader']).decode('latin1')
            updated = patch_script(shader,zone)
            before = dict(parse_shader_file(comments(shader)))
            after = dict(parse_shader_file(comments(updated)))
            changed = {name for name in before if name in after and before[name].strip()!=after[name].strip()}
            expected = {'textures/'+key for key in EMISSIVE if key.startswith(zone+'/')}
            if before.keys() != after.keys() or changed != expected:
                raise ValueError(f'Unexpected changed definitions in {zone}: {changed}')
            archive.writestr(f'shaders/{zone}.mtr',updated.encode('latin1'))
        manifest = dict(stock_scope='Visually reviewed Hoth, Yavin, Taspir, Korriban and imp_mine batch',
                        complete=False, profiles=PROFILES, textures=records, emissive=EMISSIVE, deferred=DEFERRED)
        data = json.dumps(manifest, indent=2)+'\n'
        archive.writestr('pbr_sources/manifest.json',data)
    with ZipFile(tmp) as archive:
        assert archive.testzip() is None
        assert len(archive.namelist()) == len(set(archive.namelist()))
        assert set(archive.namelist()) & set(first) <= shader_overrides
        for recipe in records.values():
            for path in recipe['output']:
                with Image.open(BytesIO(archive.read(path))) as im:
                    im.verify()
    try:
        tmp.replace(archive_path)
    except PermissionError:
        shutil.copyfile(tmp, archive_path)
        with ZipFile(archive_path) as archive:
            if archive.testzip() is not None:
                raise OSError(f'Published archive failed verification; verified copy: {tmp}')
        tmp.unlink()
    (out/'reviewed-materials.json').write_text(data,encoding='utf-8')
    print(f'{archive_path}: {len(records)} RMO, {len(MIXED)} masks, '+
          f'{sum(path.endswith("_n.png") for r in records.values() for path in r["output"])} normals, {len(EMISSIVE)} emissive stages')

if __name__ == '__main__':
    main()
