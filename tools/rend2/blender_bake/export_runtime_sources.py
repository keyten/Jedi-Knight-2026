"""Export the actual Cycles source parameters, with explicit unit assumptions."""
import json
from pathlib import Path
import sys
import bpy

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inventory import OUT


def main():
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,default=OUT/'v3')
    a=p.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    out=a.out.resolve()/'mod/base/maps/kor1/lighting';out.mkdir(parents=True,exist_ok=True)
    records=[]
    for ob in bpy.context.scene.objects:
        if ob.type=='LIGHT' and not ob.hide_render:
            d=ob.data
            rec=dict(id=ob.name,type=d.type,position_metres=list(ob.matrix_world.translation),
                photon_direction=list(ob.matrix_world.to_3x3()@__import__('mathutils').Vector((0,0,-1))),
                color_linear=list(d.color),power=float(d.energy),
                power_unit='Cycles radiant W/m2' if d.type=='SUN' else 'Cycles radiant W',
                source_radius_metres=float(d.shadow_soft_size) if d.type!='SUN' else None,
                angular_diameter_radians=float(d.angle) if d.type=='SUN' else None,
                direct_in_compatibility_bake=True,mean_indirect_in_bake=True)
            keys=json.loads(ob.get('source_keys','{}'))
            rec['authored_group']=keys.get('groupname')
            rec['source_role']=('inferred_sun' if d.type=='SUN' else
                'flame_volume_proxy' if ob.get('source_fire') else
                'legacy_ambient_candidate' if keys.get('groupname')=='ambient' else 'authored_local')
            if ob.get('source_fire'):rec['source_fire']=ob['source_fire']
            records.append(rec)
        elif ob.name.startswith('FX_fire_') and not ob.get('v4_visual_emission_only'):
            mat=ob.material_slots[0].material
            node=next(n for n in mat.node_tree.nodes if n.type=='EMISSION')
            image=next(n.image for n in mat.node_tree.nodes if n.type=='TEX_IMAGE')
            records.append(dict(id=ob.name,type='TEXTURED_MESH',
                vertices_metres=[list(ob.matrix_world@v.co) for v in ob.data.vertices],
                faces=[list(p.vertices) for p in ob.data.polygons],
                uv=[list(u.uv) for u in ob.data.uv_layers['UVMap'].data],
                texture='gfx/effects/fire2.jpg',emission_strength=float(node.inputs['Strength'].default_value),
                strength_unit='Cycles surface-emission convention',two_sided=True,
                matched_source_power_watts=float(ob.get('source_power_watts',0)),
                direct_in_compatibility_bake=True,mean_indirect_in_bake=True,
                temporal_policy='static mean proxy, animate direct only under the documented energy policy'))
    result=dict(schema='org.openjk.cycles-sources/1',coordinates='JA axes, positions in metres',
        metres_per_game_unit=.0254,calibration='legacy conversion and LDR solar amplitude assumed, not measured',
        note='Use this source list or existing renderer sources with equivalent normalization, without duplicating them. Emissive lava/material surfaces are additionally identified by game shaders.',sources=records)
    (out/'sources.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print('Exported',len(records),'source records',flush=True)


if __name__=='__main__':main()
