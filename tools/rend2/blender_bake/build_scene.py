"""Run with portable Blender 4.2, never against the installed game files.

SPDX-License-Identifier: GPL-2.0-or-later
"""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import sys
import zipfile

import bpy
import numpy as np
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from inventory import IMPORTER_COMMIT, OUT

SCALE = 0.0254  # One JA unit = one inch for this experiment.


def log(message):
    print("KOR1:", message, flush=True)


def configure_cycles(samples):
    scene = bpy.context.scene
    cache = OUT / "optix-cache"
    cache.mkdir(exist_ok=True)
    os.environ["OPTIX_CACHE_PATH"] = str(cache)
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for device in prefs.devices:
        device.use = device.type == "OPTIX"
    if not any(d.use for d in prefs.devices):
        raise RuntimeError("No OptiX device available")
    scene.cycles.device = "GPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.025
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 10
    scene.cycles.diffuse_bounces = 6
    scene.cycles.glossy_bounces = 4
    scene.cycles.transparent_max_bounces = 16
    scene.cycles.sample_clamp_indirect = 10
    scene.cycles.use_light_tree = True
    scene.render.threads_mode = "AUTO"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.render.image_settings.file_format = "PNG"
    scene.render.resolution_x = 1000
    scene.render.resolution_y = 700
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    return scene


def present_scene():
    scene = bpy.context.scene
    cameras = sorted((o for o in scene.objects if o.type == "CAMERA"), key=lambda o:o.name)
    if cameras:
        scene.camera = cameras[0]
    scene.cycles.use_denoising = True  # Beauty renders; the saved bake stays raw.
    scene.render.resolution_x, scene.render.resolution_y = 1200, 840
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.clip_start = 0.02
                area.spaces.active.clip_end = 2000
                area.spaces.active.region_3d.view_perspective = "CAMERA"
    notes = bpy.data.texts.get("KOR1 - experiment notes") or bpy.data.texts.new("KOR1 - experiment notes")
    notes.clear()
    notes.write((HERE / "README.md").read_text(encoding="utf-8"))


def cpu_sky(vfs, name):
    """The upstream cubemap lookup, evaluated in numpy instead of OpenGL."""
    from import_bsp import BlenderImage
    log("Converting sky cubemap on CPU: " + name)
    w, h = 2048, 1024
    u, v = np.meshgrid((np.arange(w) + 0.5) / w, (np.arange(h) + 0.5) / h)
    a, b = (2 * u - 1) * math.pi - math.pi / 2, (2 * v - 1) * math.pi / 2
    x, y, z = np.cos(b) * np.cos(a), np.sin(b), np.cos(b) * np.sin(a)
    ax, ay, az = np.abs(x), np.abs(y), np.abs(z)
    masks = [(ay > ax) & (ay > az) & (y >= 0), (ay > ax) & (ay > az) & (y < 0),
             (ax >= ay) & (ax > az) & (x >= 0), (ax >= ay) & (ax > az) & (x < 0),
             (az >= ax) & (az >= ay) & (z >= 0), (az >= ax) & (az >= ay) & (z < 0)]
    coords = [(x / np.maximum(ay, 1e-9), z / np.maximum(ay, 1e-9)),
              (x / np.maximum(ay, 1e-9), -z / np.maximum(ay, 1e-9)),
              (z / np.maximum(ax, 1e-9), y / np.maximum(ax, 1e-9)),
              (-z / np.maximum(ax, 1e-9), y / np.maximum(ax, 1e-9)),
              (-x / np.maximum(az, 1e-9), y / np.maximum(az, 1e-9)),
              (x / np.maximum(az, 1e-9), y / np.maximum(az, 1e-9))]
    pixels = np.zeros((h, w, 4), np.float32)
    for suffix, mask, (s, t) in zip(("_up", "_dn", "_ft", "_bk", "_lf", "_rt"), masks, coords):
        im = BlenderImage.load_file(name + suffix, vfs)
        if im is None:
            continue
        # bpy image pixels are already scene linear for ordinary sRGB textures.
        iw, ih = im.size
        source = np.array(im.pixels[:], np.float32).reshape(ih, iw, 4)
        ix = np.clip(((s[mask] * 0.5 + 0.5) * iw).astype(int), 0, iw - 1)
        iy = np.clip(((t[mask] * 0.5 + 0.5) * ih).astype(int), 0, ih - 1)
        pixels[mask] = source[iy, ix]
    result = bpy.data.images.new(name, width=w, height=h, float_buffer=True)
    result.pixels.foreach_set(pixels.ravel())
    result.pack()
    return result


def import_map(out, report):
    addon = out / ("Blender_BSP_Importer-" + IMPORTER_COMMIT)
    # Upstream creates display-only shaders at module import. Cycles works
    # headlessly, but viewport GPU calls do not; sky conversion uses numpy below.
    sky_path = addon / "import_bsp/QuakeSky.py"
    sky = sky_path.read_text(encoding="utf-8")
    sky = re.sub(r"^([ \t]*)(\w+) = (gpu\.shader\.create_from_info\([^\n]+|batch_for_shader\([^\n]+)$",
                 r"\1\2 = None if bpy.app.background else \3", sky, flags=re.M)
    sky_path.write_text(sky, encoding="utf-8")
    sys.path.insert(0, str(addon))
    import addon_utils
    addon_utils.enable("import_bsp", default_set=True)
    from import_bsp import BlenderBSP
    from import_bsp import QuakeSky
    QuakeSky.make_equirectangular_from_sky = cpu_sky
    from import_bsp.idtech3lib.ImportSettings import Import_Settings, Surface_Type, Surface_info_storing
    from import_bsp.idtech3lib.ID3VFS import Q3VFS

    # The importer otherwise includes every mod PK3 in base. Restrict this view
    # to the four licensed stock archives, and our one extracted stock BSP.
    def stock_index(self):
        self.index = {}
        for base in reversed(self.basepaths):
            for path in sorted(Path(base).glob("assets[0-3].pk3")):
                z = zipfile.ZipFile(path)
                for info in z.infolist():
                    if not info.is_dir():
                        self.index[info.filename.lower()] = self.PK3FileRetriever(z, info)
    Q3VFS.build_index = stock_index
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    settings = Import_Settings(
        file=str(out / "inputs/maps/kor1.bsp"),
        base_paths=[str(Path(report["stock_archives"][0]).parent) + "/"],
        preset="RENDERING", subdivisions=2,
        front_culling=False,
        surface_types=Surface_Type.PLANAR | Surface_Type.PATCH | Surface_Type.TRISOUP,
        surface_info_storing=Surface_info_storing.PER_TRIANGLE)
    BlenderBSP.import_bsp_file(settings)
    scene = bpy.context.scene
    scene.id_tech_3_file_path = settings.file
    scene.id_tech_3_importer_preset = "RENDERING"
    # All geometry participates as an occluder and indirect bounce surface.
    for ob in list(scene.objects):
        if ob.parent is None:
            ob.location *= SCALE
        if ob.type == "MESH":
            if ob.parent is None:
                ob.scale *= SCALE
            ob["bake_role"] = "receiver_and_occluder" if "LightmapUV" in ob.data.uv_layers else "md3_occluder_and_bounce"
            if ob.data.name == "box" or any(m and m.use_nodes and any(n.type == "PRINCIPLED_VOLUME"
                for n in m.node_tree.nodes) for m in ob.data.materials):
                ob.hide_render = True
    return settings


def create_authored_lights(report):
    collection = bpy.data.collections.new("Authored lights - source kor1_sample.map")
    bpy.context.scene.collection.children.link(collection)
    records = []
    for i, e in enumerate(report["authored_entities"]):
        if e.get("classname") != "light":
            continue
        intensity = float(e.get("light", "300")) * float(e.get("scale", "1"))
        data = bpy.data.lights.new("Authored_%04d" % i, "POINT")
        # Importer's 750 W/compiler-unit mapping, scaled by distance squared.
        data.energy = intensity * 750 * SCALE ** 2
        data.color = tuple(float(x) for x in e.get("_color", "1 1 1").split())
        data.shadow_soft_size = 8 * SCALE
        ob = bpy.data.objects.new(data.name, data)
        collection.objects.link(ob)
        ob.location = Vector(tuple(float(x) for x in e["origin"].split())) * SCALE
        ob["source_entity_index"] = i
        ob["source_keys"] = json.dumps(e)
        ob["conversion"] = "750 * light * scale * inch_to_metre^2 watts; finite 8-unit radius"
        records.append(dict(entity_index=i, energy_watts=data.energy, radius_metres=data.shadow_soft_size,
                            style=e.get("style", "0")))
    return records


def prepare_materials(report):
    result = []
    for material in bpy.data.materials:
        name = material.name.split(".")[0].lower()
        source = report["shaders"].get(name)
        if not material.use_nodes:
            continue
        emission = []
        for node in material.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                # Keep converted textures, masks and tcMods; give stone a small
                # broad reflection, without claiming reconstructed PBR maps.
                node.inputs["Roughness"].default_value = 0.82
                if node.inputs["Emission Color"].is_linked:
                    strength = 6.0 if source and source["glow"] else 1.0
                    if name == "textures/korriban/kor1_lava":
                        strength = 12.0
                    node.inputs["Emission Strength"].default_value = strength
                    emission.append(strength)
            elif node.type == "EMISSION":
                # A black, unconnected emission socket is zero radiance. The
                # importer uses it for ignored tcGen-environment reflections.
                if not node.inputs["Color"].is_linked and max(node.inputs["Color"].default_value[:3]) <= 0:
                    continue
                strength = 6.0 if source and source["glow"] else 1.0
                if name == "textures/korriban/kor1_lava":
                    strength = 12.0
                node.inputs["Strength"].default_value = strength
                emission.append(strength)
        if source:
            material["source_shader"] = source["text"]
        if emission:
            material["emission_policy"] = "Importer glow/additive/lightimage nodes; experimental strength; not physical author units"
            result.append(dict(material=material.name, glow=bool(source and source["glow"]), strengths=emission))
    return result


def create_fire_snapshot(report, out):
    """Only initially active small_fire; freeze its emissive baseflame stage.

    Stock small_fire.efx has no Light primitive. This additional lighting is an
    explicitly artistic contribution from its additive fire shader, not a claim
    that the original effect contains a dynamic light. Smoke/sparks are omitted.
    """
    from import_bsp import BlenderImage
    from import_bsp.idtech3lib.ID3VFS import Q3VFS
    vfs = Q3VFS()
    vfs.add_base(str(Path(report["stock_archives"][0]).parent))
    vfs.build_index()
    image = BlenderImage.load_file("gfx/effects/fire2", vfs)
    if image is None:
        raise RuntimeError("Missing fire texture")
    material = bpy.data.materials.new("FX small_fire - textured emission snapshot")
    material.use_nodes = True
    n, links = material.node_tree.nodes, material.node_tree.links
    n.clear()
    texture = n.new("ShaderNodeTexImage")
    texture.image = image
    emission = n.new("ShaderNodeEmission")
    emission.inputs["Strength"].default_value = 10
    transparent = n.new("ShaderNodeBsdfTransparent")
    add = n.new("ShaderNodeAddShader")
    output = n.new("ShaderNodeOutputMaterial")
    links.new(texture.outputs["Color"], emission.inputs["Color"])
    links.new(emission.outputs[0], add.inputs[0])
    links.new(transparent.outputs[0], add.inputs[1])
    links.new(add.outputs[0], output.inputs[0])
    # Crossed, texture-masked area emitters, in the effect's forward frame.
    mesh = bpy.data.meshes.new("small_fire snapshot crossed quads")
    mesh.from_pydata([(-8, 0, -10), (8, 0, -10), (8, 0, 18), (-8, 0, 18),
                     (0, -8, -10), (0, 8, -10), (0, 8, 18), (0, -8, 18)], [],
                    [(0, 1, 2, 3), (4, 5, 6, 7)])
    mesh.uv_layers.new(name="UVMap")
    for polygon in mesh.polygons:
        for li, uv in zip(polygon.loop_indices, ((0, 0), (1, 0), (1, 1), (0, 1))):
            mesh.uv_layers[0].data[li].uv = uv
    mesh.materials.append(material)
    collection = bpy.data.collections.new("FX - emissive small_fire snapshot (no stock dlights)")
    bpy.context.scene.collection.children.link(collection)
    added, disabled = [], []
    for f in report["effects"]:
        e = f["keys"]
        if f["file"] != "effects/env/small_fire.efx":
            continue
        if int(e.get("spawnflags", "0")) & 3:
            disabled.append(f["entity_index"])
            continue
        ob = bpy.data.objects.new("FX_fire_%04d" % f["entity_index"], mesh)
        collection.objects.link(ob)
        ob.location = Vector(tuple(float(x) for x in e["origin"].split())) * SCALE
        angles = [float(x) for x in e.get("angles", "0 0 0").split()]
        pitch, yaw = math.radians(angles[0]), math.radians(angles[1])
        axis = Vector((math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw), -math.sin(pitch)))
        ob.rotation_euler = axis.to_track_quat("Z", "Y").to_euler()
        ob.scale *= SCALE
        ob["source_entity_index"] = f["entity_index"]
        ob["bake_role"] = "experimental_textured_area_emitter"
        added.append(f["entity_index"])
    return dict(added=added, excluded_startoff_or_oneshot=disabled,
                stock_dynamic_light_primitives=sum(len(f["lights"]) for f in report["effects"]))


def camera(name, position, target):
    data = bpy.data.cameras.new(name)
    data.lens = 22
    data.clip_start = 0.02
    data.clip_end = 2000
    ob = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = Vector(position) * SCALE
    ob.rotation_euler = (Vector(target) * SCALE - ob.location).to_track_quat("-Z", "Y").to_euler()
    return ob


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--samples", type=int, default=128)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    out = args.out.resolve()
    report = json.loads((out / "inventory.json").read_text(encoding="utf-8"))
    log("Importing exactly maps/kor1.bsp")
    import_map(out, report)
    log("Converting source lighting and emissive shaders")
    scene = configure_cycles(args.samples)
    # Keep the importer's original sky cubemap and its transparent-depth mask:
    # sky radiance enters through sky polygons, rather than lighting every void.
    lights = create_authored_lights(report)
    materials = prepare_materials(report)
    fx = create_fire_snapshot(report, out)
    scene.camera = camera("01 - entrance", (384, 656, -920), (-128, 144, -950))
    camera("02 - braziers", (400, -32, -2976), (720, -32, -3024))
    camera("03 - lower hall", (-1900, 2350, -2944), (-1900, 2850, -3000))
    scene["experiment"] = "Exactly kor1. Cycles diffuse direct+indirect bake; original BSP UV layout."
    scene["game_units_to_metres"] = SCALE
    scene["source_map"] = report["source"]
    scene["importer_commit"] = IMPORTER_COMMIT
    scene["correct_bsp_winding"] = True
    scene["correct_child_scale"] = True
    scene["emission_strengths"] = "glow 6, lava 12, FX fire 10; editable artistic assumptions"
    scene["lightmap_note"] = "Only diffuse direct+indirect is stored in lightmaps. View-dependent reflections remain in Cycles renders."
    meshes = [o for o in scene.objects if o.type == "MESH"]
    summary = dict(importer_commit=IMPORTER_COMMIT, blender=bpy.app.version_string,
        objects=len(scene.objects), meshes=len(meshes), polygons=sum(len(o.data.polygons) for o in meshes),
        triangles=sum(len(p.vertices) - 2 for o in meshes for p in o.data.polygons),
        md3_objects=[dict(name=o.name, mesh=o.data.name) for o in meshes if o.data.name.startswith("models/")],
        authored_lights=lights, emissive_materials=materials, fx=fx,
        lightmap_atlas=[scene.id_tech_3_lightmaps_per_row, scene.id_tech_3_lightmaps_per_column],
        uv_layers=dict(Counter(uv.name for o in meshes for uv in o.data.uv_layers)))
    (out / "scene-report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    log("Packing textures and saving the reviewable scene")
    present_scene()
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "kor1_cycles.blend"))
    log(json.dumps({k:summary[k] for k in ("objects", "meshes", "triangles", "lightmap_atlas", "uv_layers")}))


if __name__ == "__main__":
    main()
