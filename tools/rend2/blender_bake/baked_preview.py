"""Read the exported HDR pages back and render the actual baked BSP lighting.

SPDX-License-Identifier: GPL-2.0-or-later
"""
import json
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_scene import configure_cycles, log
from inventory import OUT


def main():
    global OUT
    camera_prefixes = ['01']
    if '--' in sys.argv:
        import argparse
        parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,default=OUT)
        parser.add_argument('--cameras',default='01',help='Comma-separated camera name prefixes')
        args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
        OUT=args.out.resolve()
        camera_prefixes=args.cameras.split(',')
    report = json.loads((OUT / "bake-report.json").read_text(encoding="utf-8"))
    manifest_path=OUT/'mod/base/maps/kor1/lighting/manifest.json'
    manifest=json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    if manifest.get('macro_normals'):
        # Preview the actual BSP receiver geometry; offline material displacement
        # was deliberately excluded from the v4 transport and game render mesh.
        for mat in bpy.data.materials:
            if not mat.use_nodes:continue
            for node in mat.node_tree.nodes:
                if node.type=='OUTPUT_MATERIAL':
                    for link in list(node.inputs['Displacement'].links):mat.node_tree.links.remove(link)
        for ob in bpy.context.scene.objects:
            for modifier in ob.modifiers:
                if modifier.name.startswith('v3 static relief'):modifier.show_render=False
    expected = np.load(OUT / "kor1_lightmap_atlas.npy",mmap_mode='r')
    tile, columns = report["tile_size"], expected.shape[1] // report["tile_size"]
    rows=(report['count']+columns-1)//columns
    pixels = np.zeros((rows*tile,expected.shape[1],4),np.float32)
    errors = []
    for i in range(report["count"]):
        path = OUT / "mod/base/maps/kor1" / ("lm_%04d.hdr" % i)
        image = bpy.data.images.load(str(path), check_existing=False)
        values = np.array(image.pixels[:], np.float32).reshape(tile, tile, 4)
        y, x = i // columns * tile, i % columns * tile
        want = expected[y:y + tile, x:x + tile, :3]
        error = float(np.max(np.abs(values[:, :, :3] - want)) / max(float(want.max()), 1e-6))
        if error > 0.01:
            raise RuntimeError("HDR roundtrip/orientation mismatch on page %d: %.6f" % (i, error))
        errors.append(error)
        pixels[y:y + tile, x:x + tile] = values
        bpy.data.images.remove(image)
    atlas = bpy.data.images.new("Exported HDR readback atlas", width=pixels.shape[1],
                               height=pixels.shape[0], float_buffer=True)
    atlas.pixels.foreach_set(pixels.ravel())
    # Movers were hidden for transport, but are present when playing the map.
    # Keep their materials separate: original mover UVs do not address this bake.
    for ob in bpy.context.scene.objects:
        if ob.type == 'MESH' and ob.get('v3_moving_receiver') and ob.data.name != 'box':
            ob.data = ob.data.copy()
            for slot in ob.material_slots:
                if slot.material:
                    slot.material = slot.material.copy()
            ob.hide_render = False
    materials = set()
    for ob in bpy.context.scene.objects:
        if ob.type != "MESH" or ob.get('v3_moving_receiver') or "LightmapUV" not in ob.data.uv_layers:
            continue
        group = ob.vertex_groups.get("Lightmapped")
        if group is None:
            continue
        valid = {v.index for v in ob.data.vertices if any(g.group == group.index for g in v.groups)}
        for polygon in ob.data.polygons:
            mat = ob.data.materials[polygon.material_index]
            if all(v in valid for v in polygon.vertices) and not mat.name.endswith((".vertex", ".nodraw")):
                materials.add(mat)
    for mat in materials:
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        uv = nodes.new("ShaderNodeUVMap")
        uv.uv_map = "LightmapUV"
        scale=nodes.new('ShaderNodeVectorMath');scale.operation='MULTIPLY'
        scale.inputs[1].default_value=(1,float(bpy.context.scene.get('id_tech_3_lightmaps_per_column',8))/rows,1)
        links.new(uv.outputs[0],scale.inputs[0])
        texture = nodes.new("ShaderNodeTexImage")
        texture.image = atlas
        links.new(scale.outputs[0], texture.inputs[0])
        for bsdf in [n for n in nodes if n.type == "BSDF_PRINCIPLED"]:
            multiply = nodes.new("ShaderNodeMixRGB")
            multiply.blend_type = "MULTIPLY"
            multiply.inputs[0].default_value = 1
            base = bsdf.inputs["Base Color"]
            if base.is_linked:
                links.new(base.links[0].from_socket, multiply.inputs[1])
            else:
                multiply.inputs[1].default_value = base.default_value
            links.new(texture.outputs[0], multiply.inputs[2])
            color = multiply.outputs[0]
            emission_input = bsdf.inputs["Emission Color"]
            if emission_input.is_linked and bsdf.inputs["Emission Strength"].default_value > 0:
                strength = nodes.new("ShaderNodeVectorMath")
                strength.operation = "SCALE"
                strength.inputs[3].default_value = bsdf.inputs["Emission Strength"].default_value
                links.new(emission_input.links[0].from_socket, strength.inputs[0])
                add = nodes.new("ShaderNodeMixRGB")
                add.blend_type = "ADD"
                add.inputs[0].default_value = 1
                links.new(color, add.inputs[1])
                links.new(strength.outputs[0], add.inputs[2])
                color = add.outputs[0]
            emission = nodes.new("ShaderNodeEmission")
            links.new(color, emission.inputs[0])
            shader = emission.outputs[0]
            alpha = bsdf.inputs["Alpha"]
            if alpha.is_linked or alpha.default_value < 1:
                transparent = nodes.new("ShaderNodeBsdfTransparent")
                mix = nodes.new("ShaderNodeMixShader")
                if alpha.is_linked:
                    links.new(alpha.links[0].from_socket, mix.inputs[0])
                else:
                    mix.inputs[0].default_value = alpha.default_value
                links.new(transparent.outputs[0], mix.inputs[1])
                links.new(shader, mix.inputs[2])
                shader = mix.outputs[0]
            for link in list(bsdf.outputs[0].links):
                target = link.to_socket
                links.remove(link)
                links.new(shader, target)
    scene = configure_cycles(32)
    # Crystal and other runtime reflectors still need reflection/refraction
    # bounces. A single-bounce diagnostic makes them black or see-through and
    # must not be mistaken for corrupt baked lighting.
    scene.cycles.max_bounces = 10
    scene.cycles.diffuse_bounces = 0
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 8
    scene.render.resolution_x, scene.render.resolution_y = 1200, 840
    (OUT/'renders').mkdir(exist_ok=True)
    cameras=sorted((o for o in scene.objects if o.type == 'CAMERA'),key=lambda o:o.name)
    previews=[]
    for prefix in camera_prefixes:
        matches=[camera for camera in cameras if camera.name.startswith(prefix)]
        if len(matches)!=1:raise RuntimeError('Camera prefix must select exactly one view: '+prefix)
        scene.camera=matches[0]
        filename=scene.camera.name[:2]+'_baked.png'
        scene.render.filepath=str(OUT/'renders'/filename)
        log('Rendering exported HDR lightmaps: '+scene.camera.name)
        bpy.ops.render.render(write_still=True)
        previews.append('renders/'+filename)
    (OUT / "hdr-readback.json").write_text(json.dumps(dict(status="passed", pages=24,
        max_relative_peak_error=max(errors), changed_materials=len(materials),
        preview=previews[0],previews=previews,
        note="BSP uses exported diffuse HDR; MD3 keeps direct Cycles lighting"), indent=2))


if __name__ == "__main__":
    main()
