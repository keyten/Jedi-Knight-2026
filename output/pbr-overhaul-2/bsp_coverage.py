"""Count actual BSP draw surfaces from stock SP/MP archive bytes without running MP."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import struct
from zipfile import ZipFile

SURFACE_SIZE = 148
SHADER_SIZE = 72
NODRAW = 0x00200000
BSP_PARTS = (1, 13)
AUTHORED = {'first_pack','second_pack','stock_companion','explicit_map'}
SPECIAL = {'fx_ui','fog','sky','glass','water_or_slime','lava','compiler_or_collision'}
STAGE_REVIEW = {'legacy_path_review','lighting_unverified','no_surface_texture','no_color_stage'}

def lump(bsp, component):
    offset,size=struct.unpack_from('<2i',bsp,8+component*8)
    if offset<0 or size<0 or offset+size>len(bsp):
        raise ValueError('BSP lump outside archive member')
    return memoryview(bsp)[offset:offset+size]

def surfaces(bsp):
    if bsp[:4]!=b'RBSP':
        raise ValueError('Expected Jedi Academy RBSP')
    shaders,surfaces=(lump(bsp,n) for n in BSP_PARTS)
    if len(shaders)%SHADER_SIZE or len(surfaces)%SURFACE_SIZE:
        raise ValueError('Invalid RBSP structure sizes')
    names=[]
    for offset in range(0,len(shaders),SHADER_SIZE):
        name=bytes(shaders[offset:offset+64]).split(b'\0',1)[0].decode('latin1').lower()
        flags=struct.unpack_from('<I',shaders,offset+64)[0]
        names.append((name,flags))
    counts=Counter()
    for offset in range(0,len(surfaces),SURFACE_SIZE):
        shader,_,kind,_,verts,_,indexes=struct.unpack_from('<7i',surfaces,offset)
        if kind not in (1,2,3) or verts<3 or (kind==3 and indexes<3):
            continue
        name,flags=names[shader]
        if not flags&NODRAW:
            counts[name]+=1
    return counts

def stage_status(stage):
    refs=stage['textures'].values()
    if not refs:
        return 'no_image_stage'
    if all(value in AUTHORED for value in refs):
        return 'map_data_present'
    if any(value in AUTHORED for value in refs):
        return 'some_map_data'
    if 'explicit_map_unresolved' in refs or 'source_unresolved' in refs:
        return 'unresolved_reference'
    if 'scalar_only' in refs:
        return 'has_scalar'
    return 'no_map_data'

def verdict(name, inventory, exceptions):
    defs=inventory['shaders'].get(name,[])
    if defs:
        if all(d['kind'] in SPECIAL for d in defs):
            return 'special_pass'
        if len(defs)>1:
            return 'duplicate_definition'
        d=defs[0]
        if d['status'] in STAGE_REVIEW:
            return 'stage_review'
        stages=[s for s in d['stages'] if s['role']=='lit_candidate']
        map_stages=[s for s in stages if any(tex not in exceptions for tex in s['textures'])]
        if not map_stages:
            return 'stage_review'
        if all(stage_status(s)=='map_data_present' for s in map_stages):
            return 'map_data_present'
        if any(stage_status(s) in ('map_data_present','some_map_data') for s in map_stages):
            return 'partial_map_data'
        if any(stage_status(s)=='unresolved_reference' for s in map_stages):
            return 'unresolved_reference'
        if all(stage_status(s)=='has_scalar' for s in map_stages):
            return 'has_scalar'
        return 'no_map_data'
    if name in exceptions or any(name.startswith(prefix) for prefix in ('textures/common/','textures/skies/','textures/flares/')):
        return 'special_or_implicit_review'
    texture=inventory['textures'].get(name,{})
    status=texture.get('status')
    if status in AUTHORED:
        return 'map_data_present'
    if status=='missing':
        return 'no_map_data'
    return 'implicit_source_unresolved'

def main():
    p=argparse.ArgumentParser()
    p.add_argument('install',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--report',type=Path)
    args=p.parse_args()
    base=args.install/'base'
    after=json.loads((args.out/'after/coverage.json').read_text(encoding='utf-8'))
    exceptions=json.loads((args.out/'renderer-exceptions.json').read_text(encoding='utf-8'))
    packs=[ZipFile(base/f'assets{i}.pk3') for i in range(4)]
    maps={name:z for z in packs for name in z.namelist() if re.fullmatch(r'maps/(?:mp/)?[^/]+\.bsp',name,re.I)}
    counts=defaultdict(Counter)
    detail=defaultdict(dict)
    for name,z in sorted(maps.items()):
        mode='mp_static' if name.lower().startswith('maps/mp/') else 'sp_static'
        for shader,count in surfaces(z.read(name)).items():
            status=verdict(shader,after,exceptions)
            counts[mode][status]+=count
            bucket=detail[mode].setdefault(shader,dict(status=status,maps={}))
            bucket['maps'][name]=count
    result=dict(map_count=len(maps),counts={k:dict(v) for k,v in counts.items()},shaders=detail)
    destination=args.report or args.out/'full-check'/'bsp-draw-audit.json'
    destination.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='shaders'},indent=2))

if __name__=='__main__':
    main()
