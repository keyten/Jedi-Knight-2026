"""Source-derived PBR/sun/fixture look development, preserving the first bake.

No per-map light placements, painted cookies or camera-dependent light positions.
Global lighting ratios are artistic assumptions, not recovered photometry.
SPDX-License-Identifier: GPL-2.0-or-later
"""
import argparse
import json
import math
from pathlib import Path
import sys
import zipfile

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from inventory import OUT, BASE, StockVFS
from build_scene import configure_cycles, present_scene, SCALE, log
from lookdev_audit import image_key, PBR_BASE

DEST = OUT / "lookdev"
EXTENSIONS = (".png", ".tga", ".jpg", ".dds")


class PBR:
    def __init__(self):
        self.index, self.archives, self.images = {}, [], {}
        for path in sorted(PBR_BASE.glob("assets8_pbr*.pk3")):
            z = zipfile.ZipFile(path)
            self.archives.append(z)
            for name in z.namelist():
                if not name.endswith("/"):
                    self.index[name.lower()] = (z, name)

    def find(self, stem):
        return next((stem + e for e in EXTENSIONS if stem + e in self.index), None)

    def load(self, name, technical=False):
        if not name:
            return None
        if name in self.images:
            return self.images[name]
        z, member = self.index[name]
        path = DEST / "assets" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(z.read(member))
        im = bpy.data.images.load(str(path), check_existing=True)
        im.alpha_mode = "CHANNEL_PACKED"
        im.colorspace_settings.name = "Non-Color" if technical else "sRGB"
        if max(im.size) > 2048:
            factor = 2048 / max(im.size)
            im.scale(max(1, round(im.size[0] * factor)), max(1, round(im.size[1] * factor)))
        im.pack()
        self.images[name] = im
        return im


def upstream_images(socket, seen=None):
    seen = set() if seen is None else seen
    result = []
    for link in socket.links:
        n = link.from_node
        if n in seen:
            continue
        seen.add(n)
        if n.type == "TEX_IMAGE" and n.image and image_key(n.image):
            result.append(n)
        else:
            for i in n.inputs:
                result.extend(upstream_images(i, seen))
    return result


def copy_vector(source, texture, nodes, links):
    if source.inputs[0].is_linked:
        links.new(source.inputs[0].links[0].from_socket, texture.inputs[0])
    else:
        uv = nodes.new("ShaderNodeUVMap")
        uv.uv_map = "UVMap"
        links.new(uv.outputs[0], texture.inputs[0])


def pbr_materials():
    assets = PBR()
    records = []
    for material in list(bpy.data.materials):
        if not material.use_nodes:
            continue
        nodes, links = material.node_tree.nodes, material.node_tree.links
        # tcGen environment + additive is a legacy reflection, not evidence of
        # emission. The upstream rendering preset leaves these black-transparent.
        if material.name.startswith("textures/korriban/env_crystal"):
            nodes.clear()
            glass = nodes.new("ShaderNodeBsdfPrincipled")
            glass.inputs["Base Color"].default_value = (0.94, 0.97, 1.0, 1)
            glass.inputs["Roughness"].default_value = 0.12
            glass.inputs["IOR"].default_value = 1.46
            glass.inputs["Transmission Weight"].default_value = 0.95
            output = nodes.new("ShaderNodeOutputMaterial")
            links.new(glass.outputs[0], output.inputs[0])
            records.append(dict(material=material.name, policy="reflective/refractive crystal, no emission"))
            continue
        for bsdf in [n for n in nodes if n.type == "BSDF_PRINCIPLED"]:
            candidates = upstream_images(bsdf.inputs["Base Color"])
            source = next((n for n in candidates if assets.find(image_key(n.image) + "_rmo")
                           or assets.find(image_key(n.image) + "_nh") or assets.find(image_key(n.image) + "_n")), None)
            if source is None:
                continue
            stem = image_key(source.image)
            color = assets.find(stem)
            normal = assets.find(stem + "_nh") or assets.find(stem + "_n")
            packed = assets.find(stem + "_rmo") or assets.find(stem + "_orm")
            if color:
                source.image = assets.load(color)
            if normal:
                im = assets.load(normal, True)
                tex = nodes.new("ShaderNodeTexImage")
                tex.name = "PBR normal source"
                tex.image = im
                copy_vector(source, tex, nodes, links)
                split = nodes.new("ShaderNodeSeparateColor")
                links.new(tex.outputs["Color"], split.inputs[0])
                # Measured against the packed height: source green follows +dH/dV
                # in Blender's bottom-up pixels, so negate G for tangent +Y up.
                invert = nodes.new("ShaderNodeMath")
                invert.operation = "SUBTRACT"
                invert.inputs[0].default_value = 1
                links.new(split.outputs[1], invert.inputs[1])
                combine = nodes.new("ShaderNodeCombineColor")
                links.new(split.outputs[0], combine.inputs[0])
                links.new(invert.outputs[0], combine.inputs[1])
                links.new(split.outputs[2], combine.inputs[2])
                normal_node = nodes.new("ShaderNodeNormalMap")
                normal_node.name = "PBR tangent normal (green corrected)"
                normal_node.uv_map = "UVMap"
                links.new(combine.outputs[0], normal_node.inputs["Color"])
                links.new(normal_node.outputs[0], bsdf.inputs["Normal"])
            if packed:
                tex = nodes.new("ShaderNodeTexImage")
                tex.name = "PBR roughness metalness occlusion"
                tex.image = assets.load(packed, True)
                copy_vector(source, tex, nodes, links)
                split = nodes.new("ShaderNodeSeparateColor")
                links.new(tex.outputs[0], split.inputs[0])
                rough, metal = (0, 1) if "_rmo." in packed else (1, 2)
                links.new(split.outputs[rough], bsdf.inputs["Roughness"])
                links.new(split.outputs[metal], bsdf.inputs["Metallic"])
                # Cycles already computes occlusion. Do not bake AO into albedo.
            material["pbr_sources"] = json.dumps(dict(color=color,normal=normal,packed=packed))
            records.append(dict(material=material.name,color=color,normal=normal,packed=packed))
    return records


def sun_from_sky():
    stock = StockVFS(BASE)
    name = next(n for n in stock.index if n.startswith("textures/skies/dos_up."))
    path = DEST / Path(name).name
    path.write_bytes(stock.get(name))
    image = bpy.data.images.load(str(path))
    px = np.array(image.pixels[:], np.float32).reshape(image.size[1],image.size[0],4)
    lum = px[:,:,:3] @ np.array([.2126,.7152,.0722])
    mask = lum > max(.9 * float(lum.max()), .8)
    # Bright connected component around the peak; exclude unrelated white clouds.
    y0,x0 = np.unravel_index(lum.argmax(),lum.shape)
    stack=[(int(y0),int(x0))]; component=[]; seen=set(stack)
    while stack:
        y,x=stack.pop();component.append((y,x))
        for ny,nx in ((y-1,x),(y+1,x),(y,x-1),(y,x+1)):
            if 0<=ny<mask.shape[0] and 0<=nx<mask.shape[1] and mask[ny,nx] and (ny,nx) not in seen:
                seen.add((ny,nx));stack.append((ny,nx))
    if len(component) < 20:
        raise RuntimeError("No supported solar disc in the authored sky")
    ys,xs=np.array(component).T
    s=2*(xs+.5)/image.size[0]-1
    t=2*(ys+.5)/image.size[1]-1  # bpy pixels are bottom up.
    # Rend2 MakeSkyVec axis 4: world=(-t,-s,1); same JA +Z-up coordinates.
    directions=np.stack((-t,-s,np.ones_like(s)),axis=1)
    directions/=np.linalg.norm(directions,axis=1)[:,None]
    direction=np.average(directions,axis=0,weights=lum[ys,xs]);direction/=np.linalg.norm(direction)
    data=bpy.data.lights.new("Sun - detected in authored dos_up sky", "SUN")
    data.angle=math.radians(.53)
    rgb=np.average(px[ys,xs,:3],axis=0,weights=lum[ys,xs]);rgb/=max(rgb)
    data.color=tuple(rgb)
    # LDR clips the solar radiance. Direction is recovered; intensity is a named
    # global artistic policy, not a physically measured sky or hand-placed light.
    world=bpy.context.scene.world
    bg=world.node_tree.nodes.get("Background")
    bg.inputs["Strength"].default_value=.35
    env=world.node_tree.nodes.get("SkyTex").image
    ep=np.array(env.pixels[:],np.float32).reshape(env.size[1],env.size[0],4)
    sky_mean=float((ep[env.size[1]//2:,:,:3] @ np.array([.2126,.7152,.0722])).mean())
    data.energy=8 * math.pi * max(sky_mean,.02) * .35
    sun=bpy.data.objects.new(data.name,data);bpy.context.scene.collection.objects.link(sun)
    sun.rotation_euler=Vector(-direction).to_track_quat("-Z","Y").to_euler()
    sun["source"]=name
    sun["source_direction"]=direction.tolist()
    sun["energy_policy"]="8:1 sun to diffuse sky irradiance heuristic; LDR source does not identify photometry"
    return dict(source=name,disc_pixels=len(component),to_source=direction.tolist(),energy=data.energy,
                sky_strength=.35,solar_angle_degrees=.53,policy=sun["energy_policy"])


def fixture_lights():
    scene=bpy.context.scene
    fires=[o for o in scene.objects if o.name.startswith("FX_fire_")]
    positions=np.array([list(o.matrix_world.translation) for o in fires])
    powers=np.zeros(len(fires));matched=[];unmatched=[]
    for ob in [o for o in scene.objects if o.type=='LIGHT' and o.name.startswith('Authored_')]:
        keys=json.loads(ob["source_keys"])
        distances=np.linalg.norm(positions-np.array(ob.location)[None],axis=1)
        i=int(distances.argmin())
        if distances[i]<=64*SCALE and keys.get('groupname')!='enddoorlights':
            powers[i]+=ob.data.energy
            matched.append(ob.name);ob.hide_render=True
        elif keys.get('groupname')=='ambient' and distances[i]>96*SCALE:
            # Unmatched legacy fill candidates. Their original purpose is not
            # established; 20% is an explicit global artistic policy.
            unmatched.append(dict(name=ob.name,original_watts=ob.data.energy))
            ob.data.energy*=.2
    original=bpy.data.materials['FX small_fire - textured emission snapshot']
    texture=next(n.image for n in original.node_tree.nodes if n.type=='TEX_IMAGE')
    pixels=np.array(texture.pixels[:],np.float32).reshape(-1,4)
    mean_y=float((pixels[:,:3] @ np.array([.2126,.7152,.0722])).mean())
    material_cache={}
    for i,fire in enumerate(fires):
        if powers[i]<=0:continue
        mesh_area=sum(p.area for p in fire.data.polygons)*SCALE**2
        strength=float(powers[i]/max(2*math.pi*mesh_area*mean_y,1e-6))
        key=round(strength,1)
        if key not in material_cache:
            m=original.copy();m.name='Fire - source power %.1f'%key
            next(n for n in m.node_tree.nodes if n.type=='EMISSION').inputs['Strength'].default_value=strength
            material_cache[key]=m
        fire.material_slots[0].link='OBJECT';fire.material_slots[0].material=material_cache[key]
        fire['source_power_watts']=float(powers[i])
    return dict(points_replaced_by_existing_fire_mesh=len(matched),powered_fires=int((powers>0).sum()),
                unmatched_ambient_scaled_to=.2,unmatched_ambient=unmatched,
                flux_policy="Preserve summed source point watts; two-sided textured mesh area and mean texture luminance")


def render(name,samples,size):
    scene=configure_cycles(samples)
    scene.render.resolution_x=size;scene.render.resolution_y=round(size*.7)
    scene.camera=sorted((o for o in scene.objects if o.type=='CAMERA'),key=lambda o:o.name)[0]
    scene.render.filepath=str(DEST/(name+'.png'))
    log('Lookdev: '+name)
    bpy.ops.render.render(write_still=True)


def main():
    p=argparse.ArgumentParser();p.add_argument('--samples',type=int,default=48);p.add_argument('--size',type=int,default=1000)
    a=p.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    DEST.mkdir(exist_ok=True)
    report=dict(materials=pbr_materials())
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(DEST/'kor1_pbr.blend'))
    render('01_pbr_same_lights',a.samples,a.size)
    report['sun']=sun_from_sky()
    bpy.ops.wm.save_as_mainfile(filepath=str(DEST/'kor1_pbr_sun.blend'))
    render('02_pbr_sun',a.samples,a.size)
    report['fixtures']=fixture_lights()
    bpy.context.scene['experiment']='kor1 v2: PBR, source-sky solar direction, fixture-bound textured emission'
    bpy.context.scene['emission_strengths']='Fire emission computed from matched source point energy and mesh/texture integral'
    bpy.context.scene['lighting_policy']=json.dumps(dict(sun=report['sun'],unmatched_legacy_fill=.2))
    present_scene()
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(DEST/'kor1_source_lighting.blend'))
    (DEST/'lookdev-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    render('03_pbr_sun_emitters',a.samples,a.size)
    log('Lookdev variants saved; original bake and PK3 preserved')


if __name__=='__main__':main()
