"""AIR17. Offline art direction for verified fixtures only. Run from the repo root."""
import csv,json,sys,math,zipfile,hashlib
from pathlib import Path
from collections import Counter
b=Path('build/air17')
lib=Path(__file__).parent/'lightscene/fixtures17'
prefix='lighting/fixture-beams/'
sys.path[:0]=['tools/rend2','build/fog27-top-lamps']
def load(p):return json.loads(Path(p).read_bytes())
def dump(p,d):Path(p).write_text(json.dumps(d,indent=2)+'\n',encoding='utf8')

def profile(m,x,e,crowd):
    f=x['family'].split('/')[-1]
    w,h=e['size']
    strip=max(w,h)>2.6*min(w,h)
    lens=not strip
    # slope along long and short edges, axial fade, beam, halo, emitting fraction
    a,b1,fade,power,halo,fill=.19,.22,.32,.39,.23,.87
    if strip:a,b1,fade,power,halo,fill=.085,.245,.31,.38,.17,.86
    if 'grate' in f:a,b1,fade,power,halo,fill=.08,.26,.30,.31,.15,.83
    if m=='vjun1':power*=.81
    if m=='vjun2' and strip:power,halo=.53,.27
    if m=='vjun3' and 'amber' in f:power,halo=.32,.17
    if 'red' in f or 'signal' in f:
        a,b1,fade,power,halo,fill=.16,.21,.16,.19,.33,.75
        lens=not strip or max(w,h)<65
    if 'light_wall' in f: a,b1,fade,power,halo,fill=.18,.18,.35,.46,.30,.91
    if m.startswith('hoth') and 'ceiling' in f:power,halo,fade=.47,.21,.36
    if 'floor_light' in f:power,halo,fade=.32,.22,.34
    if 'light_rancor' in f:power,halo,fade,a,b1=.50,.34,.40,.24,.24
    if 'bed_lamp' in f:power,halo,fade=.21,.28,.21
    if 'ceiling_light_b' in f:power,halo,fade=.36,.22,.31
    if 'light_post' in f:power,halo,fade=.31,.24,.29
    if 'imp_light' in f:power,halo,fade=.31,.26,.26
    if 's_light_b' in f:power,halo,fade=.27,.14,.31
    if m=='t1_rail':power*=.8
    if m.startswith('taspir'):power*=.84
    if m=='vjun2' and x['id']=='panel-12453-0':power,halo=.60,.35
    factor=max(.54,1/math.sqrt(1+.16*crowd))
    # AIR17 contact sheets: limit overlapping amber portals and the long axial strip.
    if m=='vjun1' and f=='lights3':
        power*=.29
        halo*=.58
        fade=.17
    if m=='vjun1' and f in ('light_vjun','light_vjun_amber'):
        power*=.57
        fade=.22
    if m=='vjun2' and x['id'].startswith('panel-12499-'):
        power*=.29
        halo*=.58
        fade=.18
        b1=.17
    if m=='t1_rail' and f=='light_blue':
        power*=.52
        halo*=.78
        fade=.24
    if m=='t3_stamp' and f=='s_light_b.md3':
        power=.165
        fill=.79
        fade=.23
    u,v=(a,b1) if w>=h else (b1,a)
    return dict(version=1,shape='lens' if lens else 'fan',halfWidth=max(1,round(w*fill/2,3)),
                halfHeight=max(1,round(h*fill/2,3)),spreadU=u,spreadV=v,
                startWorld=0,fadeStart=fade,intensity=round(power*factor,3),halo=round(halo*math.sqrt(factor),3))

def author():
    import audit_fog27k10 as a,audit_fog27k13 as k,audit_fog27k13d as d,rank
    lib.mkdir(parents=True,exist_ok=True)
    assets=a.Assets(a.OUT/'authoring-assets')
    additive=a.shell_materials(assets)
    src=zipfile.ZipFile(a.SCENE)
    base=zipfile.ZipFile('build/air16/air-27z-v15.pk3')
    inv=list(csv.DictReader(open('build/air11/fixtures.csv')))
    maps={Path(n).stem:json.loads(base.read(n)) for n in base.namelist() if n.startswith(prefix)}
    for path,names in [('fixture27k13/zz-27k13-fixtures.pk3',['t2_dpred']),('fixture27k13d/controls/air15-27k13d.pk3',['t2_rancor','t1_fatal'])]:
        with zipfile.ZipFile('build/'+path) as z:
            for m in names:
                doc=json.loads(z.read(prefix+m+'.json'))
                old=maps[m]
                assert all(doc[t]==old[t] for t in ('map','sceneSha256','bspSha256'))
                ids={x['id'] for x in old['fixtures']}
                old['fixtures']+=[x for x in doc['fixtures'] if x['id'] not in ids]
    extra={}
    for m in ['hoth2','taspir1','kor2','t2_wedge']:
        raw=assets.read('maps/'+m+'.bsp')[0]
        data=src.read('maps/'+m+'.lightscene.json')
        assert a.digest(raw)==json.loads(data)['bspSha256']
        ss={s['id']:s for s in json.loads(data)['sources']}
        world=rank.World(raw);ents=a.bsp_entities(raw)
        shells=list(d.stock_bsp_shells(raw,additive))
        items=[];seen=set();extra[m]={}
        for r in inv:
            if r['map']!=m or r['status'] not in ('strip','panel'):continue
            s=ss[r['source']];o=s['origin'];e=s['emitter']
            if not k.source_allowed(s):continue
            row=k.fixture(s,r['family'],world,a)
            if not row or k.existing_shell(shells,e,row,a):continue
            if o['kind']=='shader':
                if 'surface' not in o or o['surface'] in seen or a.shell(o['shader'],additive):continue
                row.update(surface=o['surface'],shellSurface=-1);seen.add(o['surface'])
            else:
                ent=o['entity'];model=o['model'];pose,issues=a.placement(ents[ent],'sp')
                if issues or ents[ent]['fields']['classname']!='misc_model_static':continue
                blob=assets.read(model)[0];meshes=a.decode_md3(blob)['surfaces']
                if any(a.shell(a.material_key(t),additive) for mesh in meshes for t in mesh['shaders']):continue
                mesh=meshes[1 if m=='kor2' else 0]
                try:
                    bind=a.check_aperture(mesh,pose,e)
                    if m=='t2_wedge':
                        siblings=[v for v in ss.values() if v['origin'].get('entity')==ent]
                        bind['aperture']=d.check_fatal(mesh,pose,s,siblings,row,world,shells)
                except ValueError as err:
                    print(m,s['id'],err);continue
                bind.update(path=model,entity=ent,sha256=a.digest(blob),shellFree=True)
                row.update(modelBinding=bind,family=model.split('/')[-1])
            items.append(row)
            center,right,up,n=k.frame(e,a)
            target=k.add(center,n,row['reachWorld']*.36)
            eye=next((p for dist in (150,95,65) for axis in (right,up) for sign in (-1,1)
                      for p in [k.add(k.add(center,n,dist*.52),axis,sign*dist*.8)]
                      if world.clear(p,True,6) and world.visible(p,target,4) and world.visible(p,k.add(center,n,row['startWorld']+1),4)),None)
            if eye:extra[m][s['id']]=rank.look(eye,target)
        print(m,len(items),flush=True)
        if items:maps[m]=dict(map=m,bspSha256=a.digest(raw),sceneSha256=a.digest(data),fixtures=items)
    assets.close()
    dump(b/'extra.json',extra)
    for m,doc in maps.items():
        doc['version']=2
        ss={s['id']:s for s in json.loads(src.read('maps/'+m+'.lightscene.json'))['sources']}
        es={x['id']:ss[x['id']]['emitter'] for x in doc['fixtures']}
        for x in doc['fixtures']:
            e=es[x['id']]
            nearby=sum(1 for t in es.values() if t!=e and math.dist(t['center'],e['center'])<220 and sum(i*j for i,j in zip(e['direction'],t['direction']))>.58)
            x['directional']=profile(m,x,e,nearby)
        dump(lib/(m+'.json'),doc)

def build():
    with zipfile.ZipFile('build/air16/air-27z-v15.pk3') as z:files={n:z.read(n) for n in z.namelist()}
    rc=zipfile.ZipFile('build/lighting-rc/improv_20_lightscene.pk3')
    rows=[]
    for p in sorted(lib.glob('*.json')):
        m=p.stem;doc=load(p);name=prefix+p.name
        data=rc.read('maps/'+m+'.lightscene.json')
        assert doc['map']==m and hashlib.sha256(data).hexdigest()==doc['sceneSha256'] and json.loads(data)['bspSha256']==doc['bspSha256']
        ss={s['id']:s for s in json.loads(data)['sources']}
        ids={x['id'] for x in doc['fixtures']}
        assert len(ids)==len(doc['fixtures'])<=4096
        if name in files:assert ids>={x['id'] for x in json.loads(files[name])['fixtures']}
        for x in doc['fixtures']:
            w,h=ss[x['id']]['emitter']['size'];d=x['directional']
            assert 1<=d['halfWidth']<=w/2 and 1<=d['halfHeight']<=h/2 and 0<=d['halo']<=1 and 0<=d['intensity']<=1,x
        files[name]=json.dumps(doc,separators=(',',':'),allow_nan=False).encode()
        assert len(files[name])<=2097152
        rows.append([m,len(ids),sum(x['approved'] for x in doc['fixtures'])])
    out=b/'air-27z-v16.pk3'
    with zipfile.ZipFile(out,'w') as z:
        for n,v in sorted(files.items()):z.writestr(zipfile.ZipInfo(n),v,compress_type=zipfile.ZIP_DEFLATED)
    print(rows,sum(r[1] for r in rows),hashlib.sha256(out.read_bytes()).hexdigest())
if __name__=='__main__':
    b.mkdir(exist_ok=True)
    if '--author' in sys.argv:author()
    build()
