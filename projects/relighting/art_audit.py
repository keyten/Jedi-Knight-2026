"""Campaign art audit. Read-only scene review, separate from adaptive SH validation."""
import csv, json, hashlib, os
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from scipy.spatial import cKDTree
from .rooms6 import ROOT, bg, Y, reflectance
from .rooms5_fx import audit, table

OUT=ROOT.parent/'audit6'
WORK=Path.home()/'.codex/worktrees'
OLD=Path(os.getenv('ART_PROBES',WORK/'sh-local/OpenJK-rend2/build/field'))
PHYS=Path(os.getenv('ART_PHYSICAL',WORK/'sh-physical/OpenJK-rend2/build/audit'))
DOC=Path('docs/grid-motion')
def rows(path):
    with path.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))

def scene(m):
    raw=(ROOT/'maps'/(m+'.lightscene.json')).read_bytes()
    meta=json.loads((ROOT/'manifest.json').read_bytes())[m]
    assert hashlib.sha256(raw).hexdigest()==meta['sha256']
    prior=json.loads((ROOT.parent/'rooms5/manifest.json').read_bytes())[m]
    assert meta['base']==prior['sha256']
    return json.loads(raw),prior['sha256']==meta['sha256']

def center(e):
    return np.array(e['center']) if 'center' in e else np.add(e['start'],e['end'])/2

def scan(m):
    doc,same=scene(m)
    files=bg.bsp.archive_view()
    assert bg.sha(bg.bsp.read_member(files,'maps/'+m+'.bsp'))==doc['bspSha256']
    w=bg.bsp.Bsp(m,files)
    g=bg.Geometry(w,reflectance())
    probes=np.load(OLD/m/'probes.npz')
    p=probes['p'].astype(float)
    motion=np.load(PHYS/(m+'.npz'))['motion']
    receipt=next(x for x in rows(DOC/'physical-errors.csv') if x['map']==m)
    assert int(receipt['peaks'])==np.load(PHYS/(m+'.npz'))['spikes'][2]
    np.testing.assert_allclose(probes['base'][:,0]-probes['truth'][:,0],motion[:,0],equal_nan=True)
    dc=probes['truth'][:,0].copy()
    err=motion[:,2].copy()
    if not same:
        err[:]=np.nan
        for i in range(0,len(p),2048):
            dc[i:i+2048]=bg.bake(g,doc,{},p[i:i+2048])[:,0]@Y*.282094792e-4
    tree=cKDTree(p)
    top=np.zeros(len(p))
    owner=np.full(len(p),-1)
    proxy=np.zeros(len(p))
    direct=np.zeros(len(p))
    lamps=[]
    for k,s in enumerate(doc['sources']):
        ch=s['channels']
        if not (ch['objects'] and ch['direct']):continue
        e=s['emitter']
        assert 'cookie' not in e
        c=center(e)
        radius=s['rangeWorld']
        extra=np.linalg.norm(c-e['start']) if 'start' in e else np.linalg.norm(e.get('size',[0]))/2
        i=np.array(tree.query_ball_point(c,radius+extra),int)
        values=np.zeros(len(i))
        for d,dist,near,value in bg.samples(e,p[i]):
            value*=np.maximum(0,1-(near/radius)**4)**2 if 'luminanceNits' in e else doc['worldUnitsPerMeter']**2*(near<radius)
            mask=(value>0)&(dist>.01)
            if not mask.any():continue
            flux=value[mask,None]*s['colorY1']
            if e['kind']=='spot':flux*=bg.cone(e,-d[mask],{})
            _,t=g.trace(p[i[mask]],d[mask])
            values[mask]+=(flux@Y)*(t>=dist[mask]-.25)*(.282094792**2)*1e-4
        win=values>top[i]
        owner[i[win]]=k
        top[i[win]]=values[win]
        direct[i]+=values
        role=next((f for f in ['bounceProxy','environmentFill','transmissionProxy'] if s.get(f)),'')
        if role:proxy[i]+=values
        lamps.append(dict(map=m,id=s['id'],role=role,specular=int(ch['specular']),hits=int(sum(values>1e-5)),peak=values.max(initial=0)))
    np.savez_compressed(OUT/(m+'.npz'),p=p,dc=dc,err=err,top=top,owner=owner,proxy=proxy,direct=direct)
    print(m,len(p),round(dc.max(),3),flush=True)
    return lamps

def generate():
    audit(out=OUT)
    assert hashlib.sha256((ROOT.parent/'rooms5/manifest.json').read_bytes()).hexdigest()=='23b01c72eb4de7364e1b95a83b4127cfaca6d6f304cd47ece5efad6509c12599'
    with ProcessPoolExecutor(3) as pool:
        table(OUT/'lamps.csv',[l for group in pool.map(scan,sorted(json.loads((ROOT/'manifest.json').read_bytes()))) for l in group])
def clearance(m):
    # Eye height and a small cross for body space, not a navigation mesh.
    world=bg.bsp.Bsp(m,bg.bsp.archive_view())
    g=bg.Geometry(world,reflectance())
    p=np.load(OUT/(m+'.npz'))['p']
    axes=np.vstack(([0,0,-1],[0,0,1],np.eye(3)[:2],-np.eye(3)[:2]))
    traces=[g.trace(p,np.broadcast_to(a,p.shape)) for a in axes]
    h,floor=traces[0]
    ok=(h>=0)&~g.sky[h]&(floor>=20)&(floor<=88)&(np.abs(g.normal[h,2])>.65)
    ok &= (traces[1][1]>12)&(np.min([t for _,t in traces[2:]],axis=0)>14)
    np.save(OUT/(m+'.floor.npy'),ok)
    return m,int(ok.sum())

def floors():
    with ProcessPoolExecutor(2) as pool:
        print(list(pool.map(clearance,sorted(json.loads((ROOT/'manifest.json').read_bytes())))))
def quadrature():
    from functools import partial
    from unittest.mock import patch
    checks=[]
    for x in rows(OUT/'standing.csv'):
        if x['kind']!='hot' or float(x['score'])<.15:continue
        m=x['map']
        doc,_=scene(m)
        lamp=next(s for s in doc['sources'] if s['id']==x['id'])
        if lamp['emitter']['kind']!='rect':continue
        if not checks or m!=checks[-1]['map']:
            g=bg.Geometry(bg.bsp.Bsp(m,bg.bsp.archive_view()),reflectance())
        p=np.load(OUT/(m+'.npz'))['p'][int(x['index'])][None]
        one=dict(doc,sources=[lamp],environment=dict(directional=None,dome=None))
        result=dict(map=m,id=x['id'],xyz=x['xyz'])
        for steps in [2,8,32]:
            with patch.object(bg,'samples',partial(bg.samples,rect_steps=steps)):
                result['n'+str(steps)]=float(bg.illuminate(g,one,{},p)[0,0]@Y*.282094792e-4)
        assert abs(float(x['score'])-result['n2'])<1e-5
        checks.append(result)
    table(OUT/'quadrature.csv',checks)

def analyze():
    table(OUT/'bounce-specular.csv',[x for x in rows(OUT/'lamps.csv')
                                   if x['role']=='bounceProxy' and x['specular']=='1'])
    fx={(i['map'],i['entity']):i for i in rows(OUT/'instances.csv')}
    lit={i['effect'] for i in rows(OUT/'catalog.csv') if i['direct'] or i['nested']}
    links=rows(ROOT/'links.csv')
    linked=set()
    for l in links:
        ids=[(l['map'],e) for e in l['entities'].split()]
        linked.update(ids)
        names={fx[i]['effect'] for i in ids}
        assert len(names)==1
        l['installed']=names.pop()
        l['lit']=int(l['installed'] in lit)
    table(OUT/'links.csv',links)
    original=rows(DOC/'08c/shortlist.csv')
    report=[]
    review=[]
    standing=[]
    prior=[]
    for m in sorted(json.loads((ROOT/'manifest.json').read_bytes())):
        doc,same=scene(m)
        d=dict(np.load(OUT/(m+'.npz')))
        p,dc,err,top,owner,proxy,direct=[d[k] for k in 'p dc err top owner proxy direct'.split()]
        assert np.isfinite(dc).all()
        tree=cKDTree(p)
        floor=np.load(OUT/(m+'.floor.npy'))
        sources=doc['sources']
        live=[x for k,x in fx.items() if k[0]==m and x['origin'] and x['effect'] in lit]
        near=np.full(len(dc),-1)
        if live:
            dist,j=cKDTree([np.fromstring(x['origin'],sep=' ') for x in live]).query(p)
            near[dist<=96]=j[dist<=96]
        def data(i):
            x=live[near[i]] if near[i]>=0 else None
            return dict(map=m,index=i,standing=int(floor[i]),xyz=' '.join('%.2f'%z for z in p[i]),dc=round(dc[i],6),
                        local=round(direct[i],6),proxy=round(proxy[i],6),strongest=round(top[i],6),
                        id=sources[owner[i]]['id'] if owner[i]>=0 else '',
                        effect=x['effect'] if x else '',linked=int((m,x['entity']) in linked) if x else '',
                        SHerror=round(err[i],6) if np.isfinite(err[i]) else ('unsupported' if same else 'stale'))
        for z in original:
            if z['map']==m:
                dist,i=tree.query(np.fromstring(z['xyz'],sep=' '))
                prior.append(dict(**data(i),offset=round(dist,4),previous=z['ref'],kind=z['kind'],zone=z['zone']))
        # Use displacements to distinct positions. A contrast across a wall is a review cue only.
        dd,ii=tree.query(p,k=9)
        jump=np.abs(dc[ii]-dc[:,None])
        jump[(dd>64)|(dd<1)]=0
        contrast=jump.max(axis=1)
        glare=np.array([bool(s['channels']['specular'] and any(s.get(f) for f in
                            ('bounceProxy','environmentFill','transmissionProxy'))) for s in sources]+[False])
        scores={'hot':top,'proxy':proxy,'fakeSpec':top*glare[owner],
                'dark':np.maximum(.01-dc,0)*(near<0),'edge':contrast,
                'grid':np.nan_to_num(abs(err)),'bright':dc}
        summary=dict(map=m,n=len(dc),validSH=int(np.isfinite(err).sum()) if same else 'stale',
                     nearFX=int(sum(near>=0)),median=np.median(dc),p99=np.percentile(dc,99),max=dc.max())
        for kind,limit in zip(scores,[.15,.04,.01,0,.15,.05,.6]):
            v=scores[kind]
            summary[kind]=int(sum(v>limit))
            summary['standing']=int(floor.sum())
            summary[kind+'Standing']=int(sum((v>limit)&floor))
            for pool,output in ((v,review),(np.where(floor,v,-1),standing)):
                selected=[]
                for i in np.argsort(-pool):
                    if pool[i]<0:break
                    if v[i]<=limit and (kind!='hot' or selected or v[i]<=0):break
                    if any(np.linalg.norm(p[i]-p[j])<256 for j in selected):continue
                    selected.append(i)
                    output.append(dict(**data(i),kind=kind,score=round(v[i],6)))
                    if len(selected)>=3:break
        report.append(summary)
    assert len(prior)==len(original) and max(x['offset'] for x in prior)<.01
    for file,items in [('maps',report),('review',review),('standing',standing),('previous',prior)]:table(OUT/(file+'.csv'),items)

if __name__=='__main__':
    generate()
    floors()
    analyze()
    quadrature()
