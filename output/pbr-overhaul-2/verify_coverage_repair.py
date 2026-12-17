"""Require concrete runtime receipts before accepting the coverage patch."""
import argparse
import json
from pathlib import Path
import re
from zipfile import ZipFile

from verify_coverage import sha

SHIP='models/map_objects/danger/ship_item01'
BONES='models/map_objects/rocky_ruins/bone_pile_flesh'
TAUNTAUN='models/players/tauntaun/tauntaun_teeth_strap'
EWEB='models/map_objects/hoth/e_web_bmerge'
BLASTER='models/weapons2/blaster_pistol/blaster_pistol_inview_alpha'
LAVA='textures/common/lav1'
ROCK='textures/common/lrock2'
SAND='textures/danger/sand_blend'

def recorded(receipts,scene,shader,diffuse,path=None,drawn=False):
    token=re.compile(r'(?<!\S)'+re.escape(shader)+r'\s+authored:\S+')
    target='(map '+(path or diffuse+'_rmo')+'_ORMS)'
    relevant=[line for line in receipts[scene] if token.search(line) and target in line]
    if drawn:
        relevant=[line for line in relevant if re.search(r'\*\s+'+re.escape(shader)+r'\s',line)]
    if not relevant:
        raise ValueError(f'Missing {"drawn " if drawn else "registered "}RMO evidence in {scene}: {shader}')
    if any(re.search(r'(?<!\S)'+re.escape(shader)+r'\s+GOURAUD\s',line)
           for line in receipts[scene]):
        raise ValueError(f'Unexpected Gouraud receipt in {scene}: {shader}')
    return relevant[0]

def main():
    p=argparse.ArgumentParser()
    p.add_argument('original',type=Path)
    p.add_argument('older_candidate',type=Path)
    p.add_argument('repaired',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('run',type=Path)
    args=p.parse_args()
    older=json.loads((args.out/'full-check/repair-runtime-release.json').read_text(encoding='utf-8'))
    current=json.loads((args.out/'full-check/repair-runtime-explicit.json').read_text(encoding='utf-8'))
    console=(args.run/'home/base/qconsole.log').read_text(encoding='utf-8',errors='replace')
    assert 'OVERHAUL_DONE' in console
    assert not re.search(r'WARNING:.*(?:missing (?:opening|closing) brace|emissiveMap|alphaFunc)|GLSL shader (?:compile|link) error',
                         console,re.I)
    assert sha(args.repaired)==sha(args.run/'base'/args.repaired.name)
    with ZipFile(args.original) as old, ZipFile(args.older_candidate) as intermediate, ZipFile(args.repaired) as final:
        d=json.loads(final.read('pbr_sources/manifest.json'))
        alias=d['textures'][BLASTER]['rmo_path'][:-4]
        shared=set(intermediate.namelist()) & set(final.namelist())
        byte_diffs={n for n in shared if intermediate.getinfo(n).CRC!=final.getinfo(n).CRC}
        if byte_diffs!={'shaders/weapons.mtr','pbr_sources/manifest.json'} or (
                set(final.namelist())-set(intermediate.namelist())!={alias+'.png'}) or (
                set(intermediate.namelist())-set(final.namelist())!={BLASTER+'_rmo.png'}):
            raise ValueError(f'Unexpected differences from the previous hidden-SP candidate: {byte_diffs}')
        existing=set(old.namelist())
        touched={n for n in existing if n not in final.namelist() or old.getinfo(n).CRC!=final.getinfo(n).CRC}
        repair=d['coverage_repair']
        allowed={name for row in d['textures'].values() if row.get('method') in ('reviewed_ship_atlas_regions','reviewed_tissue_regions',
                                       'reviewed_teeth_atlas','stock_specular_mask','reviewed_lava_regions')
                 for name in row['output']}
        allowed|={'shaders/danger.mtr','shaders/rocky_ruin.mtr','shaders/siege.mtr','shaders/players.mtr',
                  'shaders/models.mtr','shaders/weapons.mtr','pbr_sources/manifest.json'}
        assert touched<=allowed,(touched-allowed)
        assert final.testzip() is None
    proof={
        'ship_cutout_drawn':recorded(older,'t1_danger',SHIP,SHIP,drawn=True),
        'bone_cutout_drawn':recorded(older,'t2_rancor',BONES,BONES,drawn=True),
        'sand_drawn':recorded(older,'t1_danger','textures/danger/terrain_1',SAND,drawn=True),
        'rock_drawn_in_sp_fixture':recorded(current,'pbr_coverage_probe','textures/korterra1/terrain_0',ROCK,drawn=True),
        'lava_drawn_in_sp_fixture':recorded(current,'pbr_coverage_probe','textures/korterra1/terrain_2',LAVA,drawn=True),
        'rock_in_vertex_alpha_transition':recorded(current,'pbr_coverage_probe','textures/korterra1/terrain_0to2',ROCK),
        'lava_in_vertex_alpha_transition':recorded(current,'pbr_coverage_probe','textures/korterra1/terrain_0to2',LAVA),
        'tauntaun_cutout':recorded(current,'hoth3',TAUNTAUN,TAUNTAUN),
        'mount_cutout':recorded(current,'hoth3',EWEB,EWEB),
        'long_name_explicit_rmo':recorded(current,'hoth2',BLASTER,BLASTER,path=alias),
    }
    matching_emission=[line for line in console.splitlines()
        if re.search(r'\btextures/common/lav1_emissive(?:\.png)?(?:\s|$)',line,re.I) and 'Can\'t find' not in line]
    if not matching_emission:
        raise ValueError('The lava emissive image is not present in the hidden SP image list')
    proof['lava_emissive_image']=matching_emission[-1]
    evidence=dict(maps=len(d['textures']),masks=sum('mask' in r for r in d['textures'].values()),sha256=sha(args.repaired),
                  cutouts=repair['cutouts'],proof=proof,soft_alpha_preserved=repair['soft_alpha_preserved'])
    path=args.out/'full-check'/'repair-validation.json'
    path.write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Validated',len(proof),'runtime facts,',evidence['maps'],'maps and',evidence['masks'],'masks')

if __name__=='__main__':
    main()
