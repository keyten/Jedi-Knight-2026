"""AIR16. Extend AIR15 with verified bindings and directional fixture profiles."""
import sys, json, hashlib, csv, zipfile
from pathlib import Path
from collections import Counter
root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root/'tools/rend2'), str(root/'build/fog27-top-lamps')]
import audit_fog27k10 as a
import audit_fog27k13 as k
from rank import World, look
b = root/'build/air16'
lib = Path(__file__).parent/'lightscene/fixtures16'
levels = ('hoth3','vjun1','vjun2','vjun3')

def author():
    lib.mkdir(exist_ok=True)
    assets = a.Assets(a.OUT/'authoring-assets')
    additive = a.shell_materials(assets)
    views = {}
    base = json.loads((root/'build/air13/views.json').read_bytes())
    rc = zipfile.ZipFile(a.SCENE)
    for m in levels:
        raw = assets.read('maps/'+m+'.bsp')[0]
        world = World(raw)
        data = rc.read('maps/'+m+'.lightscene.json')
        sources = {s['id']:s for s in json.loads(data)['sources']}
        doc = json.loads((root/'build/fixture27k13/hoth3.json').read_bytes()) if m=='hoth3' else json.loads((lib.parent/'fixtures13'/(m+'.json')).read_bytes())
        assert doc['sceneSha256']==a.digest(data) and doc['bspSha256']==a.digest(raw)
        doc['version']=2
        entries=doc['fixtures']
        original={x['id'] for x in entries}
        faces=a.read_bsp(raw)
        shells=[]
        for face in faces:
            if face['vertices'] and a.shell(face['material'], additive):
                cols=list(zip(*(v['p'] for v in face['vertices'])))
                shells.append((tuple(map(min,cols)),tuple(map(max,cols))))
        occupied={x.get('surface') for x in entries}
        if m!='hoth3':
            for s in sources.values():
                o=s['origin']
                idx=o.get('surface',-1)
                if not k.source_allowed(s) or o['kind']!='shader' or idx in occupied or not 0<=idx<len(faces) or faces[idx]['model']!=0 or a.shell(o['shader'],additive):
                    continue
                item=k.fixture(s,o['shader'],world,a)
                if item and not k.existing_shell(shells,s['emitter'],item,a):
                    entries.append(dict(item,surface=idx,shellSurface=-1))
                    occupied.add(idx)
        poses=views[m]={}
        counts=Counter()
        for x in entries:
            s=sources[x['id']]
            family=x['family'].split('/')[-1]
            e=s['emitter']
            center,right,up,n=k.frame(e,a)
            red='red' in family
            grate='grate' in family
            strip=x['shape']=='curtain'
            # Keep wide grilles and red conduits softer than isolated lenses.
            x.update(strength=1.7 if red else 1.95 if grate else 2.35 if strip else 2.85,
                     density=.000055 if red else .000065 if grate else .000085 if strip else .000099,
                     spread=.10 if strip else .20 if m=='hoth3' else .17,approved=True)
            if x['id'] not in original and min(e['size'])<6:
                x['approved']=False
            if m=='hoth3' and 'modelBinding' in x:
                continue
            if counts[family] or len(poses)>=9 or not x['approved']:continue
            target=k.add(center,n,x['reachWorld']*.39)
            eye=next((p for d in (165,110,80) for axis in (right,up) for sign in (1,-1)
                      for p in [k.add(k.add(center,n,d*.47),axis,sign*d)]
                      if world.clear(p,True,6) and world.visible(p,target,4) and world.visible(p,k.add(center,n,x['startWorld']+2),4)),None)
            if eye:
                poses[x['id']]=look(eye,target)
                counts[family]+=1
        views[m]={**dict(list(base[m].items())[:3]),**poses}
        print(m,len(entries),sum(x['approved'] for x in entries),len(views[m]),flush=True)
        (lib/(m+'.json')).write_text(json.dumps(doc,indent=2)+'\n',encoding='utf8')
    (b/'views.json').write_text(json.dumps(views,indent=2))
    assets.close()

def build():
    b.mkdir(exist_ok=True)
    path=root/'build/air15/air-27z-v14.pk3'
    assert a.digest(path.read_bytes())=='29e3be841b4498cea1d3a254e7ac33d3bad075b8c6fee483b8921feef88898bd'
    with zipfile.ZipFile(path) as prev, zipfile.ZipFile(a.SCENE) as rc:
        files={n:prev.read(n) for n in prev.namelist()}
        for m in levels:
            name='lighting/fixture-beams/'+m+'.json'
            doc=json.loads((lib/(m+'.json')).read_bytes())
            src=rc.read('maps/'+m+'.lightscene.json')
            assert doc['sceneSha256']==a.digest(src) and doc['bspSha256']==json.loads(src)['bspSha256'] and doc['map']==m
            lights={s['id']:s for s in json.loads(src)['sources']}
            ids={x['id'] for x in doc['fixtures']}
            assert {x['id'] for x in json.loads(files[name])['fixtures']}<=ids
            assert len(ids)==len(doc['fixtures'])<=4096
            for x in doc['fixtures']:
                s=lights[x['id']]
                assert k.source_allowed(s) and x['startWorld']+x['edgeWorld']<x['reachWorld']<=min(256,s['rangeWorld'])
                assert 0<x['density']<.0001 and 0<x['strength']<=3 and 0<=x['spread']<=.5
            files[name]=(json.dumps(doc,separators=(',',':'),allow_nan=False)+'\n').encode()
            assert len(files[name])<=2097152
    out=b/'air-27z-v15.pk3'
    with zipfile.ZipFile(out,'w') as z:
        for n,d in sorted(files.items()):z.writestr(zipfile.ZipInfo(n),d,compress_type=zipfile.ZIP_DEFLATED)
    print(a.digest(out.read_bytes()),flush=True)

if __name__=='__main__':
    if '--author' in sys.argv:author()
    build()
