"""Inspect placement and measure same-ray lighting deltas on the campaign audit positions."""
import json
import numpy as np
from concurrent.futures import ProcessPoolExecutor
from .rooms7_materials import ROOT,BASE,AUDIT,FOCUS,bg,reflectance,rows,table
from .rooms6 import Y,Space,digest,FLAGS

def verify():
    manifest=json.loads((ROOT/'manifest.json').read_bytes())
    placed={(x['map'],x['id']):x for x in rows(ROOT/'placement.csv')}
    assert set(placed)=={(m,i) for m,entry in manifest.items() for i in entry['added']}
    for (m,key),test in placed.items():
        # On tangent patches only the middle column is two units from the curved wall.
        assert int(test['solid'])==0 and float(test['clearance'])>=8,(m,key,test)
        assert int(test['anchored'])>=(3 if key.startswith('r7-coolant-') else 9),(m,key,test)
    links={(x['map'],x['id']):x['effect'] for x in rows(ROOT/'links.csv')}
    for m,entry in manifest.items():
        raw,final=[(d/'maps'/(m+'.lightscene.json')).read_bytes() for d in (BASE,ROOT)]
        assert entry['sha256']==digest(final) and entry['base']==digest(raw)
        old={s['id']:s for s in json.loads(raw)['sources']}
        for s in json.loads(final)['sources']:
            key=s['id']
            if key in old:
                assert all(old[key].get(k)==s.get(k) for k in FLAGS)
            if s.get('bounceProxy'):assert not s['channels']['specular']
            if s.get('efx') or s.get('efxBounce'):
                assert links.pop((m,key))==(s.get('efxBounce') or s['origin'])['effect']
            if key.startswith('coolant-') and m=='t1_fatal' and key in entry['tuned']:
                assert s['channels']['specular'] and not (s['channels']['direct'] or s['channels']['indirect'])
    assert not links

def measure(m):
    files=bg.bsp.archive_view()
    world=bg.bsp.Bsp(m,files)
    raw=bg.bsp.read_member(files,'maps/'+m+'.bsp')
    g=bg.Geometry(world,reflectance())
    space=Space(bg.bsp.bsp_lumps(raw),world.shader_cflags)
    before,after=[json.loads((d/'maps'/(m+'.lightscene.json')).read_bytes()) for d in (BASE,ROOT)]
    assert bg.sha(raw)==after['bspSha256']
    prior={s['id']:s for s in before['sources']}
    tests=[]
    for s in after['sources']:
        if s['id'] in prior:continue
        e=s['emitter']
        n,r=np.array(e['direction']),np.array(e['right'])
        a,b=e['size']
        q=np.array([e['center']+r*a*x+np.cross(n,r)*b*y for x in (-.42,0,.42) for y in (-.42,0,.42)])
        _,t=g.trace(q,np.tile(n,(len(q),1)))
        _,back=g.trace(q,np.tile(-n,(len(q),1)))
        solid=sum(int(space.leaf(x)[0]<0 or any(max(v)<=0 for _,v in space.nearby(x,.125))) for x in q)
        tests.append(dict(map=m,id=s['id'],solid=solid,clearance=t.min(),anchored=int(sum(abs(back-2)<.25))))
    data=np.load(AUDIT/(m+'.npz'))
    p=data['p']
    # Trace both sides of the edit with exactly the same quadrature.
    totals=[]
    for doc in (before,after):
        totals.append(np.concatenate([bg.bake(g,doc,{},p[i:i+2048])[:,0]@Y*.282094792e-4 for i in range(0,len(p),2048)]))
    a,b=totals
    delta=b-a
    assert np.all(np.isfinite(delta))
    np.savez_compressed(ROOT/(m+'.npz'),p=p,before=a,after=b)
    summary=dict(map=m,points=len(p),brighter=int(sum(delta>.001)),darker=int(sum(delta<-.001)),
                 maxGain=delta.max(),maxLoss=delta.min(),peakBefore=a.max(),peakAfter=b.max())
    probes=[]
    for x in rows(AUDIT/'previous.csv')+rows(AUDIT/'standing.csv'):
        if x['map']!=m:continue
        i=int(x['index'])
        probes.append(dict(map=m,zone=x.get('zone',''),kind=x['kind'],xyz=x['xyz'],before=a[i],after=b[i]))
    print(summary,flush=True)
    return summary,tests,probes

if __name__=='__main__':
    with ProcessPoolExecutor(3) as pool:results=list(pool.map(measure,FOCUS))
    table(ROOT/'summary.csv',[x[0] for x in results])
    table(ROOT/'placement.csv',[t for x in results for t in x[1]])
    table(ROOT/'samples.csv',[t for x in results for t in x[2]])
    verify()
