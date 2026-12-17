"""Dry-stone material refinement and a reviewable static-lighting bake scene.

All detail comes from the supplied PBR maps plus deterministic micro-roughness.
Lighting retains the explicit, uncalibrated radiometric assumptions of v2.
SPDX-License-Identifier: GPL-2.0-or-later
"""
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys
import bpy
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inventory import OUT
from build_scene import SCALE,configure_cycles,present_scene,log

DEST=OUT/'v3'
MOVERS={'func_door','func_static','func_breakable','func_rotating','func_train','func_plat','func_bobbing','func_pendulum'}


def new_image(name,pixels):
    h,w=pixels.shape[:2]
    im=bpy.data.images.new(name,width=w,height=h,alpha=True)
    im.colorspace_settings.name='Non-Color';im.alpha_mode='CHANNEL_PACKED'
    im.pixels.foreach_set(pixels.astype(np.float32).ravel())
    im.pack();return im


def save_asset(image,name):
    path=DEST/'mod/base'/name
    path.parent.mkdir(parents=True,exist_ok=True)
    image.filepath_raw=str(path)
    ext=path.suffix.lower()
    image.file_format={'.tga':'TARGA_RAW','.jpg':'JPEG','.jpeg':'JPEG','.png':'PNG'}[ext]
    image.save();return path


def stone_name(name):
    return (name.startswith('textures/korriban/') and not any(s in name for s in ('lava','env_crystal','chain','banner'))
            or name.startswith(('textures/h_evil/evil_rock','textures/yavin/dugdirt','textures/yavin/gardenwall'))
            or name.startswith('models/map_objects/korriban/') and any(s in name for s in ('statue','pillar','coffin')))


def microfield(shape,key):
    seed=int.from_bytes(hashlib.sha256(key.encode()).digest()[:8],'little')
    noise=np.random.default_rng(seed).standard_normal(shape).astype(np.float32)
    for _ in range(2):
        noise=(noise+np.roll(noise,1,0)+np.roll(noise,-1,0)+np.roll(noise,1,1)+np.roll(noise,-1,1))*.2
    noise/=max(float(noise.std())*2.5,1e-6)
    return np.clip(noise,-1,1)


def refine():
    previous=json.loads((OUT/'lookdev/lookdev-report.json').read_text(encoding='utf-8'))
    source_by_material={r['material']:r for r in previous['materials']}
    records=[];done_images={};height_materials=set()
    for mat in bpy.data.materials:
        rec=source_by_material.get(mat.name)
        if not rec or not rec.get('packed') or not mat.use_nodes:continue
        nodes,links=mat.node_tree.nodes,mat.node_tree.links
        tech=next(n for n in nodes if n.name=='PBR roughness metalness occlusion')
        old=tech.image
        is_stone=stone_name(mat.name)
        name=rec['packed']
        key=(name,is_stone)
        if key not in done_images:
            px=np.array(old.pixels[:],np.float32).reshape(old.size[1],old.size[0],4)
            original_mean=float(px[:,:,0].mean())
            if is_stone:
                noise=microfield(px.shape[:2],name)
                px[:,:,0]=np.clip(.55+.32*px[:,:,0]+.045*noise,.55,.91)
            im=new_image('v3 '+old.name,px)
            save_asset(im,name)
            done_images[key]=(im,original_mean,float(px[:,:,0].mean()))
        image,before,after=done_images[key];tech.image=image
        height=None
        if is_stone and rec.get('normal'):
            normal_tex=next(n for n in nodes if n.name=='PBR normal source')
            original_normal=normal_tex.image
            nkey=(rec['normal'],'detail')
            if nkey not in done_images:
                npix=np.array(original_normal.pixels[:],np.float32).reshape(original_normal.size[1],original_normal.size[0],4)
                noise=microfield(npix.shape[:2],rec['normal'])
                gy,gx=np.gradient(noise)
                nx=npix[:,:,0]*2-1-.035*gx
                ny=npix[:,:,1]*2-1+.035*gy # source uses DirectX green.
                nz=np.sqrt(np.maximum(1-nx*nx-ny*ny,.001))
                npix[:,:,:3]=np.stack((nx,ny,nz),axis=-1)*.5+.5
                normal=new_image('v3 '+original_normal.name,npix)
                save_asset(normal,rec['normal']);done_images[nkey]=normal
            normal_tex.image=done_images[nkey]
            if '_nh.' in rec['normal']:
                raw=np.array(original_normal.pixels[:],np.float32).reshape(original_normal.size[1],original_normal.size[0],4)[:,:,3]
                lo,hi=np.percentile(raw,[2,98])
                if hi-lo>.005:
                    # Bound relief to 8 mm, only inward. The original height is
                    # retained in the runtime _nh; the normalization is declared.
                    normalize=nodes.new('ShaderNodeMapRange')
                    normalize.name='v3 bounded stone height'
                    normalize.inputs['From Min'].default_value=float(lo)
                    normalize.inputs['From Max'].default_value=float(hi)
                    normalize.clamp=True
                    links.new(normal_tex.outputs['Alpha'],normalize.inputs['Value'])
                    displace=nodes.new('ShaderNodeDisplacement');displace.space='WORLD'
                    displace.inputs['Midlevel'].default_value=1
                    displace.inputs['Scale'].default_value=.008
                    links.new(normalize.outputs[0],displace.inputs['Height'])
                    output=next(n for n in nodes if n.type=='OUTPUT_MATERIAL' and n.target in ('ALL','CYCLES'))
                    links.new(displace.outputs[0],output.inputs['Displacement'])
                    mat.cycles.displacement_method='BOTH'
                    height=dict(min=float(lo),max=float(hi),depth_metres=.008)
                    height_materials.add(mat.name)
        # Small rounded highlights; this is a shader approximation, not new BSP
        # bevel geometry. It is never baked as a glossy lobe.
        for bsdf in [n for n in nodes if n.type=='BSDF_PRINCIPLED']:
            if is_stone:
                bevel=nodes.new('ShaderNodeBevel');bevel.samples=3
                bevel.inputs['Radius'].default_value=.002
                if bsdf.inputs['Normal'].is_linked:
                    links.new(bsdf.inputs['Normal'].links[0].from_socket,bevel.inputs['Normal'])
                links.new(bevel.outputs[0],bsdf.inputs['Normal'])
        records.append(dict(material=mat.name,stone=is_stone,roughness_before=before,roughness_after=after,
                            packed=name,normal=rec.get('normal'),height=height))
    # Export the other authored PBR companions used by this map only.
    image_lookup={}
    for mat in bpy.data.materials:
        if mat.use_nodes:
            for n in mat.node_tree.nodes:
                if n.type=='TEX_IMAGE' and n.image:
                    path=n.image.filepath.replace('\\','/').lower()
                    for marker in ('/textures/','/models/'):
                        at=path.find(marker)
                        if at>=0:image_lookup[path[at+1:]]=n.image
    exported=[]
    for rec in previous['materials']:
        for kind in ('color','normal','packed'):
            name=rec.get(kind)
            if not name:continue
            target=DEST/'mod/base'/name
            if not target.exists():
                im=image_lookup.get(name)
                if im is None:raise RuntimeError('Missing PBR companion '+name)
                save_asset(im,name)
            exported.append(name)
    modified=[]
    for ob in bpy.context.scene.objects:
        if ob.type=='MESH' and any(m and m.name in height_materials for m in ob.data.materials):
            # Fixed subdivision gives camera-independent bake geometry. Unlike
            # adaptive subdivision it can also be used by texture baking.
            sub=ob.modifiers.new('v3 static relief subdivision','SUBSURF')
            sub.subdivision_type='SIMPLE';sub.levels=2;sub.render_levels=2
            modified.append(ob.name)
    return dict(materials=records,pbr_files=sorted(set(exported)),relief_objects=modified,
                relief_policy='8 mm bounded inward Cycles displacement, fixed simple subdivision level 2; runtime heightfield/POM required for matching parallax',
                bevel_policy='2 mm Cycles shader bevel, approximation; not BSP geometry')


def main():
    DEST.mkdir(exist_ok=True);(DEST/'inputs/maps').mkdir(parents=True,exist_ok=True)
    shutil.copy2(OUT/'inputs/maps/kor1.bsp',DEST/'inputs/maps/kor1.bsp')
    shutil.copy2(OUT/'inventory.json',DEST/'inventory.json')
    report=refine()
    movers=[]
    for ob in bpy.context.scene.objects:
        classname=str(ob.get('classname',''))
        if classname in MOVERS or ob.parent and str(ob.parent.get('classname','')) in MOVERS:
            ob['v3_moving_receiver']=True;ob.hide_render=True
            if ob.type=='MESH':movers.append(dict(name=ob.name,classname=classname,mesh=ob.data.name))
    report['excluded_movers']=movers
    report['radiometry']='Cycles radiometric parameter units; inherited legacy-to-watts conversion and LDR solar amplitude are explicitly assumed, not measured'
    report['dynamic_policy']='No actors/movers, glossy, transmission, emission surface color, bloom, exposure or animation frames in diffuse lightmaps'
    scene=configure_cycles(128);scene.cycles.feature_set='EXPERIMENTAL'
    scene.cycles.caustics_reflective=False;scene.cycles.caustics_refractive=False
    scene['experiment']='kor1 v3: dry stone, bounded relief, split diffuse bake'
    scene['v3_package']=str(DEST/'zzzz_kor1_cycles_v3.pk3')
    present_scene();bpy.ops.file.pack_all()
    (DEST/'material-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    bpy.ops.wm.save_as_mainfile(filepath=str(DEST/'kor1_refined.blend'))
    log('Refined %d materials; relief on %d meshes; excluded %d moving meshes'%(len(report['materials']),len(report['relief_objects']),len(movers)))


if __name__=='__main__':main()
