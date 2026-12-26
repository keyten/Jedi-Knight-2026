"""Authoring pass on the five reviewed rooms8 scenes. Keep unrelated campaign bytes."""
from copy import deepcopy
import csv,hashlib,json,zipfile
import numpy as np
from .rooms9_views import OUT,BASE,TARGETS
from .export_lightscene import check
from .proxy_roles import compile_scene,FLAGS
from .adaptive_grid import Y

def tint(s,rgb):
    s['colorY1']=(np.array(rgb)/(np.array(rgb)@Y)).tolist()

def pair(s,axis,offset):
    # Keep the original ID on one diffuser, with a stable sibling on the other.
    e=s['emitter']
    c=np.array(e['center'])
    other=deepcopy(s)
    other['id']=s['id']+'-r9b'
    e['center']=(c-offset*axis).tolist()
    other['emitter']['center']=(c+offset*axis).tolist()
    return other

def edit(doc):
    m=doc['map']
    added=[]
    for s in doc['sources']:
        key=s['id']
        o=s['origin']
        e=s['emitter']
        shader=o.get('shader')
        if m=='t3_stamp' and key.startswith('lift-') and e['direction'][2]>.99:
            # 16x16 inset floor lamps. Keep a narrow wash up the rib.
            assert shader=='textures/impdetention/light_white_off'
            e['center'][2]-=8
            e['peakCandela']=42000 if e['center'][2]<200 else 36000
            s['rangeWorld']=288
        elif m=='t2_dpred' and key in ('fixture-9307','fixture-9308','fixture-9334','fixture-9335'):
            # The sloped base maps two complete copies of light_hanger vertically.
            assert np.allclose(e['size'],[128,80])
            e.update(size=[112,24],luminanceNits=46000)
            added.append(pair(s,np.cross(e['direction'],e['right']),20))
        elif m=='t3_hevil' and shader=='textures/h_evil/light2':
            # One emitter per row, not per individual cell of the paired grille.
            w,h=e['size']
            if 65<w<66 and abs(h-32)<.01:
                e.update(size=[25,26],luminanceNits=46500)
                added.append(pair(s,np.array(e['right']),w/4))
            elif 32<w<33 and abs(h-32)<.01 and -.15<e['direction'][2]<-.10:
                e.update(size=[26,26],luminanceNits=56000)
        elif m=='t1_surprise':
            if o.get('model')=='models/map_objects/desert/support.md3':
                x,y,z=e['center']
                if 1600<x<3000 and 4300<y<5650 and abs(z-513)<1:
                    e['luminanceNits']=172000
            elif o.get('model')=='models/map_objects/desert/cave_lamp.md3':
                # Keep Y and the existing three brighter markers, soften the sodium cast.
                tint(s,[1,.62,.15])
            elif shader=='textures/desert/s_light' and 24<e['size'][1]<25:
                e.update(size=[54,18],luminanceNits=56000)
        elif m=='t1_rail':
            i=o.get('surface')
            if i in (6976,6977):
                e.update(size=[7,164],luminanceNits=38000)
            elif i in (6968,6971):
                e.update(size=[6,180],luminanceNits=37000)
            elif i in (4763,4764,4765,4766):
                e.update(size=[36,80 if i in (4765,4766) else 108],luminanceNits=14000 if i in (4765,4766) else 11000)
                tint(s,[1,.91,.58])
            elif i in (8925,8926):
                # Six repeated track modules, including a break between the two banks.
                e.update(size=[266,16],luminanceNits=7300)
                added.append(pair(s,np.array(e['right']),144))
    doc['sources'].extend(added)

def publish(BASE=BASE,OUT=OUT,TARGETS=TARGETS,edit=edit,version='rooms9',prepare=None,removals=None,matte_fills=(),surface_moves=None):
    dest=OUT/'after'
    (dest/'maps').mkdir(exist_ok=True,parents=True)
    manifest=json.loads((BASE/'manifest.json').read_bytes())
    assert len(manifest)==34
    log=[]
    for m,row in manifest.items():
        f='maps/'+m+'.lightscene.json'
        raw=(BASE/f).read_bytes()
        assert hashlib.sha256(raw).hexdigest()==row['sha256']
        old=json.loads(raw)
        doc=deepcopy(old)
        if prepare:prepare(row)
        if m in TARGETS:edit(doc)
        check(doc)
        compile_scene(doc)
        prior={s['id']:s for s in old['sources']}
        updated={s['id']:s for s in doc['sources']}
        removed=sorted(prior.keys()-updated.keys())
        assert removed==(removals or {}).get(m,[])
        log.extend(dict(map=m,id=k,action='remove',before=prior[k],after=None) for k in removed)
        added=sorted(updated.keys()-prior.keys())
        tuned=sorted(k for k in prior.keys() & updated.keys() if prior[k]!=updated[k])
        assert bool(added or tuned or removed)==(m in TARGETS)
        for k in tuned+added:
            s=updated[k]
            parent=prior[k if k in prior else k.rsplit('-',1)[0]]
            if (m,k) in (surface_moves or {}):
                old,new=surface_moves[m,k]
                assert parent['origin']['kind']=='shader' and parent['origin']['surface']==old
                parent=dict(parent,origin=dict(parent['origin'],surface=new))
            if (m,k) in matte_fills:
                assert parent.get('environmentFill') and parent['channels']['specular']
                assert s==dict(parent,channels=dict(parent['channels'],specular=False))
            else:
                assert all(s.get(q)==parent.get(q) for q in ('origin','channels','efx','efxBounce',*FLAGS))
            log.append(dict(map=m,id=k,action='add' if k in added else 'edit',
                            before=prior.get(k),after=s))
        data=json.dumps(doc,sort_keys=True,separators=(',',':'),allow_nan=False).encode() if m in TARGETS else raw
        (dest/f).write_bytes(data)
        row.update(base=row['sha256'],sha256=hashlib.sha256(data).hexdigest(),bytes=len(data),
                   sources=len(updated),added=added,tuned=tuned,removed=removed)
        if m in TARGETS:print(m,len(tuned),len(added),len(updated))
    (dest/'manifest.json').write_text(json.dumps(manifest,indent=2))
    (OUT/'edits.json').write_text(json.dumps(log,indent=2))
    archive=OUT/(version+'-lightscene.zip')
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=7) as z:
        z.write(dest/'manifest.json','manifest.json')
        for m in sorted(manifest):
            f='maps/'+m+'.lightscene.json'
            z.write(dest/f,f)
    with zipfile.ZipFile(archive) as z:
        assert len(z.namelist())==35 and z.testzip() is None
        for m,row in manifest.items():
            assert hashlib.sha256(z.read('maps/'+m+'.lightscene.json')).hexdigest()==row['sha256']
    archive.with_suffix('.sha256').write_text(hashlib.sha256(archive.read_bytes()).hexdigest()+'  '+archive.name+'\n')

if __name__=='__main__':publish()
