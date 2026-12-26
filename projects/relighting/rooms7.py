"""Rooms 7. Preserve the previous package and bind FX to the current installed stack."""
import json
import numpy as np
from .rooms7_materials import BASE, ROOT, GAME, FOCUS, rows, table
from .rooms5_fx import audit
from .rooms6 import digest, check, FLAGS, compile_scene, Y, SCAN, bg

def art(doc):
    m=doc['map']
    lamps={s['id']:s for s in doc['sources']}
    faces=json.loads((SCAN/'atlas'/m/'faces.json').read_bytes())

    def rect(i,key,size,color,value,radius,offset=(0,0,0),along=None,highlight=True):
        shader,lo,hi,n=faces[str(i)]
        n=bg.unit(np.array(n,float))
        c=np.mean([lo,hi],0)+offset
        right=bg.unit(np.cross([0,0,1],n)) if along is None else np.array(along,float)
        assert abs(n@right)<.001 and np.linalg.norm(right)>.99
        assert abs(n@offset)<.01
        assert key not in lamps
        assert not any(s['origin'].get('surface')==i and not s['id'].startswith('r7-') for s in lamps.values())
        lamps[key]=dict(id=key,origin=dict(kind='shader',surface=i,shader=shader),
            colorY1=(np.array(color)/(color@Y)).tolist(),rangeWorld=radius,
            channels=dict(direct=True,indirect=True,objects=True,specular=highlight,fog=False,shadows=False),
            emitter=dict(kind='rect',center=(c+2*n).tolist(),direction=n.tolist(),right=right.tolist(),
                         size=size,luminanceNits=value))

    if m=='vjun1':
        # Paired sides of four translucent blue displays. Each side lights its own half-space.
        for i in range(11224,11232):
            rect(i,f'r7-tech-{i}',[102,82],[.055,.32,1],3850,265,(0,0,7))
        for j in range(719,727):
            s=lamps[f'model-{j}-0']
            assert s['origin']['model'].endswith('/block_light_wall.md3')
            s['emitter']['luminanceNits']*=.76
    if m=='t1_fatal':
        # Axis samples are occluded by the cylinder itself. Keep the continuous
        # specular tube and put only the diffuse transport on tangent patches.
        for i in range(280,287):
            tube=lamps[f'coolant-{i}']
            tube['channels'].update(direct=False,indirect=False)
            red=i==280
            radius=44 if red else 20
            for side,n in enumerate(([1,0,0],[0,1,0],[-1,0,0],[0,-1,0])):
                # Leave the slab and collar around z=4768..4860 unlit.
                for j,z in enumerate((-548,-248,52,502) if red else (0,)):
                    key=f'r7-coolant-{i}-{side}-{j}'
                    c=np.mean(faces[str(i)][1:3],0)+np.array(n)*(radius+2)+[0,0,z]
                    lamps[key]=dict(id=key,origin=tube['origin'].copy(),rangeWorld=430,
                        colorY1=tube['colorY1'],channels=dict(direct=True,indirect=True,
                            objects=True,specular=False,fog=False,shadows=False),
                        emitter=dict(kind='rect',center=c.tolist(),direction=n,
                            right=[-n[1],n[0],0],size=[56,276] if red else [26,218],
                            luminanceNits=920 if red else 1450))
    if m=='t2_rogue':
        # Different from the adjacent large white office fixtures. Aggregate repeating indicators.
        # The BSP face bounds include the void beyond the doorway.
        for j in range(2):
            rect(5588,f'r7-office-{j}',[164,34],[1,.33,.045],2480,265,
                 (0,(j-1.5)*190,0),[0,1,0],False)
    if m=='t3_stamp':
        # Matched ceiling and floor spots. Reduce only the upward beam at close range.
        for s in lamps.values():
            e=s['emitter']
            if s['id'].startswith('lift-') and e['direction'][2]>.99:
                e['peakCandela']*=.62
        # Local lit patch on the upper lip. It cannot light the conveyor below.
        rect(6594,'r7-track-6594',[36,10],[1,.77,.26],8900,155,(236,82,0),[1,0,0])
    if m=='taspir2':
        # Repeating yellow markers, 64 units apart. Group without a continuous mirror streak.
        for i in (7962,7972):
            for j in range(5):
                rect(i,f'r7-guide-{i}-{j}',[218,6],[1,.74,.045],2350,148,
                     (0,(j-2)*256,0),[0,1,0],False)
        for i in (2789,2791):
            rect(i,f'r7-slat-{i}',[51,102],[.64,.77,1],3200,230)
    doc['sources']=list(lamps.values())

def build():
    (ROOT/'maps').mkdir(parents=True,exist_ok=True)
    audit(GAME,ROOT)
    current={(x['map'],x['entity']):x for x in rows(ROOT/'instances.csv')}
    previous={(x['map'],x['entity']):x for x in rows(BASE/'instances.csv')}
    lit={x['effect'] for x in rows(ROOT/'catalog.csv') if x['direct'] or x['nested']}
    manifest=json.loads((BASE/'manifest.json').read_bytes())
    roles,links,changes=[],[],[]
    coverage=rows(ROOT/'materials.csv')
    for m,entry in manifest.items():
        file=m+'.lightscene.json'
        raw=(BASE/'maps'/file).read_bytes()
        assert digest(raw)==entry['sha256']
        doc=json.loads(raw)
        prior={s['id']:s for s in json.loads(raw)['sources']}
        if m in FOCUS:art(doc)
        for s in doc['sources']:
            if s.get('bounceProxy'):
                s['channels']['specular']=False
            for flag in FLAGS:
                if s.get(flag):
                    roles.append(dict(map=m,id=s['id'],flag=flag,specular=s['channels']['specular']))
            if not (s.get('efx') or s.get('efxBounce')):continue
            b=s.get('efxBounce')
            obj=b or s['origin']
            ids=b['entities'] if b else [obj['fxEntity']]
            names=set()
            for i in ids:
                k=m,str(i)
                assert previous[k]['effect']==obj['effect']
                assert np.allclose(np.fromstring(previous[k]['origin'],sep=' '),np.fromstring(current[k]['origin'],sep=' '))
                names.add(current[k]['effect'])
            assert len(names)==1
            name=names.pop()
            assert name in lit
            if name!=obj['effect']:
                changes.append(dict(map=m,id=s['id'],before=obj['effect'],after=name))
                if not b:obj.setdefault('stockEffect',obj['effect'])
                obj['effect']=name
                if obj.get('stockEffect')==name:del obj['stockEffect']
            if not b:assert not any(s['channels'].values())
            links.append(dict(map=m,id=s['id'],role='bounce' if b else 'direct',effect=name,entities=' '.join(map(str,ids))))
        check(doc)
        compile_scene(doc)
        for x in coverage:
            if x['map']!=m:continue
            emit=[s for s in doc['sources'] if s['channels']['direct'] and s['channels']['objects']
                  and s['origin'].get('shader')==x['shader']]
            x['rooms7NamedLights']=len(emit)
            x['rooms7IDs']=' '.join(s['id'] for s in emit)
        after={s['id']:s for s in doc['sources']}
        assert prior.keys()<=after.keys()
        tuned=sorted(k for k in prior if after[k]!=prior[k])
        added=sorted(after.keys()-prior.keys())
        data=json.dumps(doc,sort_keys=True,separators=(',',':'),allow_nan=False).encode() if tuned or added else raw
        (ROOT/'maps'/file).write_bytes(data)
        manifest[m]=dict(base=digest(raw),sha256=digest(data),bytes=len(data),sources=len(after),
                         added=added,tuned=tuned,removed=[])
    assert len(manifest)==34 and len(links)==380
    (ROOT/'manifest.json').write_text(json.dumps(manifest,indent=2))
    for name,data in [('roles',roles),('links',links),('fx-changes',changes),('coverage',coverage)]:
        table(ROOT/(name+'.csv'),data)
    print([(m,len(x['added']),len(x['tuned'])) for m,x in manifest.items() if x['base']!=x['sha256']])

if __name__=='__main__':build()
