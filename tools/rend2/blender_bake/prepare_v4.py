"""Build a separate quality scene from v3; source positions remain automatic."""
import json
from pathlib import Path
import shutil
import sys
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inventory import OUT
from build_scene import SCALE,configure_cycles,present_scene,camera,log
from run_cycles import subset_object

dest=OUT/'v4';dest.mkdir(exist_ok=True)
(dest/'inputs/maps').mkdir(parents=True,exist_ok=True)
shutil.copy2(OUT/'v3/inputs/maps/kor1.bsp',dest/'inputs/maps/kor1.bsp')
shutil.copy2(OUT/'inventory.json',dest/'inventory.json')
report={'version':4,'lights':[],'closed_refractors':[],'bevels_bypassed':0,
        'source_positions':'Authored lights and texture-weighted centroids of existing flames only',
        'calibration':'Explicit relative radiometric assumptions, not measured photometry'}

# A glass-caustic receiver cannot use Cycles' Bevel node (documented MNEE limit).
for material in bpy.data.materials:
    if not material.use_nodes:continue
    nodes,links=material.node_tree.nodes,material.node_tree.links
    for node in list(nodes):
        if node.type!='BEVEL':continue
        source=node.inputs['Normal'].links[0].from_socket if node.inputs['Normal'].is_linked else None
        for link in list(node.outputs[0].links):
            target=link.to_socket;links.remove(link)
            if source:links.new(source,target)
        nodes.remove(node);report['bevels_bypassed']+=1

# Replace high-variance crossed luminous cards by a finite spherical source.
# Keep their image visible to camera/reflection rays, without a second GI source.
for ob in list(bpy.context.scene.objects):
    if not ob.name.startswith('FX_fire_'):continue
    material=ob.material_slots[0].material
    if not material.use_nodes:continue
    material=material.copy();ob.material_slots[0].link='OBJECT';ob.material_slots[0].material=material
    nodes,links=material.node_tree.nodes,material.node_tree.links
    emission=next(n for n in nodes if n.type=='EMISSION')
    texture=next(n.image for n in nodes if n.type=='TEX_IMAGE' and n.image)
    px=np.array(texture.pixels[:],np.float32).reshape(texture.size[1],texture.size[0],4)
    lum=px[:,:,:3]@np.array([.2126,.7152,.0722])
    mean=px[:,:,:3].mean(axis=(0,1));color=mean/max(float(mean.max()),1e-6)
    yy=np.arange(texture.size[1],dtype=np.float32)[:,None]+.5
    centroid_v=float((lum*yy).sum()/max(float(lum.sum())*texture.size[1],1e-6))
    center=ob.matrix_world@Vector((0,0,-10+28*centroid_v))
    power=float(ob.get('source_power_watts',0))
    if power>0:
        data=bpy.data.lights.new('V4 flame sphere '+ob.name,'POINT')
        data.color=tuple(color);data.energy=power/max(float(color@np.array([.2126,.7152,.0722])),1e-6)
        data.shadow_soft_size=.12;data.cycles.is_caustics_light=True
        light=bpy.data.objects.new(data.name,data);bpy.context.scene.collection.objects.link(light);light.location=center
        light['source_fire']=ob.name;light['legacy_scalar_flux']=power
        report['lights'].append(dict(id=light.name,fire=ob.name,position_metres=list(center),
            power_watts=data.energy,color=color.tolist(),radius_metres=.12,
            policy='Finite spherical approximation to flame volume; preserves v3 luminance-weighted source budget'))
    path=nodes.new('ShaderNodeLightPath')
    visible=nodes.new('ShaderNodeMath');visible.operation='MAXIMUM'
    links.new(path.outputs['Is Camera Ray'],visible.inputs[0]);links.new(path.outputs['Is Glossy Ray'],visible.inputs[1])
    transmitted=nodes.new('ShaderNodeMath');transmitted.operation='MAXIMUM'
    links.new(visible.outputs[0],transmitted.inputs[0]);links.new(path.outputs['Is Transmission Ray'],transmitted.inputs[1])
    no_diffuse=nodes.new('ShaderNodeMath');no_diffuse.operation='COMPARE'
    no_diffuse.name='V4 no diffuse ancestor';no_diffuse.inputs[1].default_value=0;no_diffuse.inputs[2].default_value=.1
    links.new(path.outputs['Diffuse Depth'],no_diffuse.inputs[0])
    guard=nodes.new('ShaderNodeMath');guard.operation='MULTIPLY'
    links.new(transmitted.outputs[0],guard.inputs[0]);links.new(no_diffuse.outputs[0],guard.inputs[1])
    gain=nodes.new('ShaderNodeMath');gain.operation='MULTIPLY'
    gain.inputs[0].default_value=emission.inputs['Strength'].default_value
    links.new(guard.outputs[0],gain.inputs[1]);links.new(gain.outputs[0],emission.inputs['Strength'])
    if hasattr(material.cycles,'sample_as_light'):material.cycles.sample_as_light='NONE'
    ob['v4_visual_emission_only']=True

# One global contrast policy; no location-specific light placement or cookies.
world=bpy.context.scene.world
world.node_tree.nodes['Background'].inputs['Strength'].default_value=.175
for ob in bpy.context.scene.objects:
    if ob.type!='LIGHT':continue
    ob.data.cycles.is_caustics_light=True
    keys=json.loads(ob.get('source_keys','{}'))
    if keys.get('groupname')=='ambient' and not ob.hide_render:ob.data.energy*=.25
report['lighting_policy']={'sky_strength':.175,'sun_to_sky_ratio':16,
    'unmatched_legacy_ambient_fraction_of_original':.05,
    'sun_direction_and_energy':'unchanged from detected v2 Sun'}

# Only the closed BSP crystal can be trusted as a refractive volume.
world_ob=bpy.context.scene.objects['worldspawn']
indices=[p.index for p in world_ob.data.polygons if 'env_crystal' in world_ob.data.materials[p.material_index].name]
if indices:
    caster=subset_object(world_ob,indices,'V4 closed BSP crystal')
    caster.modifiers.clear();caster.cycles.is_caustics_caster=True
    for p in caster.data.polygons:p.use_smooth=True
    remaining=subset_object(world_ob,[p.index for p in world_ob.data.polygons if p.index not in set(indices)],'V4 static world')
    world_ob.hide_render=True;world_ob['v4_superseded']=True
    report['closed_refractors'].append(caster.name)
for ob in bpy.context.scene.objects:
    if ob.type=='MESH' and not ob.hide_render and not ob.cycles.is_caustics_caster:
        ob.cycles.is_caustics_receiver=True
scene=configure_cycles(256)
scene.cycles.caustics_reflective=False;scene.cycles.caustics_refractive=True
scene.cycles.transmission_bounces=8
scene['v4_quality_policy']='Per-page high-sample bake; isolated UV-chart OIDN; macro receiver normals'
camera('04 - grate', (160,-250,-2990),(224,-32,-3144))
camera('05 - crystal', (570,250,-1780),(643,390,-1840))
present_scene();bpy.ops.file.pack_all()
(dest/'scene-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
bpy.ops.wm.save_as_mainfile(filepath=str(dest/'kor1_quality.blend'))
log('V4: %d finite flame sources; %d closed caustic casters'%(len(report['lights']),len(report['closed_refractors'])))
