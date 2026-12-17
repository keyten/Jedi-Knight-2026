"""Validate that material/light look development preserves source geometry."""
import hashlib
import json
from pathlib import Path
import sys
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inventory import OUT
from build_scene import present_scene


def geometry_hash():
    digest=hashlib.sha256()
    meshes=sorted((o for o in bpy.context.scene.objects if o.type=='MESH'),key=lambda o:o.name)
    for ob in meshes:
        mesh=ob.data
        digest.update(ob.name.encode())
        digest.update(np.array(ob.matrix_world,dtype=np.float32).tobytes())
        coordinates=np.empty(len(mesh.vertices)*3,np.float32)
        mesh.vertices.foreach_get('co',coordinates);digest.update(coordinates.tobytes())
        corners=np.empty(len(mesh.loops),np.int32)
        mesh.loops.foreach_get('vertex_index',corners);digest.update(corners.tobytes())
        for uv in mesh.uv_layers:
            data=np.empty(len(uv.data)*2,np.float32)
            uv.data.foreach_get('uv',data);digest.update(uv.name.encode());digest.update(data.tobytes())
    return digest.hexdigest(),len(meshes)


def main():
    dest=OUT/'lookdev'
    bpy.ops.wm.open_mainfile(filepath=str(OUT/'kor1_cycles.blend'))
    original,count=geometry_hash()
    bpy.ops.wm.open_mainfile(filepath=str(dest/'kor1_source_lighting.blend'))
    modified,new_count=geometry_hash()
    assert original==modified and count==new_count
    report=json.loads((dest/'lookdev-report.json').read_text(encoding='utf-8'))
    sun=next(o for o in bpy.context.scene.objects if o.type=='LIGHT' and o.data.type=='SUN')
    photon=sun.matrix_world.to_3x3()@Vector((0,0,-1))
    alignment=float((-photon).normalized().dot(Vector(report['sun']['to_source'])))
    assert alignment>.99999
    hidden=sum(o.hide_render for o in bpy.context.scene.objects if o.name.startswith('Authored_'))
    assert hidden==report['fixtures']['points_replaced_by_existing_fire_mesh']==292
    assert len([r for r in report['materials'] if r.get('normal')])==56
    assert len([r for r in report['materials'] if r.get('packed')])==59
    # Packed textures are loaded lazily after opening a .blend; has_data=False
    # alone does not mean they are missing. Render Result is a transient viewer.
    missing=[im.name for im in bpy.data.images if im.users and im.source=='FILE'
             and not im.packed_file and not Path(bpy.path.abspath(im.filepath)).is_file()]
    assert not missing,missing
    scene=bpy.context.scene
    scene['experiment']='kor1 v2: PBR, source-sky solar direction, fixture-bound textured emission'
    scene['emission_strengths']='Fire emission computed from matched source point energy and mesh/texture integral'
    scene['lighting_policy']=json.dumps(dict(sun=report['sun'],unmatched_legacy_fill=.2))
    scene['status']='Cycles look development; no v2 lightmap/PK3 bake yet'
    present_scene();scene.cycles.samples=128
    bpy.ops.wm.save_as_mainfile(filepath=str(dest/'kor1_source_lighting.blend'))
    result=dict(status='passed',geometry_and_uv_sha256=original,meshes=count,
        sun_alignment=alignment,source_point_lights_replaced=hidden,normal_materials=56,
        packed_pbr_materials=59,missing_images=missing,scene='kor1_source_lighting.blend',
        limitations=['LDR sun direction only; brightness ratio is an artistic policy',
            'Interior foreground still too dark; exposure/tonal adaptation needs work',
            'No new PK3 bake; scalar lightmaps do not retain directional PBR response'])
    (dest/'verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2),flush=True)


if __name__=='__main__':main()
