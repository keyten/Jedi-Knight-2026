"""Apply the PBR repairs found by the BSP and hidden-SP coverage audit."""
import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import re
import struct
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from audit import comments, entry_name, images, load_image, members, open_archives, parse_shader_file, read
from build_pack import detail_normal, encode
from expand_pack import PROFILES, make_maps, ramp

ROCK='textures/common/lrock2'
LAVA='textures/common/lav1'
SAND='textures/danger/sand_blend'
SHIP='models/map_objects/danger/ship_item01'
BONES='models/map_objects/rocky_ruins/bone_pile_flesh'
TAUNTAUN='models/players/tauntaun/tauntaun_teeth_strap'
EWEB='models/map_objects/hoth/e_web_bmerge'
BLASTER='models/weapons2/blaster_pistol/blaster_pistol_inview_alpha'
LAVA_EMISSIVE=LAVA+'_emissive'
BLASTER_RMO='textures/rend2_pbr/pistol_perforated_rmo'
LAVA_TERRAIN={
    'textures/korriban1/terrain_0',
    'textures/korriban1/terrain_0to1',
    'textures/korriban1/terrain_0to2',
    'textures/korriban1/terrain_0to3',
    'textures/korriban1/terrain_vertex',
    'textures/korterra1/terrain_2',
    'textures/korterra1/terrain_0to2',
    'textures/korterra1/terrain_1to2',
}
CUTOUT_SCRIPTS={'shaders/danger.mtr':SHIP,'shaders/rocky_ruin.mtr':BONES,
                'shaders/players.mtr':TAUNTAUN,'shaders/models.mtr':EWEB,'shaders/weapons.mtr':BLASTER}
LEGACY_SPECULAR={EWEB:'models/map_objects/hoth/eweb_bmerge_spec',
                BLASTER:'models/weapons2/blaster_pistol/w_suppressor_spec'}
# Add emission on the lava stage itself so vertex alpha keeps controlling the
# original terrain transitions and the same UVs drive both albedo and heat.
PROFILE_UPDATE={'volcanic_crust':(.84,0,.12,0),'lava_melt':(.47,0,.09,0),
                'exposed_bone':(.69,0,.11,0),'moist_tissue':(.46,0,.09,0)}
PROFILES.update(PROFILE_UPDATE)

def point_curve(image, low, high):
    return image.point([round(255*ramp(value,low,high)) for value in range(256)])

def lava_mask(albedo):
    r,g,b=albedo.convert('RGB').split()
    red_bias=ImageChops.subtract(r,b,offset=128)
    yellow_bias=ImageChops.subtract(g,b,offset=128)
    hue=ImageChops.multiply(point_curve(red_bias,155,211),point_curve(yellow_bias,125,152))
    return ImageChops.multiply(hue,point_curve(r,93,164)).filter(ImageFilter.GaussianBlur(.55))

def ship_mask(albedo):
    r,g,b,a=albedo.split()
    bright=albedo.convert('L')
    chroma=ImageChops.difference(r,b)
    # The worn metal is brightest on the ring banks and panel hardware.
    highlights=ImageChops.multiply(point_curve(bright,55,106),
                                   ImageChops.invert(point_curve(chroma,21,57)))
    w,h=albedo.size
    area=Image.new('L',(w,h),230)
    for x,y in ((.21,.20),(.66,.22)):
        ImageDraw.Draw(area).ellipse(((x-.17)*w,(y-.17)*h,(x+.17)*w,(y+.17)*h),fill=45)
    return ImageChops.multiply(ImageChops.multiply(highlights,a),area).filter(ImageFilter.GaussianBlur(.65))

def bone_mask(albedo):
    r,g,b,a=albedo.split()
    excess_red=ImageChops.subtract(r,g,offset=128)
    red_bias=ImageChops.subtract(r,b,offset=128)
    color=ImageChops.multiply(point_curve(excess_red,146,182),point_curve(red_bias,140,167))
    return ImageChops.multiply(color,a).filter(ImageFilter.GaussianBlur(.55))

def teeth_mask(albedo):
    w,h=albedo.size
    area=Image.new('L',albedo.size,0)
    ImageDraw.Draw(area).rectangle((0,0,round(w*.56),round(h*.56)),fill=255)
    teeth=ImageChops.multiply(area,point_curve(albedo.convert('L'),47,101))
    return ImageChops.multiply(teeth,albedo.getchannel('A')).filter(ImageFilter.GaussianBlur(.45))

def specular_mask(albedo, highlight):
    mask=highlight.convert('L')
    if abs(albedo.width/albedo.height-mask.width/mask.height)>.01:
        raise ValueError('The stock highlight mask does not match the base UV atlas')
    mask=mask.resize(albedo.size,Image.BILINEAR)
    return ImageChops.multiply(point_curve(mask,25,123),albedo.getchannel('A')).filter(ImageFilter.GaussianBlur(.48))

def stage_edits(script, title, edit):
    definition=re.compile(r'(?ms)(^'+re.escape(title)+r'[ \t]*\r?\n\s*\{)(.*?)(^\})')
    result,n=definition.subn(lambda m: m[1]+edit(m[2])+m[3],script)
    if n!=1:
        raise ValueError('Expected one definition: '+title)
    return result

def preserved(original, revised, expected):
    before=dict(parse_shader_file(comments(original)))
    after=dict(parse_shader_file(comments(revised)))
    changed={name for name,body in before.items() if body!=after.get(name)}
    if before.keys()!=after.keys() or changed!=expected:
        raise ValueError(f'Unexpected changes in shader script: {changed}')

def cutout(original, name):
    def edit(body):
        if name in LEGACY_SPECULAR:
            spec=LEGACY_SPECULAR[name]
            stage=r'(?is)\s*\{(?=[^{}]*\bmap\s+'+re.escape(spec)+r'\b)(?=[^{}]*\balphaGen\s+lightingSpecular\b)[^{}]*\}'
            body,count=re.subn(stage,'',body)
            if count!=1:
                raise ValueError('Expected one original specular stage in '+name)
        blend=re.compile(r'(?im)^([ \t]*)blendFunc[ \t]+GL_SRC_ALPHA[ \t]+GL_ONE_MINUS_SRC_ALPHA[ \t]*(\r?)$')
        body,count=blend.subn(lambda m:m[1]+'alphaFunc GE128'+m[2],body)
        if count!=1:
            raise ValueError('Expected one straight-alpha stage in '+name)
        if name==BLASTER:
            map_line=re.compile(r'(?im)^([ \t]*)map[ \t]+'+re.escape(name)+r'[ \t]*(\r?)$')
            body,count=map_line.subn(lambda m:m[0]+'\n'+m[1]+'rmoMap '+BLASTER_RMO+m[2],body)
            if count!=1:
                raise ValueError('The long pistol material name requires an explicit short RMO path')
        if name in (SHIP,BLASTER):
            body=('\r\n    sort seeThrough' if '\r\n' in body else '\n    sort seeThrough')+body
        return body
    revised=stage_edits(original,name,edit)
    preserved(original,revised,{name})
    return revised

def terrain_shader(original):
    def emissive(body):
        base=re.compile(r'(?im)^([ \t]*)map[ \t]+textures/common/lav1[ \t]*(\r?)$')
        def insert(match):
            eol=match[2]+'\n'
            return eol.join((match[0].rstrip(),match[1]+'emissiveMap '+LAVA_EMISSIVE,
                             match[1]+'emissiveNits 2600'+match[2]))
        result,count=base.subn(insert,body)
        if count!=1:
            raise ValueError('Expected one lava base map')
        return result
    revised=original
    for title in sorted(LAVA_TERRAIN):
        revised=stage_edits(revised,title,emissive)
    preserved(original,revised,LAVA_TERRAIN)
    return revised

def alpha_coverage(alpha):
    hist=alpha.histogram()
    return dict(blended_coverage=sum(v*c for v,c in enumerate(hist))/255, cutout_coverage=sum(hist[128:]),
                partially_transparent=sum(hist[1:255]), total=sum(hist))

def make_fixture(archives, directory):
    bsp_archive=next(z for z in archives if 'maps/kor1.bsp' in z.namelist())
    bsp=bytearray(bsp_archive.read('maps/kor1.bsp'))
    offset,length=struct.unpack_from('<2i',bsp,16)
    mapping={
        'textures/korriban/k_basic2':'textures/korterra1/terrain_0',
        'textures/korriban/k_basicfloor':'textures/korterra1/terrain_2',
        'textures/korriban/k_basic3':'textures/korriban1/terrain_0',
        'textures/korriban/k_basicfloor2':'textures/korriban1/terrain_0to1',
        'textures/korriban/k_trim8':'textures/korterra1/terrain_0to2',
        'textures/korriban/stairs':'textures/danger/surprise_1',
    }
    changed={}
    for i in range(offset,offset+length,72):
        name=bytes(bsp[i:i+64]).split(b'\0',1)[0].decode('ascii').lower()
        if name in mapping:
            bsp[i:i+64]=mapping[name].encode('ascii').ljust(64,b'\0')
            changed[name]=mapping[name]
    if changed!=mapping:
        raise ValueError('No stock SP BSP faces matched the probe shader set')
    directory.mkdir(parents=True,exist_ok=True)
    with ZipFile(directory/'zz_pbr_coverage_probe.pk3','w',compression=ZIP_DEFLATED) as fixture:
        fixture.writestr('maps/pbr_coverage_probe.bsp',bsp)
    return changed

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('install',type=Path)
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--fixture-base',type=Path)
    args=parser.parse_args()
    if args.source.resolve()==args.output.resolve():
        raise ValueError('Stage the revised archive separately before publishing the verified bytes')
    if args.fixture_base and args.fixture_base.resolve()==(args.install/'base').resolve():
        raise ValueError('Put the local SP probe in the isolated runtime, not the installed game')
    original=args.source
    target=args.output
    target.parent.mkdir(parents=True,exist_ok=True)
    base=args.install/'base'
    stock=open_archives([base/f'assets{i}.pk3' for i in range(4)])
    first=open_archives([base/f'assets8_pbr{i}.pk3' for i in range(1,4)])
    active=members(stock+first)
    raw=images(active)
    assets={}
    shader_files={}
    with ZipFile(original) as src:
        manifest=json.loads(src.read('pbr_sources/manifest.json'))
        if 'coverage_repair' in manifest:
            raise ValueError('Source already includes this revision')
        manifest['profiles'].update(PROFILE_UPDATE)
        for script,name in CUTOUT_SCRIPTS.items():
            entry=active.get(script) or active[script[:-4]+'.shader']
            prior=(src.read(script) if script in src.namelist() else read(entry)).decode('latin1')
            shader_files[script]=cutout(prior,name).encode('latin1')
        prior=read(active['shaders/siege.shader']).decode('latin1')
        shader_files['shaders/siege.mtr']=terrain_shader(prior).encode('latin1')
        alpha={name:alpha_coverage(load_image(raw,name).getchannel('A')) for name in CUTOUT_SCRIPTS.values()}
        for key,profiles,mask_fn,normal in (
            (ROCK,['volcanic_crust'],None,.11),
            (LAVA,['volcanic_crust','lava_melt'],lava_mask,0),
            (SAND,['sand'],None,.06),
            (SHIP,['painted_metal','oxidized_metal'],ship_mask,0),
            (BONES,['exposed_bone','moist_tissue'],bone_mask,0),
            (TAUNTAUN,['leather','dental_enamel'],teeth_mask,0),
            (EWEB,['powder_coat','oxidized_metal'],None,0),
            (BLASTER,['powder_coat','polished_metal'],None,0),
        ):
            im=load_image(raw,key)
            mask=specular_mask(im,load_image(raw,LEGACY_SPECULAR[key])) if key in LEGACY_SPECULAR else (
                mask_fn(im) if mask_fn else None)
            rmo=(BLASTER_RMO if key==BLASTER else key+'_rmo')+'.png'
            assets[rmo]=encode(make_maps(im,profiles,mask))
            rec=manifest['textures'].setdefault(key,{})
            outputs=list(dict.fromkeys(rec.get('output',[])+[rmo]))
            rec.update(profiles=profiles,evidence='visual_review',source=[entry_name(e) for e in raw[key]],
                       output=outputs,needs_visual_review=False)
            if key==BLASTER:
                rec['rmo_path']=rmo
            if mask is not None:
                mask_path='pbr_sources/'+key+'_mask.png'
                assert mask.getextrema()[0]<mask.getextrema()[1]
                h=mask.histogram()
                coverage=sum(i*v for i,v in enumerate(h))/(255*im.width*im.height)
                if not .015<coverage<.92:
                    raise ValueError(f'Mask coverage for {key}: {coverage}')
                assets[mask_path]=encode(mask)
                outputs.append(mask_path)
                method={LAVA:'reviewed_lava_regions',SHIP:'reviewed_ship_atlas_regions',
                        BONES:'reviewed_tissue_regions',TAUNTAUN:'reviewed_teeth_atlas'}.get(key,'stock_specular_mask')
                rec.update(mask=mask_path,mask_mean=coverage,mask_range=list(mask.getextrema()),method=method)
                if key in LEGACY_SPECULAR:
                    rec['mask_source']=LEGACY_SPECULAR[key]
            if normal and not any(key+s in raw for s in ('_n','_nh')):
                normal_path=key+'_n.png'
                assets[normal_path]=encode(detail_normal(im,normal))
                outputs.append(normal_path)
            if key==LAVA:
                emission_path=LAVA_EMISSIVE+'.png'
                assets[emission_path]=encode(Image.composite(im.convert('RGB'),Image.new('RGB',im.size),mask))
                outputs.append(emission_path)
            manifest['exceptions'].pop(key,None)
        manifest['emissive']['common/lav1']=['common/lav1_emissive',2600]
        manifest['coverage_repair']=dict(new_maps=[ROCK,LAVA,SAND,BLASTER],cutouts=alpha,legacy_specular_masks=LEGACY_SPECULAR,
                                         lava_emissive_nits=2600,lava_emissive_shaders=sorted(LAVA_TERRAIN),
                                         lava_texture=LAVA_EMISSIVE,
                                         soft_alpha_preserved=[
            'models/players/boba_fett/boba_alpha','models/players/boba_fett/boba_larmalpha',
            'models/players/jedi_hf/hair_02_alpha','models/players/jedi_hf/hair_03_alpha',
            'models/players/jedi_rm/head01_alpha','models/players/jedi_rm/head02_alpha',
        ])
        previous=manifest['coverage']
        previous['stock_surface_candidates']=len(manifest['textures'])+len(manifest['exceptions'])
        previous['companion_maps_generated']=len(manifest['textures'])-previous['existing_reviewed']
        previous['source_masks']=sum('mask' in row for row in manifest['textures'].values())-45
        previous['maps_by_evidence']=dict(Counter(v['evidence'] for v in manifest['textures'].values() if 'evidence' in v))
        previous['exceptions_by_reason']=dict(Counter(row['reason'] for row in manifest['exceptions'].values()))
        packed=json.dumps(manifest,ensure_ascii=False,indent=2)+'\n'
        changed={**assets,**shader_files,'pbr_sources/manifest.json':packed.encode('utf-8')}
        with ZipFile(target,'w',compression=ZIP_STORED) as candidate:
            for file in src.namelist():
                if file not in changed:
                    candidate.writestr(file,src.read(file))
            for file,payload in changed.items():
                candidate.writestr(file,payload,compress_type=ZIP_DEFLATED,compresslevel=3)
    with ZipFile(target) as candidate:
        if candidate.testzip() is not None or len(candidate.namelist())!=len(set(candidate.namelist())):
            raise ValueError('Archive integrity failure')
        assert expected_images(manifest)=={n for n in candidate.namelist() if n.endswith('.png')}
        for path in assets:
            with Image.open(BytesIO(candidate.read(path))) as image:
                image.verify()
    if args.fixture_base:
        print('SP fixture mappings:',make_fixture(stock,args.fixture_base))
    print('Candidate',target,len(manifest['textures']),'PBR maps',
          sum('mask' in r for r in manifest['textures'].values()),'masks')

def expected_images(manifest):
    return {path for row in manifest['textures'].values() for path in row['output']}

if __name__=='__main__':
    main()
