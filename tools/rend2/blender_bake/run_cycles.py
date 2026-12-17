"""Render and bake kor1_cycles.blend with Cycles/OptiX.

SPDX-License-Identifier: GPL-2.0-or-later
"""
import argparse
import json
from pathlib import Path
import struct
import sys
import time
import zipfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_scene import configure_cycles, log, SCALE, present_scene
from inventory import OUT, bsp_lumps


def render(out, samples, size, camera_index):
    scene = configure_cycles(samples)
    scene.render.resolution_x = size
    scene.render.resolution_y = round(size * 0.7)
    cameras = sorted((o for o in scene.objects if o.type == "CAMERA"), key=lambda o:o.name)
    (out / "renders").mkdir(exist_ok=True)
    movers=[o for o in scene.objects if o.get('v3_moving_receiver') and o.type=='MESH' and o.data.name!='box']
    for o in movers:o.hide_render=False
    for i, cam in enumerate(cameras):
        if camera_index is not None and i != camera_index:
            continue
        scene.camera = cam
        scene.render.filepath = str(out / "renders" / (cam.name[:2] + "_cycles.png"))
        log("Rendering " + cam.name)
        bpy.ops.render.render(write_still=True)
    for o in movers:o.hide_render=True


def subset_object(ob, indices, name):
    """Preserve imported corner normals, UVs, material indices and face provenance."""
    old = ob.data
    polygons = [old.polygons[i] for i in indices]
    loops = np.array([i for p in polygons for i in p.loop_indices], dtype=np.int32)
    used=sorted({v for p in polygons for v in p.vertices})
    vertex_index={old_index:new_index for new_index,old_index in enumerate(used)}
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([old.vertices[i].co[:] for i in used], [], [[vertex_index[v] for v in p.vertices] for p in polygons])
    for mat in old.materials:
        mesh.materials.append(mat)
    for uv in old.uv_layers:
        values = np.empty(len(old.loops) * 2, np.float32)
        uv.data.foreach_get("uv", values)
        new = mesh.uv_layers.new(name=uv.name)
        new.data.foreach_set("uv", values.reshape(-1, 2)[loops].ravel())
    for color in old.color_attributes:
        new = mesh.color_attributes.new(name=color.name, type=color.data_type, domain=color.domain)
        values = np.empty(len(color.data) * 4, np.float32)
        color.data.foreach_get("color", values)
        values = values.reshape(-1, 4)
        if color.domain == "CORNER":
            values = values[loops]
        elif color.domain == 'POINT':values=values[used]
        new.data.foreach_set("color", values.ravel())
    for new, p in zip(mesh.polygons, polygons):
        new.material_index = p.material_index
        new.use_smooth = p.use_smooth
    normals = [old.corner_normals[i].vector[:] for i in loops]
    mesh.normals_split_custom_set(normals)
    for attr in old.attributes:
        if attr.domain == "FACE" and attr.data_type == "INT":
            new = mesh.attributes.new(attr.name, type="INT", domain="FACE")
            new.data.foreach_set("value", [attr.data[i].value for i in indices])
    result = ob.copy()
    result.data = mesh
    result.name = name
    bpy.context.scene.collection.objects.link(result)
    # Object.copy keeps group definitions, but from_pydata has no deform weights.
    # Preserve them too: Lightmapped and polygonOffset are meaningful inputs.
    group_names=[group.name for group in ob.vertex_groups]
    for name in group_names:
        if result.vertex_groups.get(name) is None:result.vertex_groups.new(name=name)
    weights={}
    for old_index in used:
        vertex=old.vertices[old_index]
        for group in vertex.groups:
            weights.setdefault((group.group,group.weight),[]).append(vertex_index[old_index])
    for (group,weight),vertices in weights.items():
        result.vertex_groups[group].add(vertices,weight,'REPLACE')
    return result


def receivers(predicate=None):
    originals, temporary, targets = [], [], []
    for ob in list(bpy.context.scene.objects):
        if ob.type != "MESH" or ob.hide_render or "LightmapUV" not in ob.data.uv_layers:
            continue
        group = ob.vertex_groups.get("Lightmapped")
        if group is None:
            continue
        lightmapped = {v.index for v in ob.data.vertices if any(g.group == group.index for g in v.groups)}
        valid, invalid = [], []
        for polygon in ob.data.polygons:
            mat = ob.data.materials[polygon.material_index]
            ok = all(v in lightmapped for v in polygon.vertices) and not mat.name.endswith((".vertex", ".nodraw"))
            if ok and predicate is not None:ok=predicate(ob,polygon)
            (valid if ok else invalid).append(polygon.index)
        if not valid:
            continue
        receiver = subset_object(ob, valid, "BAKE_receiver_" + ob.name)
        targets.append(receiver)
        temporary.append(receiver)
        if invalid:
            temporary.append(subset_object(ob, invalid, "BAKE_occluder_" + ob.name))
        originals.append(ob)
        ob.hide_render = True
    if not targets:
        raise RuntimeError("No valid BSP lightmap receivers")
    return originals, temporary, targets


def save_float_image(name, pixels, path, fmt="OPEN_EXR"):
    h, w = pixels.shape[:2]
    image = bpy.data.images.new(name, width=w, height=h, float_buffer=True, alpha=True)
    image.colorspace_settings.name = "Non-Color"
    image.pixels.foreach_set(pixels.astype(np.float32).ravel())
    image.filepath_raw = str(path)
    image.file_format = fmt
    image.save()
    return image


def encode_internal(rgb, overbright=1):
    """LDR fallback only. HDR files retain unbounded, scene-linear radiance."""
    values = np.maximum(rgb / (2 ** overbright), 0)
    peak = np.maximum(values.max(axis=-1, keepdims=True), 1)
    values /= peak
    values = np.where(values <= 0.0031308, values * 12.92, 1.055 * values ** (1 / 2.4) - 0.055)
    return np.uint8(np.clip(np.round(values * 255), 0, 255))


def export(out, pixels, tile, columns, count):
    maps = out / "mod/base/maps/kor1"
    maps.mkdir(parents=True, exist_ok=True)
    original = (out / "inputs/maps/kor1.bsp").read_bytes()
    lumps = bsp_lumps(original)
    internal = bytearray()
    metrics = []
    for i in range(count):
        x, y = i % columns * tile, i // columns * tile
        rgba = pixels[y:y + tile, x:x + tile].copy()
        rgba[:, :, 3] = 1
        # HDR file scanlines are top down; Blender serializes bottom-up pixels.
        # The importer flips the internal page before packing UVs, so Blender's
        # ordinary save operation restores the RBSP texture orientation.
        image = save_float_image("export_%04d" % i, rgba, maps / ("lm_%04d.hdr" % i), "HDR")
        image.file_format = "TARGA_RAW"
        image.filepath_raw = str(maps / ("lm_%04d.tga" % i))
        # Explicit sRGB encoding for the LDR fallback (no AgX view transform).
        ldr = np.empty_like(rgba)
        ldr[:, :, :3] = encode_internal(rgba[:, :, :3]).astype(np.float32) / 255
        ldr[:, :, 3] = 1
        image.pixels.foreach_set(ldr.ravel())
        image.save()
        bpy.data.images.remove(image)
        ratio = tile // 128
        low = rgba[:, :, :3].reshape(128, ratio, 128, ratio, 3).mean(axis=(1, 3))
        internal.extend(encode_internal(low)[::-1].tobytes())
        metrics.append(dict(index=i, positive_pixels=int(np.any(rgba[:, :, :3] > 1e-6, axis=2).sum()),
                            maximum=float(rgba[:, :, :3].max()), mean=float(rgba[:, :, :3].mean())))
    # Patch only lighting data and freeze secondary lightstyles. Geometry,
    # collision, entities and primary UVs remain byte-for-byte original.
    patched = bytearray(original)
    start, length = struct.unpack_from("<ii", original, 8 + 14 * 8)
    assert len(internal) == length
    patched[start:start + length] = internal
    surfaces_start, _ = struct.unpack_from("<ii", original, 8 + 13 * 8)
    styles_frozen = 0
    for p in range(0, len(lumps[13]), 148):
        first, = struct.unpack_from("<i", lumps[13], p + 36)
        if first < 0:
            continue
        styles_frozen += any(v != 255 for v in lumps[13][p + 29:p + 32])
        patched[surfaces_start + p + 28:surfaces_start + p + 32] = bytes((0, 255, 255, 255))
        struct.pack_into("<3i", patched, surfaces_start + p + 40, -1, -1, -1)
    (out / "mod/base/maps/kor1.bsp").write_bytes(patched)
    # Also make a small, ready-to-install override. No game installation writes.
    pk3 = out / "zzzz_kor1_cycles_test.pk3"
    with zipfile.ZipFile(pk3, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted((out / "mod/base/maps").rglob("*")):
            if path.is_file():
                z.write(path, path.relative_to(out / "mod/base").as_posix())
    return dict(tile_size=tile, count=count, pages=metrics, secondary_lightstyle_surfaces_frozen=styles_frozen,
                package=str(pk3), lightgrid="original stock; runtime MD3 lighting not rebaked",
                vertex_lighting="original stock on vertex-lit BSP surfaces")


def bake(out, tile, samples, split_indirect=False):
    scene = configure_cycles(samples)
    scene.cycles.use_denoising = False  # Cycles texture bake is raw, not render denoising.
    scene.cycles.adaptive_threshold = 0.01
    columns = int(scene.get("id_tech_3_lightmaps_per_row", 8))
    rows = int(scene.get("id_tech_3_lightmaps_per_column", 8))
    for ob in scene.objects:
        if ob.get('v3_moving_receiver'):ob.hide_render=True
    image = bpy.data.images.new("kor1_cycles_diffuse_irradiance", width=columns * tile,
                                height=rows * tile, float_buffer=True, alpha=True)
    image.colorspace_settings.name = "Non-Color"
    originals, temporary, targets = receivers()
    for mat in {m for ob in targets for m in ob.data.materials}:
        mat.use_nodes = True
        for node in mat.node_tree.nodes:
            node.select = False
        node = mat.node_tree.nodes.new("ShaderNodeTexImage")
        node.name = "CYCLES_BAKE_TARGET"
        node.image = image
        node.select = True
        mat.node_tree.nodes.active = node
    bpy.ops.object.select_all(action="DESELECT")
    for ob in targets:
        ob.hide_set(False)
        ob.select_set(True)
    bpy.context.view_layer.objects.active = targets[0]
    receiver_count = len(targets)
    # Baking many small BSP submodels separately makes Cycles synchronize and
    # process the full atlas repeatedly. Their original LM UVs are disjoint, so
    # join the temporary receivers for one pass; originals stay untouched.
    active = targets[0]
    temporary = [o for o in temporary if o not in targets or o == active]
    bpy.ops.object.join()
    targets = [active]
    scene.render.bake.use_selected_to_active = False
    scene.render.bake.use_clear = True
    scene.render.bake.margin = max(1, tile // 128)
    log("Baking %d receivers joined into one object, %dx%d atlas, %d samples" % (receiver_count, columns * tile, rows * tile, samples))
    started = time.time()
    components={}
    passes=[('direct',{'DIRECT'}),('indirect',{'INDIRECT'})] if split_indirect else [('full',{'DIRECT','INDIRECT'})]
    for label,filters in passes:
        log('Diffuse pass: '+label+' (no COLOR / GLOSSY / TRANSMISSION / EMIT)')
        bpy.ops.object.bake(type="DIFFUSE", pass_filter=filters, uv_layer="LightmapUV")
        values=np.array(image.pixels[:],dtype=np.float32).reshape(rows*tile,columns*tile,4)
        components[label]=values
        np.save(out/('kor1_'+label+'_atlas.npy'),values)
        if split_indirect:
            save_float_image('kor1 '+label,values,out/('kor1_'+label+'_atlas.exr'))
    pixels = components['direct']+components['indirect'] if split_indirect else components['full']
    pixels[:,:,3]=1
    if not np.isfinite(pixels).all() or pixels[:, :, :3].max() <= 0:
        raise RuntimeError("Non-finite or empty bake")
    image.pixels.foreach_set(pixels.ravel())
    image.filepath_raw = str(out / "kor1_lightmap_atlas.exr")
    image.file_format = "OPEN_EXR"
    image.save()
    np.save(out / "kor1_lightmap_atlas.npy", pixels)
    count = json.loads((out / "inventory.json").read_text())["summary"]["lightmaps"]
    report = export(out, pixels, tile, columns, count)
    if split_indirect:
        layers=out/'mod/base/maps/kor1/lighting';layers.mkdir(exist_ok=True)
        for label in ('direct','indirect'):
            for index in range(count):
                x,y=index%columns*tile,index//columns*tile
                im=save_float_image(label+' page',components[label][y:y+tile,x:x+tile],
                    layers/('%s_%04d.hdr'%(label,index)),'HDR')
                bpy.data.images.remove(im)
    report.update(samples=samples, elapsed_seconds=time.time() - started,
                  receivers=receiver_count, bake_objects=len(targets), receiver_polygons=sum(len(o.data.polygons) for o in targets),
                  bake_pass="DIFFUSE, DIRECT + INDIRECT, no COLOR; 6 diffuse bounces; raw samples")
    report['split_direct_indirect']=split_indirect
    report['view_dependent_lobes_baked']=False
    for ob in originals:
        ob.hide_render = False
    for ob in temporary:
        bpy.data.objects.remove(ob, do_unlink=True)
    image.pack()
    (out / "bake-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    present_scene()
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "kor1_cycles_baked.blend"))
    log("Bake and package completed in %.1f s" % report["elapsed_seconds"])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument("--stage", choices=("render", "bake", "all"), default="all")
    p.add_argument("--samples", type=int, default=128)
    p.add_argument("--tile", type=int, choices=(128, 256, 512), default=256)
    p.add_argument("--size", type=int, default=1000)
    p.add_argument("--camera", type=int)
    p.add_argument('--split-indirect',action='store_true')
    a = p.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    a.out = a.out.resolve()
    if not bpy.context.scene.get("correct_bsp_winding", False):
        raise RuntimeError("Rebuild with front_culling=False: flipping after importing corrupts custom normals")
    if not bpy.context.scene.get("correct_child_scale", False):
        for ob in bpy.context.scene.objects:
            if ob.parent is not None and ob.type == "MESH":
                ob.location /= SCALE
                ob.scale /= SCALE
        bpy.context.scene["correct_child_scale"] = True
    # Game fog is applied at runtime. Do not bake its extinction into surfaces.
    for ob in bpy.context.scene.objects:
        if ob.type == "MESH" and any(m and m.use_nodes and any(n.type == "PRINCIPLED_VOLUME"
            for n in m.node_tree.nodes) for m in ob.data.materials):
            ob.hide_render = True
            ob["bake_role"] = "excluded_runtime_fog"
    bpy.ops.wm.save_as_mainfile(filepath=str(a.out / "kor1_cycles.blend"))
    if a.stage in ("render", "all"):
        render(a.out, a.samples, a.size, a.camera)
    if a.stage in ("bake", "all"):
        bake(a.out, a.tile, a.samples,a.split_indirect)


if __name__ == "__main__":
    main()
