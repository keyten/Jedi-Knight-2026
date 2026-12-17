"""Inspect the imported materials, HDR environment and fixture association."""
import json
from pathlib import Path
import sys
import zipfile
import re
import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from inventory import OUT
from build_scene import SCALE

PBR_BASE = Path(r"C:\Users\Keyten\Desktop\projects\OpenJK\build-rend2\base")


def image_key(image):
    path = image.filepath.replace("\\", "/").lower()
    m = re.search(r"(?:^|/)((?:textures|models|gfx)/.*)$", path)
    return m.group(1).rsplit(".", 1)[0] if m else None


def main():
    index, archives = {}, []
    for p in sorted(PBR_BASE.glob("assets8_pbr*.pk3")):
        z = zipfile.ZipFile(p)
        archives.append(z)
        for name in z.namelist():
            index[name.lower()] = (z, name)
    materials = []
    for mat in bpy.data.materials:
        if not mat.use_nodes:
            continue
        images = [n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image and image_key(n.image)]
        bases = [image_key(n.image) for n in images]
        matches = [n for n in index if any(n.rsplit(".",1)[0] in (b,b+"_nh",b+"_n",b+"_rmo",b+"_orm") for b in bases)]
        materials.append(dict(material=mat.name, images=[dict(name=n.image.name,key=image_key(n.image),
            size=list(n.image.size),vector=[(l.from_node.name,l.from_socket.name) for l in n.inputs[0].links]) for n in images],
            matches=matches))
    inventory = json.loads((OUT / "inventory.json").read_text())
    fixtures = [e for e in inventory["authored_entities"] if e.get("fxFile", "").lower()=="env/small_fire"]
    fpos = np.array([[float(x) for x in e["origin"].split()] for e in fixtures])
    lights = []
    crystal_positions=[]
    for ob in bpy.context.scene.objects:
        if ob.type != 'MESH' or ob.hide_render:continue
        centers=[p.center for p in ob.data.polygons if 'env_crystal' in ob.data.materials[p.material_index].name]
        if centers:
            center=sum(centers,centers[0]*0)/len(centers)
            crystal_positions.append(np.array(ob.matrix_world @ center)/SCALE)
    cpos=np.array(crystal_positions)
    for e in inventory["authored_entities"]:
        if e.get("classname") != "light": continue
        p = np.array([float(x) for x in e["origin"].split()])
        distances=np.linalg.norm(fpos-p,axis=1)
        lights.append(dict(keys=e, fire_distance=float(distances.min()),
                           crystal_distance=float(np.linalg.norm(cpos-p,axis=1).min()),
                           intensity=float(e.get("light",300))*float(e.get("scale",1))))
    out = OUT / "lookdev"
    out.mkdir(exist_ok=True)
    report = dict(materials=materials,lights=lights,
        matched_fire_lights=sum(l["fire_distance"]<96 for l in lights),
        unmatched_ambient_lights=[l for l in lights if l["keys"].get("groupname")=="ambient" and l["fire_distance"]>=96])
    (out / "audit.json").write_text(json.dumps(report,indent=2))
    print('Materials with PBR matches',sum(bool(m['matches']) for m in materials),flush=True)
    print('Lights near fire <96 units',report['matched_fire_lights'],flush=True)
    print('Ambient lights away from fires',len(report['unmatched_ambient_lights']),flush=True)
    print('Unmatched ambient:',json.dumps([dict(origin=l['keys']['origin'],fire=l['fire_distance'],crystal=l['crystal_distance'],q=l['intensity']) for l in report['unmatched_ambient_lights']],indent=2),flush=True)
    # Read _nh data as packed technical channels and inspect sign convention.
    normals=[]
    cache=out/'textures';cache.mkdir(exist_ok=True)
    for name in ('textures/korriban/k_wall_nh.tga','textures/korriban/k_basicfloor_nh.tga','textures/korriban/os_basewalk_nh.tga'):
        z,member=index[name];path=cache/Path(name).name;path.write_bytes(z.read(member))
        im=bpy.data.images.load(str(path));im.colorspace_settings.name='Non-Color';im.alpha_mode='CHANNEL_PACKED'
        px=np.array(im.pixels[:]).reshape(im.size[1],im.size[0],4)
        if max(im.size)>512: im.scale(512,512);px=np.array(im.pixels[:]).reshape(512,512,4)
        gy,gx=np.gradient(px[:,:,3]);nx=px[:,:,0]*2-1;ny=px[:,:,1]*2-1
        normals.append(dict(name=name,range=[px.min(axis=(0,1)).tolist(),px.max(axis=(0,1)).tolist()],
            height_grad_x_normal_x_correlation=float(np.corrcoef(gx.ravel(),nx.ravel())[0,1]),
            height_grad_y_normal_y_correlation=float(np.corrcoef(gy.ravel(),ny.ravel())[0,1])))
        bpy.data.images.remove(im)
    report['normal_sign_check']=normals
    (out/'audit.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(normals,indent=2),flush=True)

if __name__=='__main__':main()
