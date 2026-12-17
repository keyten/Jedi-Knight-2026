"""Assemble the quality bake without touching the earlier v3 result."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys
import zipfile
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inventory import OUT,ROOT,bsp_lumps
from package_v3 import encode_ldr,write_hdr,write_tga


def main():
    p=argparse.ArgumentParser();p.add_argument('--input',required=True,type=Path)
    p.add_argument('--caustics',type=Path);a=p.parse_args()
    caustic_review=None
    if a.caustics:
        review_path=a.caustics/'review.json'
        caustic_review=json.loads(review_path.read_text()) if review_path.exists() else dict(status='unreviewed')
        if caustic_review.get('status')!='accepted':
            print('Experimental caustic layer omitted: '+caustic_review['status'],flush=True)
            a.caustics=None
    folder=a.input.resolve();out=OUT/'v4';root=out/'mod/base';maps=root/'maps/kor1'
    (maps/'lighting').mkdir(parents=True,exist_ok=True)
    if not a.caustics:
        # Repackaging after review must not retain an earlier generated layer.
        for page in range(24):
            stale=maps/'lighting'/('caustic_%04d.hdr'%page)
            if stale.is_file():stale.unlink()
    bake=json.loads((folder/'bake-report.json').read_text());tile=bake['tile_size']
    assert sorted(bake['pages'])==list(range(24))
    denoise=json.loads((folder/'denoise-report.json').read_text())
    refinement=json.loads((OUT/'v3/material-report.json').read_text())
    scene=json.loads((out/'scene-report.json').read_text())
    original=(out/'inputs/maps/kor1.bsp').read_bytes();lumps=bsp_lumps(original)
    models=sorted({int(r['mesh'][1:]) for r in refinement['excluded_movers'] if r['mesh'].startswith('*')})
    surfaces=set()
    for model in models:
        first,count=struct.unpack_from('<ii',lumps[7],model*40+24);surfaces.update(range(first,first+count))
    # Six rows include isolated stock fallback pages 24..47; originals use 8x8 UVs.
    full=np.lib.format.open_memmap(out/'kor1_lightmap_atlas.npy',mode='w+',dtype=np.float32,shape=(tile*6,tile*8,4))
    full[:]=0
    internal=bytearray();metrics=[]
    for page in range(48):
        if page<24:
            direct=np.load(folder/('direct_%04d.npy'%page));indirect=np.load(folder/('indirect_%04d.npy'%page))
            caustic=np.load(a.caustics/('caustic_%04d.npy'%page)) if a.caustics else np.zeros_like(direct)
            rgba=direct+indirect+caustic;rgba[:,:,3]=1
            for label,values in (('direct',direct),('indirect',indirect)):
                write_hdr(maps/'lighting'/('%s_%04d.hdr'%(label,page)),values)
            if a.caustics:write_hdr(maps/'lighting'/('caustic_%04d.hdr'%page),caustic)
        else:
            source=np.frombuffer(lumps[14],np.uint8,(128*128*3),(page-24)*128*128*3).reshape(128,128,3)/255
            linear=np.where(source<=.04045,source/12.92,((source+.055)/1.055)**2.4)*2
            rgba=np.ones((tile,tile,4),np.float32)
            rgba[:,:,:3]=linear[::-1].repeat(tile//128,0).repeat(tile//128,1)
        assert np.isfinite(rgba).all() and float(rgba.min())>=0
        y,x=page//8*tile,page%8*tile;full[y:y+tile,x:x+tile]=rgba
        write_hdr(maps/('lm_%04d.hdr'%page),rgba);write_tga(maps/('lm_%04d.tga'%page),rgba)
        ratio=tile//128;low=rgba[:,:,:3].reshape(128,ratio,128,ratio,3).mean(axis=(1,3))
        internal.extend(encode_ldr(low)[::-1].tobytes())
        metrics.append(dict(page=page,maximum=float(rgba[:,:,:3].max()),mean=float(rgba[:,:,:3].mean())))
    full.flush();del full
    patched=bytearray(original);surface_start,_=struct.unpack_from('<ii',original,8+13*8)
    for sid in range(len(lumps[13])//148):
        at=surface_start+sid*148;lm,=struct.unpack_from('<i',patched,at+36)
        if lm<0:continue
        patched[at+28:at+32]=bytes((0,255,255,255));struct.pack_into('<3i',patched,at+40,-1,-1,-1)
        if sid in surfaces:struct.pack_into('<i',patched,at+36,lm+24)
    start=(len(patched)+3)&~3;patched.extend(b'\0'*(start-len(patched)));patched.extend(internal)
    struct.pack_into('<ii',patched,8+14*8,start,len(internal));(root/'maps/kor1.bsp').write_bytes(patched)
    asset_records=[]
    for name in refinement['pbr_files']:
        target=root/name;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(OUT/'v3/mod/base'/name,target)
        asset_records.append(dict(path=name,sha256=hashlib.sha256(target.read_bytes()).hexdigest()))
    manifest=dict(schema='org.openjk.cycles-bake/4',map='kor1',tile_size=tile,
        lightmap_pages=48,static_lightmap_pages=24,full_layer='maps/kor1/lm_%04d.hdr',
        direct_layer='maps/kor1/lighting/direct_%04d.hdr',indirect_layer='maps/kor1/lighting/indirect_%04d.hdr',
        quantity='Cycles DIFFUSE COLOR excluded, macro geometric normals; material-dependent coefficients',
        color_space='linear sRGB/Rec709',base_color_included=False,view_dependent_lobes_baked=False,
        macro_normals=True,micro_height_baked=False,metres_per_game_unit=.0254,
        samples=bake['samples'],denoising=denoise['filter'],island_isolated_denoising=True,
        padding_texels=denoise['padding_texels'],caustics='Separate local refracted diffuse layer' if a.caustics else False,
        caustic_experiment_review=caustic_review,
        caustic_layer='maps/kor1/lighting/caustic_%04d.hdr' if a.caustics else None,
        caustic_ownership='offline diffuse transport; hybrid must preserve or reproduce the refracted contribution explicitly',
        required_hdr_cvars=dict(r_hdr=1,r_floatLightmap=1),
        source_lighting_policy=scene['lighting_policy'],radiometry_status=scene['calibration'],
        sources='maps/kor1/lighting/sources.json',mover_model_ids=models,mover_surface_indices=sorted(surfaces),
        mover_fallback_page_offset=24,mover_policy='Isolated stock fallback. New hybrid must use live lighting/probes.',
        lightgrid_rebaked=False,vertex_lighting_rebaked=False,
        compatibility_mode='full diffuse plus runtime specular only for baked sources',
        preferred_mode='indirect plus runtime direct diffuse/specular, with separate refracted-transport ownership',
        material_files=asset_records,material_overrides=refinement['materials'],
        documentation='docs/kor1_cycles_v4_quality.md')
    (maps/'lighting/manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    (root/'docs').mkdir(exist_ok=True)
    for source,name in (('docs/rend2-kor1-quality-v4.md','kor1_cycles_v4_quality.md'),
                        ('docs/rend2-blender-baked-runtime-lighting.md','kor1_cycles_runtime.md')):
        shutil.copy2(ROOT/source,root/'docs'/name)
    (root/'kor1_cycles_v4.cfg').write_text('''// Existing compatibility settings, no new hybrid implementation.
set r_hdr 1
set r_floatLightmap 1
set r_normalMapping 1
set r_specularMapping 1
set r_mapOverBrightBits 1
set r_overBrightBits 0
set r_lightReconUse 0
set r_ssgi 0
set r_weatherWetness 0
// Restart renderer and reload map after latched changes.
''',encoding='ascii')
    (root/'kor1_cycles_v4_README.txt').write_text('''kor1 Cycles quality v4
Remove earlier kor1 test PK3s. Put this package in a test mod, exec kor1_cycles_v4,
restart renderer and reload kor1. Both r_hdr 1 and r_floatLightmap 1 are required.
Static diffuse is baked. Specular, animated direct, volumetrics, SH/probes and
the future hybrid renderer remain runtime work. Read the included documentation.
''',encoding='ascii')
    package=out/'zzzz_kor1_cycles_v4.pk3'
    with zipfile.ZipFile(package,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for file in sorted(root.rglob('*')):
            if file.is_file():z.write(file,file.relative_to(root).as_posix())
    result=dict(status='built',package=str(package),bytes=package.stat().st_size,
        sha256=hashlib.sha256(package.read_bytes()).hexdigest(),tile_size=tile,samples=bake['samples'],
        static_pages=24,fallback_pages=24,denoise_filter=denoise['filter'])
    (out/'bake-report.json').write_text(json.dumps(dict(bake,tile_size=tile,count=24,metrics=metrics,
        raw_directory=str(folder),caustic_directory=str(a.caustics.resolve()) if a.caustics else None),indent=2))
    (out/'package-report.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2),flush=True)


if __name__=='__main__':main()
