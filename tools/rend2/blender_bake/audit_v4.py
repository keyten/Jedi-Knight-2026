"""Inspect transport, alpha blockers and refractors before the quality rebake."""
import json
from collections import Counter
from pathlib import Path
import sys
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inventory import OUT
from build_scene import SCALE

out=OUT/'v4';out.mkdir(exist_ok=True)
sun=next(o for o in bpy.context.scene.objects if o.type=='LIGHT' and o.data.type=='SUN')
to_sun=-(sun.matrix_world.to_3x3()@Vector((0,0,-1)))
report={'materials':[],'sites':[],'crystals':[],'light_groups':{},
        'cycles_object_properties':list(bpy.context.scene.objects['worldspawn'].cycles.bl_rna.properties.keys()),
        'cycles_light_properties':list(sun.data.cycles.bl_rna.properties.keys())}
groups=Counter()
for o in bpy.context.scene.objects:
    if o.type=='LIGHT' and not o.hide_render:
        keys=json.loads(o.get('source_keys','{}'));groups[keys.get('groupname','ungrouped')]+=1
    if o.type!='MESH':continue
    edges=Counter();polys=0;crystal_vertices=[];ordinary_signatures=set();crystal_signatures=[]
    for p in o.data.polygons:
        sig=tuple(sorted(tuple(round(x,4) for x in o.data.vertices[v].co) for v in p.vertices))
        if 'env_crystal' in o.data.materials[p.material_index].name:crystal_signatures.append(sig)
        else:ordinary_signatures.add(sig)
    for p in o.data.polygons:
        m=o.data.materials[p.material_index]
        if 'orn_grate' in m.name or '/chain' in m.name:
            c=o.matrix_world@p.center;n=(o.matrix_world.to_3x3()@p.normal).normalized()
            report['sites'].append(dict(object=o.name,material=m.name,hidden=o.hide_render,
                classname=str(o.get('classname','')),center=list(c/SCALE),
                normal=list(n),sun_incidence=abs(n.dot(to_sun)),area=p.area*SCALE*SCALE))
        if 'env_crystal' in m.name:
            polys+=1
            crystal_vertices.extend([list((o.matrix_world@o.data.vertices[v].co)/SCALE) for v in p.vertices])
            coords=[tuple(round(x,5) for x in o.data.vertices[v].co) for v in p.vertices]
            for a,b in zip(coords,coords[1:]+coords[:1]):edges[tuple(sorted((a,b)))]+=1
    if polys:report['crystals'].append(dict(object=o.name,polygons=polys,
        coincident_with_opaque_faces=sum(sig in ordinary_signatures for sig in crystal_signatures),
        bounds=[np.min(crystal_vertices,axis=0).tolist(),np.max(crystal_vertices,axis=0).tolist()],
        boundary_edges=sum(v==1 for v in edges.values()),nonmanifold_edges=sum(v>2 for v in edges.values())))
for m in bpy.data.materials:
    if not m.use_nodes or not any(k in m.name for k in ('orn_grate','env_crystal','/chain')):continue
    report['materials'].append(dict(name=m.name,nodes=[dict(name=n.name,type=n.type,
        image=n.image.name if n.type=='TEX_IMAGE' and n.image else None,
        inputs={i.name:str(i.default_value) for i in n.inputs if hasattr(i,'default_value') and not i.is_linked}) for n in m.node_tree.nodes],
        links=[(l.from_node.name,l.from_socket.name,l.to_node.name,l.to_socket.name) for l in m.node_tree.links]))
report['light_groups']=dict(groups)
(out/'transport-audit.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in report.items() if k!='materials'},indent=2),flush=True)
