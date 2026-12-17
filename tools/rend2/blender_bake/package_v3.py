"""Assemble one-map PBR/HDR package, preserving a labelled mover fallback.

Uses Blender's bundled Python/numpy, without starting Blender or the game.
SPDX-License-Identifier: GPL-2.0-or-later
"""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys
import zipfile
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inventory import OUT,bsp_lumps,ROOT

DEST=OUT/'v3'


def encode_ldr(rgb):
    a=np.maximum(rgb*.5,0);a/=np.maximum(a.max(axis=-1,keepdims=True),1)
    a=np.where(a<=.0031308,a*12.92,1.055*a**(1/2.4)-.055)
    return np.uint8(np.clip(np.round(a*255),0,255))


def write_hdr(path,bottom_up):
    rgb=np.maximum(bottom_up[::-1,:,:3],0)
    peak=rgb.max(axis=2)
    mantissa,exponent=np.frexp(peak)
    scale=np.where(peak>1e-32,mantissa*256/np.maximum(peak,1e-32),0)
    rgbe=np.zeros((*peak.shape,4),np.uint8)
    rgbe[:,:,:3]=np.uint8(np.clip(rgb*scale[:,:,None],0,255))
    rgbe[:,:,3]=np.where(peak>1e-32,exponent+128,0).astype(np.uint8)
    h,w=peak.shape
    with path.open('wb') as f:
        f.write(('#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y %d +X %d\n'%(h,w)).encode())
        for row in rgbe:
            f.write(bytes((2,2,w>>8,w&255)))
            for channel in range(4):
                for x in range(0,w,128):
                    block=row[x:x+128,channel].tobytes()
                    f.write(bytes((len(block),)));f.write(block)


def write_tga(path,bottom_up):
    data=encode_ldr(bottom_up[::-1,:,:3]);h,w=data.shape[:2]
    header=struct.pack('<BBBHHBHHHHBB',0,0,2,0,0,0,0,0,w,h,24,0x20)
    path.write_bytes(header+data[:,:,::-1].tobytes())


def mover_mask(original,refinement,tile,columns,shape):
    lumps=bsp_lumps(original);mask=np.zeros(shape,dtype=bool)
    models={int(r['mesh'][1:]) for r in refinement['excluded_movers'] if r['mesh'].startswith('*')}
    surfaces=set()
    for model in models:
        first,count=struct.unpack_from('<ii',lumps[7],model*40+24)
        surfaces.update(range(first,first+count))
    for surface in surfaces:
        p=surface*148
        _,_,kind,fv,nv,fi,ni=struct.unpack_from('<7i',lumps[13],p)
        lm,=struct.unpack_from('<i',lumps[13],p+36)
        if lm<0:continue
        uvs=np.array([struct.unpack_from('<2f',lumps[10],(fv+i)*80+20) for i in range(nv)])
        uvs[:,0]=uvs[:,0]*tile+(lm%columns)*tile
        uvs[:,1]=(1-uvs[:,1])*tile+(lm//columns)*tile
        if ni:
            indices=np.frombuffer(lumps[11],'<i4',ni,fi*4).reshape(-1,3)
        else:
            # Conservative UV rectangle for a patch receiver.
            lo,hi=uvs.min(axis=0),uvs.max(axis=0)
            uvs=np.array([lo,[hi[0],lo[1]],hi,[lo[0],hi[1]]]);indices=np.array([[0,1,2],[0,2,3]])
        for tri in indices:
            a,b,c=uvs[tri]
            x0,y0=np.maximum(np.floor(np.minimum.reduce((a,b,c))).astype(int)-1,0)
            x1,y1=np.minimum(np.ceil(np.maximum.reduce((a,b,c))).astype(int)+1,[shape[1]-1,shape[0]-1])
            if x1<x0 or y1<y0:continue
            xs,ys=np.meshgrid(np.arange(x0,x1+1)+.5,np.arange(y0,y1+1)+.5)
            den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
            if abs(den)<1e-12:continue
            wa=((b[1]-c[1])*(xs-c[0])+(c[0]-b[0])*(ys-c[1]))/den
            wb=((c[1]-a[1])*(xs-c[0])+(a[0]-c[0])*(ys-c[1]))/den
            mask[y0:y1+1,x0:x1+1]|=(wa>=-1e-5)&(wb>=-1e-5)&(wa+wb<=1.00001)
    # Extend one pixel inside each page only; avoid page wrapping.
    for page in range(24):
        y,x=page//columns*tile,page%columns*tile
        part=mask[y:y+tile,x:x+tile].copy();pad=np.pad(part,1)
        mask[y:y+tile,x:x+tile]=np.logical_or.reduce([pad[dy:dy+tile,dx:dx+tile] for dy,dx in ((1,1),(0,1),(2,1),(1,0),(1,2))])
    return mask,sorted(surfaces),sorted(models)


def main():
    bake=json.loads((DEST/'bake-report.json').read_text())
    refinement=json.loads((DEST/'material-report.json').read_text())
    lighting=json.loads((OUT/'lookdev/lookdev-report.json').read_text())
    original=(DEST/'inputs/maps/kor1.bsp').read_bytes();lumps=bsp_lumps(original)
    direct=np.load(DEST/'kor1_direct_atlas.npy');indirect=np.load(DEST/'kor1_indirect_atlas.npy')
    full=direct+indirect;full[:,:,3]=1
    assert np.isfinite(full).all() and np.isfinite(indirect).all()
    tile=bake['tile_size'];columns=full.shape[1]//tile
    original_mover_mask,surfaces,models=mover_mask(original,refinement,tile,columns,full.shape[:2])
    # Keep pre-existing mover lighting only as an explicit compatibility fallback.
    stock=np.frombuffer(lumps[14],np.uint8).reshape(24,128,128,3).astype(np.float32)/255
    stock_linear=np.where(stock<=.04045,stock/12.92,((stock+.055)/1.055)**2.4)*2
    mask=np.zeros(full.shape[:2],dtype=bool)
    ratio=tile//128
    for i,page in enumerate(stock_linear):
        # Give moving receivers independent copies of the original pages.
        # Never overwrite static charts or their padding with legacy fallback.
        alias=i+24;y,x=alias//columns*tile,alias%columns*tile
        full[y:y+tile,x:x+tile,:3]=page[::-1].repeat(ratio,0).repeat(ratio,1)
        mask[y:y+tile,x:x+tile]=True
    np.save(DEST/'mover_original_uv_mask.npy',original_mover_mask)
    np.save(DEST/'mover_fallback_mask.npy',mask)
    np.save(DEST/'kor1_lightmap_atlas.npy',full)
    root=DEST/'mod/base';maps=root/'maps/kor1'
    internal=bytearray()
    for i in range(48):
        y,x=i//columns*tile,i%columns*tile;page=full[y:y+tile,x:x+tile]
        write_hdr(maps/('lm_%04d.hdr'%i),page)
        write_tga(maps/('lm_%04d.tga'%i),page)
        low=page[:,:,:3].reshape(128,ratio,128,ratio,3).mean(axis=(1,3))
        internal.extend(encode_ldr(low)[::-1].tobytes())
    bsp_path=root/'maps/kor1.bsp';patched=bytearray(original)
    surface_start,_=struct.unpack_from('<ii',original,8+13*8)
    moving=set(surfaces)
    for surface in range(len(lumps[13])//148):
        p=surface_start+surface*148;lm,=struct.unpack_from('<i',patched,p+36)
        if lm<0:continue
        patched[p+28:p+32]=bytes((0,255,255,255))
        struct.pack_into('<3i',patched,p+40,-1,-1,-1)
        if surface in moving:struct.pack_into('<i',patched,p+36,lm+24)
    # Append a replacement lighting lump; every other lump's bytes/offset stays.
    start=(len(patched)+3)&~3;patched.extend(b'\0'*(start-len(patched)))
    patched.extend(internal);struct.pack_into('<ii',patched,8+14*8,start,len(internal))
    bsp_path.write_bytes(patched)
    asset_records=[]
    for name in refinement['pbr_files']:
        data=(root/name).read_bytes()
        asset_records.append(dict(path=name,bytes=len(data),sha256=hashlib.sha256(data).hexdigest()))
    manifest=dict(schema='org.openjk.cycles-bake/3',map='kor1',lightmap_pages=48,static_lightmap_pages=24,tile_size=tile,
        normal_uv='original diffuse UV',lightmap_uv='original primary RBSP UV',
        full_layer='maps/kor1/lm_%04d.hdr',direct_layer='maps/kor1/lighting/direct_%04d.hdr',
        indirect_layer='maps/kor1/lighting/indirect_%04d.hdr',
        quantity='Cycles DIFFUSE lighting with COLOR excluded; receiver-material dependent, not lux',
        color_space='linear sRGB/Rec709',base_color_included=False,view_dependent_lobes_baked=False,
        required_hdr_cvars=dict(r_hdr=1,r_floatLightmap=1),
        caustics=False,metres_per_game_unit=.0254,
        compatibility_mode='full diffuse + runtime specular only for sources included in bake',
        preferred_mode='indirect-only + runtime direct diffuse/specular with per-source visibility',
        sun=lighting['sun'],local_light_conversion='legacy light*scale*750*(0.0254^2) Cycles watts; uncalibrated',
        radiometry_status='assumed relative-to-radiometric conversion, not measured photometry',
        fixed_fire_lights=lighting['fixtures'],mover_model_ids=models,mover_surface_indices=surfaces,
        mover_fallback_pixels=int(mask.sum()),mover_fallback_page_offset=24,
        mover_policy='excluded from new static transport; isolated stock full-layer fallback pages 24..47 for legacy clients only; hybrid must shade movers from probes and live lights',
        lightgrid_rebaked=False,vertex_lighting_rebaked=False,
        relief=refinement['relief_policy'],bevel=refinement['bevel_policy'],
        material_files=asset_records,material_overrides=refinement['materials'],
        sources='maps/kor1/lighting/sources.json',documentation='docs/kor1_cycles_v3_runtime.md')
    (maps/'lighting/manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    docdir=root/'docs';docdir.mkdir(exist_ok=True)
    shutil.copy2(ROOT/'docs/rend2-blender-baked-runtime-lighting.md',docdir/'kor1_cycles_v3_runtime.md')
    readme='''kor1 Cycles v3 — experimental one-map diffuse bake

Includes 24 newly baked full HDR/TGA pages plus 24 isolated mover fallback pages,
24 direct and 24 indirect HDR pages, used PBR companions,
material micro-roughness and normal detail, original BSP geometry/collision.
No camera-dependent glossy/specular/transmission/bloom/exposure was baked.

Copy this PK3 into a test mod or GameData/base. Remove the previous kor1 test PK3
while comparing. Enable r_hdr 1 AND r_floatLightmap 1, then restart the renderer
and reload the map after latched changes. Without floatLightmap the loader uses
the internal 128x128 LDR fallback, not the external 256x256 HDR pages.
The optional cfg can be executed with: exec kor1_cycles_v3
It configures existing material/bake switches, not the future hybrid renderer.

Read docs/kor1_cycles_v3_runtime.md and maps/kor1/lighting/manifest.json.
The supplied full layer works with the current external-lightmap loader.
The indirect layer requires the renderer integration described in the document.
Old lightgrid and vertex colors are retained. Moving BSP surfaces have labelled
stock fallback in the full layer; their new direct/indirect was not baked.
Height relief is offline Cycles geometry plus runtime _nh data; exact geometric
parallax/shadow matching requires runtime heightfield/POM support.
Solar and fixture amplitudes are explicit assumptions, not measured lux/candela.
'''
    (root/'kor1_cycles_v3_README.txt').write_text(readme,encoding='utf-8')
    config='''// Compatibility diffuse/PBR preview. Hybrid/source integration is documented separately.
set r_hdr 1
set r_floatLightmap 1
set r_normalMapping 1
set r_specularMapping 1
set r_mapOverBrightBits 1
set r_overBrightBits 0
set r_lightReconUse 0
set r_ssgi 0
set r_weatherWetness 0
// Reload renderer/map manually after changing latched settings.
'''
    (root/'kor1_cycles_v3.cfg').write_text(config,encoding='ascii')
    package=DEST/'zzzz_kor1_cycles_v3.pk3'
    with zipfile.ZipFile(package,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(root.rglob('*')):
            if p.is_file():z.write(p,p.relative_to(root).as_posix())
    result=dict(package=str(package),bytes=package.stat().st_size,
        sha256=hashlib.sha256(package.read_bytes()).hexdigest(),material_files=len(asset_records),
        mover_fallback_pixels=int(mask.sum()),models_excluded=len(models),samples=bake['samples'],
        view_dependent_lobes_baked=False,split_layers=True)
    (DEST/'package-report.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2),flush=True)


if __name__=='__main__':main()
