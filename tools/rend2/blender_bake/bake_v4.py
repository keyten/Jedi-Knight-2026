"""Resumable, page-sized Cycles bake; high-frequency shading stays in runtime."""
import argparse
import json
from pathlib import Path
import sys
import time
import bpy
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inventory import OUT
from build_scene import configure_cycles,log
from run_cycles import receivers


def main():
    p=argparse.ArgumentParser();p.add_argument('--tile',type=int,default=1024)
    p.add_argument('--samples',type=int,default=1024);p.add_argument('--seed',type=int,default=19)
    p.add_argument('--pages',default=','.join(map(str,range(24))))
    p.add_argument('--caustics',choices=('off','roi-base','roi-on'),default='off')
    a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);out=OUT/'v4'
    suffix='' if a.caustics=='off' else '_'+a.caustics
    dest=out/('bake_%d_%d_seed%d%s'%(a.tile,a.samples,a.seed,suffix));dest.mkdir(exist_ok=True)
    scene=configure_cycles(a.samples);scene.cycles.seed=a.seed
    scene.cycles.use_denoising=False;scene.cycles.adaptive_threshold=.003
    scene.cycles.adaptive_min_samples=64
    scene.cycles.transmission_bounces=8
    for ob in list(scene.objects):
        if ob.get('v4_superseded'):
            mesh=ob.data;bpy.data.objects.remove(ob,do_unlink=True)
            if mesh.users==0:bpy.data.meshes.remove(mesh)
    enabled=a.caustics=='roi-on'
    scene.cycles.caustics_reflective=False;scene.cycles.caustics_refractive=enabled
    caster=next((o for o in scene.objects if o.name=='V4 closed BSP crystal'),None)
    for ob in scene.objects:
        if ob.type=='LIGHT':ob.data.cycles.is_caustics_light=enabled
        elif ob.type=='MESH':ob.cycles.is_caustics_caster=enabled and ob==caster
        if ob.get('v4_visual_emission_only'):
            mat=ob.material_slots[0].material;nodes,links=mat.node_tree.nodes,mat.node_tree.links
            if nodes.get('V4 no diffuse ancestor') is None:
                # Upgrade retained trial scenes too. A diffuse path followed by
                # glass is still GI: the visual flame must not duplicate its proxy.
                emission=next(n for n in nodes if n.type=='EMISSION')
                old=emission.inputs['Strength'].links[0].from_socket
                path=next(n for n in nodes if n.type=='LIGHT_PATH')
                check=nodes.new('ShaderNodeMath');check.operation='COMPARE';check.name='V4 no diffuse ancestor'
                check.inputs[1].default_value=0;check.inputs[2].default_value=.1
                links.new(path.outputs['Diffuse Depth'],check.inputs[0])
                gain=nodes.new('ShaderNodeMath');gain.operation='MULTIPLY'
                links.new(old,gain.inputs[0]);links.new(check.outputs[0],gain.inputs[1])
                links.new(gain.outputs[0],emission.inputs['Strength'])
    if a.caustics=='roi-on':
        # Retain a reviewable PBR scene with the final visual-emission guard,
        # before temporarily simplifying its receiver shading for transport.
        bpy.ops.wm.save_as_mainfile(filepath=str(out/'kor1_quality_final.blend'))
    # 8 mm relief and texture-scale normal variations are below LM texel size.
    # Transport coefficients should describe macro geometry; runtime handles
    # detail normals with directional direct/specular and later directional GI.
    for m in bpy.data.materials:
        if not m.use_nodes:continue
        # This affects only the temporary transport scene, not exported PBR maps.
        # Crystal has no texture normal/displacement, so its actual mesh normals
        # remain available to the refractive solver.
        for n in m.node_tree.nodes:
            if n.type=='BSDF_PRINCIPLED':
                for link in list(n.inputs['Normal'].links):m.node_tree.links.remove(link)
            if n.type=='OUTPUT_MATERIAL':
                for link in list(n.inputs['Displacement'].links):m.node_tree.links.remove(link)
    for ob in scene.objects:
        if ob.get('v3_moving_receiver'):ob.hide_render=True
        for mod in ob.modifiers:
            if mod.name.startswith('v3 static relief'):mod.show_render=False
    predicate=None
    if a.caustics!='off':
        coords=np.array([caster.matrix_world@v.co for v in caster.data.vertices],np.float32)
        center=(coords.min(axis=0)+coords.max(axis=0))*.5
        def predicate(ob,poly):
            xyz=np.array([ob.matrix_world@ob.data.vertices[v].co for v in poly.vertices],np.float32)
            closest=np.maximum(xyz.min(axis=0),np.minimum(center,xyz.max(axis=0)))
            return float(np.linalg.norm(closest-center))<8
    originals,temporary,targets=receivers(predicate)
    image=bpy.data.images.new('V4 page target',width=a.tile,height=a.tile,float_buffer=True,alpha=True)
    image.colorspace_settings.name='Non-Color'
    for mat in {m for ob in targets for m in ob.data.materials}:
        for n in mat.node_tree.nodes:n.select=False
        n=mat.node_tree.nodes.new('ShaderNodeTexImage');n.image=image;n.select=True
        mat.node_tree.nodes.active=n
    bpy.ops.object.select_all(action='DESELECT')
    for ob in targets:ob.hide_set(False);ob.select_set(True)
    bpy.context.view_layer.objects.active=targets[0]
    if len(targets)>1:bpy.ops.object.join()
    target=targets[0]
    if enabled:
        assert caster not in originals and not caster.hide_render,'Refractor must remain an independent visible caster'
        assert target.cycles.is_caustics_receiver and not target.cycles.is_caustics_caster,'Joined bake mesh must receive shadow caustics'
    uv=target.data.uv_layers.new(name='V4_page')
    values=np.empty(len(target.data.loops)*2,np.float32)
    target.data.uv_layers['LightmapUV'].data.foreach_get('uv',values)
    global_uv=values.reshape(-1,2)*8
    chosen_pages=[int(s) for s in a.pages.split(',')]
    if a.caustics!='off':
        centers=np.array([global_uv[list(poly.loop_indices)].mean(axis=0) for poly in target.data.polygons])
        present={int(np.floor(c[0]))+8*int(np.floor(c[1])) for c in centers}
        chosen_pages=[p for p in chosen_pages if p in present]
    scene.render.bake.use_selected_to_active=False;scene.render.bake.use_clear=True
    scene.render.bake.margin=0
    results=[]
    for page in chosen_pages:
        page_uv=global_uv-np.array([page%8,page//8],np.float32)
        uv.data.foreach_set('uv',page_uv.ravel())
        for label,filter_ in (('direct',{'DIRECT'}),('indirect',{'INDIRECT'})):
            path=dest/('%s_raw_%04d.npy'%(label,page))
            if path.exists():
                cached=None
                try:
                    cached=np.load(path,mmap_mode='r')
                    valid=cached.shape==(a.tile,a.tile,4) and bool(np.isfinite(cached).all())
                except (OSError,ValueError):valid=False
                finally:cached=None
                if valid:log('Resume: '+path.name);continue
                log('Replacing incomplete generated page: '+path.name)
            log('V4 bake page %d %s, %d px, %d samples'%(page,label,a.tile,a.samples))
            start=time.time();bpy.ops.object.bake(type='DIFFUSE',pass_filter=filter_,uv_layer='V4_page')
            pixels=np.array(image.pixels[:],np.float32).reshape(a.tile,a.tile,4)
            if not np.isfinite(pixels).all():raise RuntimeError('Nonfinite bake')
            np.save(path,pixels)
            results.append(dict(page=page,pass_=label,seconds=time.time()-start,maximum=float(pixels[:,:,:3].max())))
            (dest/'progress.json').write_text(json.dumps(results,indent=2))
    report=dict(tile_size=a.tile,samples=a.samples,seed=a.seed,pages=chosen_pages,
        passes='DIFFUSE direct and indirect, no COLOR/GLOSSY/EMIT/TRANSMISSION',
        macro_normals=True,micro_height_baked=False,caustics=a.caustics,
        denoising='Separate island-isolated HDR denoise follows',timings=results)
    (dest/'bake-report.json').write_text(json.dumps(report,indent=2))
    log('V4 raw pages completed: '+str(dest))


if __name__=='__main__':main()
