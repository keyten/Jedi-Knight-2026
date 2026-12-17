"""Render the same imported scene with upstream PREVIEW stock lighting.

This is a Blender reconstruction of the original lightmaps/lightgrid, not an
in-game screenshot. It intentionally does not save over the Cycles scene.
SPDX-License-Identifier: GPL-2.0-or-later
"""
import json
from pathlib import Path
import sys
import zipfile

import bpy

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from inventory import OUT, IMPORTER_COMMIT
from build_scene import SCALE, configure_cycles, log, cpu_sky


def main():
    report = json.loads((OUT / "inventory.json").read_text(encoding="utf-8"))
    sys.path.insert(0, str(OUT / ("Blender_BSP_Importer-" + IMPORTER_COMMIT)))
    import addon_utils
    addon_utils.enable("import_bsp", default_set=True)
    from import_bsp import QuakeShader, QuakeSky
    from import_bsp.idtech3lib.ID3VFS import Q3VFS
    from import_bsp.idtech3lib.ImportSettings import Import_Settings
    QuakeSky.make_equirectangular_from_sky = cpu_sky
    vfs = Q3VFS()
    vfs.basepaths = [str(Path(report["stock_archives"][0]).parent) + "/"]
    for path in report["stock_archives"]:
        z = zipfile.ZipFile(path)
        for info in z.infolist():
            if not info.is_dir():
                vfs.index[info.filename.lower()] = vfs.PK3FileRetriever(z, info)
    scene = configure_cycles(32)
    # The original lightgrid shader expects geometry positions in game units.
    for ob in scene.objects:
        if ob.parent is None and ob.type in ("MESH", "CAMERA"):
            ob.location /= SCALE
            ob.scale /= SCALE
        if ob.type == "CAMERA":
            ob.data.clip_start /= SCALE
            ob.data.clip_end /= SCALE
        if ob.type == "LIGHT":
            ob.hide_render = True
    objects = [o for o in scene.objects if o.type == "MESH" and not o.name.startswith("FX_fire_")]
    settings = Import_Settings(file=str(OUT / "inputs/maps/kor1.bsp"),
                               base_paths=vfs.basepaths, preset="PREVIEW", front_culling=False)
    log("Restoring original shaders/lightmaps/lightgrid through upstream PREVIEW")
    QuakeShader.build_quake_shaders(vfs, settings, objects)
    scene.cycles.max_bounces = 1
    scene.cycles.diffuse_bounces = 0
    scene.cycles.glossy_bounces = 0
    scene.render.resolution_x, scene.render.resolution_y = 1200, 840
    for cam in sorted((o for o in scene.objects if o.type == "CAMERA"), key=lambda o:o.name):
        scene.camera = cam
        scene.render.filepath = str(OUT / "renders" / (cam.name[:2] + "_stock.png"))
        log("Rendering stock reconstruction: " + cam.name)
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
