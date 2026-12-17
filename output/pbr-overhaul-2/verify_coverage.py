"""Verify exact shipped bytes, stock catalogue dispositions, and hidden-SP runtime use."""
import argparse
from collections import Counter, defaultdict
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile

from PIL import Image, ImageChops
from audit import normalized

ROW = re.compile(
    r'^\S+ \S+\s+(\*\s+)?(\S+)\s+(authored:\S+|GOURAUD|legacy(?:\+specmask)?|auto(?:\+specmask)?)\s+(.*)$')
MAP = re.compile(r'\(map ([^)]+)\)')
SOURCE = re.compile(r'\s((?:textures|models)/\S+)(?=\s|\Z)',re.I)

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def write(path,data):
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')

def core_name(image):
    return re.sub(r'(?i)_(?:rmo|orm)_ORMS$','',image)

def sha(path):
    digest=hashlib.sha256()
    with path.open('rb') as file:
        for part in iter(lambda:file.read(1<<20),b''):
            digest.update(part)
    return digest.hexdigest()

def artifacts(install,out,after):
    package=out/'assets9_pbr_overhaul_2.pk3'
    manifest=read(out/'material-manifest.json')
    stock=after['textures']
    masks=Counter()
    with ZipFile(package) as archive:
        assert archive.testzip() is None
        names=archive.namelist()
        assert len(names)==len({n.lower() for n in names})
        assert json.loads(archive.read('pbr_sources/manifest.json'))==manifest
        expected={item for r in manifest['textures'].values() for item in r['output']}
        assert {item for item in names if item.endswith('.png')}==expected
        assert set(manifest['textures'])=={k for k,v in stock.items() if v['status']=='second_pack'}
        for texture,recipe in manifest['textures'].items():
            fields=recipe['output']
            rmo=recipe.get('rmo_path',texture+'_rmo.png')
            assert rmo in fields and len(rmo[:-4]+'_ORMS')<64
            with Image.open(BytesIO(archive.read(rmo))) as picture:
                picture.load()
                size=picture.size
                assert picture.mode=='RGB'
                if 'mask' in recipe:
                    metal=picture.getchannel('G')
            if 'mask' in recipe:
                assert len(recipe['profiles'])==2 and recipe['mask'] in fields
                with Image.open(BytesIO(archive.read(recipe['mask']))) as mask:
                    mask.load()
                    first, second=recipe['profiles']
                    assert first!=second
                    assert mask.mode=='L' and size==mask.size and mask.getextrema()[0]<mask.getextrema()[1]
                    metal_a, metal_b=(round(255*manifest['profiles'][profile][1]) for profile in (first,second))
                    expected=Image.composite(Image.new('L',size,metal_b),Image.new('L',size,metal_a),mask)
                    assert ImageChops.difference(expected,metal).getextrema()[1]<=1, texture
                    masks['two_profile_valid']+=1
                    if metal_a!=metal_b:
                        masks['different_metalness']+=1
                    if sum(mask.histogram()[128:]) < size[0]*size[1]*.008:
                        masks['small_high_weight_region']+=1
        maps=set()
        multiplayer=set()
        for index in range(4):
            with ZipFile(install/'base'/f'assets{index}.pk3') as stock_pk3:
                for entry in stock_pk3.namelist():
                    if re.fullmatch(r'maps/[^/]+\.bsp',entry,re.I):
                        maps.add(entry[5:-4])
                    if re.fullmatch(r'maps/mp/[^/]+\.bsp',entry,re.I):
                        multiplayer.add(entry[5:-4])
        overlap=set()
        for index in range(1,4):
            with ZipFile(install/'base'/f'assets8_pbr{index}.pk3') as first:
                overlap |= {n.lower() for n in first.namelist()} & set(names)
        assert all(n.startswith('shaders/') and n.endswith('.mtr') for n in overlap)
    texture_counts=Counter(r['status'] for r in stock.values())
    return manifest,dict(stock_textures=len(stock),stock_sp_maps=sorted(maps),stock_mp_maps=sorted(multiplayer),
                         status=dict(texture_counts), masks=dict(masks),
                         retained_mtr_overrides=sorted(overlap),sha256=sha(package))

def runtime_rows(logs, after, manifest):
    catalogue=after['textures']
    exceptions=manifest['exceptions']
    explicit_companions={core_name(recipe['rmo_path'][:-4]+'_ORMS').lower():key
                         for key,recipe in manifest['textures'].items() if 'rmo_path' in recipe}
    coverage=defaultdict(lambda:dict(maps=set(),drawn_maps=set(),shader_names=set()))
    per_map={}
    gaps=defaultdict(lambda:dict(scenes=set(),drawn_scenes=set(),examples=[]))
    unknown=[]
    for scene,lines in sorted(logs.items()):
        map_cvar=None
        counts=Counter()
        for line in lines:
            clean=re.sub(r'\^[0-9]','',line)
            mapname=re.search(r'Cvar mapname = "([^"]+)"',clean)
            if mapname:
                map_cvar=mapname[1]
                continue
            match=ROW.match(clean)
            if not match:
                if 'GOURAUD' in clean or 'authored:' in clean:
                    unknown.append((scene,line))
                continue
            starred,name,source,detail=match.groups()
            if not name.lower().startswith(('models/','textures/')):
                continue
            names=SOURCE.findall(detail)
            diffuse=normalized(names[0]) if names else ''
            packed=MAP.search(detail)
            companion=core_name(packed[1]).lower() if packed else ''
            companion=explicit_companions.get(companion,companion)
            counts[source]+=1
            if starred:
                counts['drawn:'+source]+=1
            if source.startswith('authored:') and companion in manifest['textures']:
                row=coverage[companion]
                row['maps'].add(scene)
                row['shader_names'].add(name)
                if starred:
                    row['drawn_maps'].add(scene)
            if source=='GOURAUD' or source.startswith(('legacy','auto')):
                classified=exceptions.get(diffuse,{}).get('reason')
                file_present=catalogue.get(diffuse,{}).get('status')
                if not diffuse and source!='GOURAUD':
                    continue
                index=(source,name,diffuse,classified or '',file_present or '')
                row=gaps[index]
                row['scenes'].add(scene)
                if starred:
                    row['drawn_scenes'].add(scene)
                if len(row['examples'])<3:
                    row['examples'].append(line)
        per_map[scene]=dict(map_cvar=map_cvar, sources=dict(counts))
    observed=[dict(texture=k,**{label:sorted(v) for label,v in row.items()})
              for k,row in sorted(coverage.items())]
    resolved_gaps=[dict(source=source,shader=shader,diffuse=diffuse,exception=exception,status=status,
                        scenes=sorted(row['scenes']),drawn_scenes=sorted(row['drawn_scenes']),examples=row['examples'])
                   for (source,shader,diffuse,exception,status),row in sorted(gaps.items())]
    return per_map,observed,resolved_gaps,unknown

def recovered_dumps(root):
    maps={}
    for log in sorted(root.glob('*.log')):
        text=log.read_text(encoding='utf-8',errors='replace')
        for match in re.finditer(r'OVERHAUL_BEGIN_(\w+)\b(.*?)OVERHAUL_END_\1\b',text,re.S):
            name=match[1]
            body=re.sub(r'\^[0-9]','',match[2])
            if f'Cvar mapname = "{name}"' in body and 'r_autoPBR ' in body:
                maps[name]=body.splitlines()
    return maps

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('install',type=Path)
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    out=args.out
    root=out/'full-check'
    root.mkdir(exist_ok=True)
    after=read(out/'after'/'coverage.json')
    manifest,static=artifacts(args.install,out,after)
    raw=after['textures']
    exceptions=manifest['exceptions']
    dispositions=read(out/'stock-queue-closure.json')
    assert len(dispositions['rows'])==2419 and not dispositions['unresolved']
    categorized_missing=Counter()
    for name,row in raw.items():
        if row['status']=='missing':
            label=exceptions[name]['reason'] if name in exceptions else row['scope']
            categorized_missing[label]+=1
    stage_audit=read(out/'renderer-stage-audit.json')
    unresolved=[row for row in stage_audit if row['references'] and row['status'] in ('partial','missing_maps','legacy_path_review','lighting_unverified')]
    runtime,observed,gaps,parse=runtime_rows(recovered_dumps(root),after,manifest)
    not_seen=sorted(set(manifest['textures'])-{row['texture'] for row in observed})
    drawn_gaps=[row for row in gaps if row['drawn_scenes']]
    physical_drawn=[row for row in drawn_gaps if not row['exception'] and
                    (raw.get(row['diffuse'],{}).get('scope')=='world_or_model_candidate' or
                     row['shader'].lower().startswith('models/players/'))]
    blockages=[row for row in physical_drawn if row['status'] in {'first_pack','second_pack'}]
    uncovered=[row for row in physical_drawn if row['status']=='missing']
    sp_pending=sorted(set(static['stock_sp_maps'])-runtime.keys())
    report=dict(static=static,missing_catalogue_groups=dict(categorized_missing),
                static_materials_needing_stage_review=len(unresolved),sp=dict(maps=runtime,pending=sp_pending,
                supplement_registered=len(observed),supplement_drawn=sum(bool(row['drawn_maps']) for row in observed),
                supplement_not_seen=len(not_seen),drawn_fallback_or_gouraud=len(drawn_gaps),
                drawn_physical_fallback=len(physical_drawn),drawn_physical_with_unused_companion=len(blockages),
                drawn_physical_missing_companion=len(uncovered),unparsed_dump_rows=len(parse)))
    write(root/'coverage-verification.json',report)
    write(root/'supplement-usage.json',observed)
    write(root/'supplement-not-observed.json',not_seen)
    write(root/'runtime-gaps.json',gaps)
    write(root/'drawn-physical-gaps.json',physical_drawn)
    print(json.dumps({**{k:v for k,v in report['sp'].items() if k!='maps'},'maps_ok':len(runtime),
                      'stock_texture_status':static['status']},ensure_ascii=False,indent=2))
    return report

if __name__=='__main__':
    main()
