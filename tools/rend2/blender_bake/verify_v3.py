"""Validate real packaged files and HDR readback in Blender."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import bpy
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inventory import OUT,bsp_lumps


def main():
    out=OUT/'v3';package=out/'zzzz_kor1_cycles_v3.pk3'
    original=(out/'inputs/maps/kor1.bsp').read_bytes()
    with zipfile.ZipFile(package) as z:
        assert z.testzip() is None
        names=z.namelist();assert len(names)==len(set(n.lower() for n in names))
        assert [n for n in names if n.endswith('.bsp')]==['maps/kor1.bsp']
        patched=z.read('maps/kor1.bsp')
        manifest=json.loads(z.read('maps/kor1/lighting/manifest.json'))
        sources=json.loads(z.read(manifest['sources']))
        hdr_names=[n for n in names if n.endswith('.hdr')]
        assert len(hdr_names)==96
        for name in hdr_names:
            assert z.read(name)==(out/'mod/base'/name).read_bytes(),name
        for record in manifest['material_files']:
            assert hashlib.sha256(z.read(record['path'])).hexdigest()==record['sha256']
        assert 'docs/kor1_cycles_v3_runtime.md' in names
        assert len(sources['sources'])>=300
    a,b=bsp_lumps(original),bsp_lumps(patched)
    assert len(b[14])==48*128*128*3
    movers=set(manifest['mover_surface_indices'])
    for i in range(18):
        if i not in (13,14):assert a[i]==b[i],i
    for p in range(0,len(a[13]),148):
        for lo,hi in ((0,28),(32,36),(52,148)):
            assert a[13][p+lo:p+hi]==b[13][p+lo:p+hi]
        old_index,=struct.unpack_from('<i',a[13],p+36)
        new_index,=struct.unpack_from('<i',b[13],p+36)
        assert new_index==old_index+(24 if p//148 in movers and old_index>=0 else 0)
    direct=np.load(out/'kor1_direct_atlas.npy');indirect=np.load(out/'kor1_indirect_atlas.npy')
    full=np.load(out/'kor1_lightmap_atlas.npy');mask=np.load(out/'mover_fallback_mask.npy')
    assert np.isfinite(full).all() and np.isfinite(direct).all() and np.isfinite(indirect).all()
    residual=np.abs(full[:,:,:3]-direct[:,:,:3]-indirect[:,:,:3])
    assert float(residual[~mask].max())<1e-4
    assert mask.sum()>0 and manifest['mover_fallback_pixels']==int(mask.sum())
    errors=[];tile=manifest['tile_size'];columns=full.shape[1]//tile
    for label,data,path_format in (('full',full,'maps/kor1/lm_%04d.hdr'),
                                  ('direct',direct,'maps/kor1/lighting/direct_%04d.hdr'),
                                  ('indirect',indirect,'maps/kor1/lighting/indirect_%04d.hdr')):
        for i in range(48 if label=='full' else 24):
            path=out/'mod/base'/(path_format%i)
            im=bpy.data.images.load(str(path),check_existing=False)
            assert tuple(im.size)==(tile,tile)
            values=np.array(im.pixels[:],np.float32).reshape(tile,tile,4)
            y,x=i//columns*tile,i%columns*tile
            want=data[y:y+tile,x:x+tile,:3]
            error=float(np.max(np.abs(values[:,:,:3]-want))/max(float(want.max()),1e-6))
            assert error<.012,(label,i,error)
            errors.append(error);bpy.data.images.remove(im)
    report=dict(status='passed',package=str(package),entries=len(names),one_map='kor1',
        bsp_geometry_collision_entities_primary_uvs='byte-identical; lighting/style fields changed',
        hdr_pages_checked=96,max_hdr_relative_peak_error=max(errors),
        packaged_hdr_bytes='identical to validated readback files',
        diffuse_layer_additivity_error=float(residual[~mask].max()),
        material_files_verified=len(manifest['material_files']),source_records=len(sources['sources']),
        excluded_mover_models=len(manifest['mover_model_ids']),mover_fallback_pixels=int(mask.sum()),
        view_dependent_lobes_baked=manifest['view_dependent_lobes_baked'],
        renderer_implementation='documented, not changed by this task',
        game_runtime='not exercised by file/HDR validation')
    assert not report['view_dependent_lobes_baked']
    (out/'verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__':main()
