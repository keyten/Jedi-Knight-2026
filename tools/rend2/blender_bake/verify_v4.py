"""Validate the delivered archive, not just an intermediate render."""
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

out=OUT/'v4';package=out/'zzzz_kor1_cycles_v4.pk3'
bake=json.loads((out/'bake-report.json').read_text());tile=bake['tile_size']
raw=Path(bake['raw_directory']);caustic=Path(bake['caustic_directory']) if bake.get('caustic_directory') else None
original=(out/'inputs/maps/kor1.bsp').read_bytes()
with zipfile.ZipFile(package) as z:
    assert z.testzip() is None
    names=z.namelist();assert len(names)==len(set(n.lower() for n in names))
    assert [n for n in names if n.endswith('.bsp')]==['maps/kor1.bsp']
    patched=z.read('maps/kor1.bsp');manifest=json.loads(z.read('maps/kor1/lighting/manifest.json'))
    sources=json.loads(z.read(manifest['sources']))
    for record in manifest['material_files']:
        assert hashlib.sha256(z.read(record['path'])).hexdigest()==record['sha256']
    hdr_names=[n for n in names if n.endswith('.hdr')]
    assert len(hdr_names)==(120 if caustic else 96)
    for name in hdr_names:assert z.read(name)==(out/'mod/base'/name).read_bytes()
a,b=bsp_lumps(original),bsp_lumps(patched)
for i in range(18):
    if i not in (13,14):assert a[i]==b[i],i
assert len(b[14])==48*128*128*3
movers=set(manifest['mover_surface_indices'])
for p in range(0,len(a[13]),148):
    for lo,hi in ((0,28),(32,36),(52,148)):assert a[13][p+lo:p+hi]==b[13][p+lo:p+hi]
    old,=struct.unpack_from('<i',a[13],p+36);new,=struct.unpack_from('<i',b[13],p+36)
    assert new==old+(24 if p//148 in movers and old>=0 else 0)
full=np.load(out/'kor1_lightmap_atlas.npy',mmap_mode='r');errors=[];additivity=[]
for page in range(48):
    y,x=page//8*tile,page%8*tile;want=full[y:y+tile,x:x+tile]
    layers=[('maps/kor1/lm_%04d.hdr'%page,want)]
    if page<24:
        direct=np.load(raw/('direct_%04d.npy'%page));indirect=np.load(raw/('indirect_%04d.npy'%page))
        c=np.load(caustic/('caustic_%04d.npy'%page)) if caustic else np.zeros_like(direct)
        additivity.append(float(np.max(np.abs(want[:,:,:3]-direct[:,:,:3]-indirect[:,:,:3]-c[:,:,:3]))))
        layers.extend([('maps/kor1/lighting/direct_%04d.hdr'%page,direct),('maps/kor1/lighting/indirect_%04d.hdr'%page,indirect)])
        if caustic:layers.append(('maps/kor1/lighting/caustic_%04d.hdr'%page,c))
    for path,data in layers:
        im=bpy.data.images.load(str(out/'mod/base'/path),check_existing=False)
        assert tuple(im.size)==(tile,tile)
        values=np.empty((tile,tile,4),np.float32);im.pixels.foreach_get(values.ravel())
        error=float(np.max(np.abs(values[:,:,:3]-data[:,:,:3]))/max(float(data[:,:,:3].max()),1e-6))
        assert error<.012,(path,error);errors.append(error);bpy.data.images.remove(im)
assert max(additivity)<1e-4 and not manifest['view_dependent_lobes_baked']
report=dict(status='passed',one_map='kor1',entries=len(names),hdr_pages_checked=len(errors),
    material_files=len(manifest['material_files']),source_records=len(sources['sources']),
    geometry_collision_entities_primary_uvs='unchanged',lighting_fields='updated; movers remapped to isolated stock fallback',
    max_hdr_relative_peak_error=max(errors),max_layer_additivity_error=max(additivity),
    denoise_island_isolation=manifest['island_isolated_denoising'],tile_size=tile,samples=bake['samples'],
    camera_dependent_lobes_baked=False,renderer_implementation='documented, not part of this package')
(out/'verification.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2),flush=True)
