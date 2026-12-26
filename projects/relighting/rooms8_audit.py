"""Rooms 8: trace escape from the baker's light samples and inspect emitting world faces."""
from concurrent.futures import ProcessPoolExecutor
from collections import Counter
import json
import numpy as np
from scipy.spatial import cKDTree
from .rooms7_materials import ROOT as BASE,AUDIT,bg,reflectance,attributes,rows,table,center
from .rooms6 import Space,SCAN,digest

ROOT=BASE.parent/'rooms8'
MAPS=sorted(json.loads((BASE/'manifest.json').read_bytes()))

def load(m,folder=BASE):
    raw=(folder/'maps'/(m+'.lightscene.json')).read_bytes()
    assert digest(raw)==json.loads((folder/'manifest.json').read_bytes())[m]['sha256']
    return json.loads(raw)

def samples(e):
    if e['kind']=='tube':
        return e['start']+np.arange(.125,1,.25)[:,None]*np.subtract(e['end'],e['start'])
    if e['kind']=='rect':
        a,b=np.array(e['size'])/4
        return np.array([e['center']+np.multiply(e['right'],i*a)+np.cross(e['direction'],e['right'])*j*b
                         for i in (-1,1) for j in (-1,1)])
    return np.array([e['center']])

def escape(m,lights,g,w,ids,space):
    dirs=bg.sphere(64)
    out=[]
    for s in lights:
        e=s['emitter']
        kind=e['kind']
        q=samples(e)
        if kind=='tube':
            axis=bg.unit(np.subtract(e['end'],e['start']))
            weight=np.sqrt(np.maximum(0,1-(dirs@axis)**2))
        elif kind=='rect':weight=dirs@e['direction']
        elif kind=='spot':weight=bg.cone(e,dirs,{})[:,0]
        else:weight=np.ones(len(dirs))
        d=dirs[weight>0]
        if kind=='spot':
            d=np.vstack([d,e['direction']])
        hit,t=g.trace(np.repeat(q,len(d),0),np.tile(d,(len(q),1)))
        o=s['origin']
        own=set(o.get('surfaces',[]))
        if 'surface' in o:own.add(o['surface'])
        reach=max(8,min(48,s['rangeWorld']*.2,e.get('radius',0)*1.6+15))
        near=(hit>=0)&(t<reach)
        faces=Counter(ids[hit[near]])
        leak=(~near).reshape(len(q),-1).mean(1)
        solid=sum(int(space.leaf(p)[0]<0 or any(max(v)<=0 for _,v in space.nearby(p,.125))) for p in q)
        face=int(faces.most_common(1)[0][0]) if faces else -1
        out.append(dict(map=m,id=s['id'],kind=kind,active=int(s['channels']['direct'] and s['channels']['objects']),
                     origin=o.get('shader',o.get('model',o['kind'])),samples=len(q),solid=solid,
                     nearDistance=round(reach,2),blocked=round(float(near.mean()),4),
                     own=round(sum(faces[i] for i in own)/len(t),4),closed=int(sum(leak==0)),
                     blocker=face,material=w.shader_names[w.surfs[face]['shader']] if face>=0 else '',
                     free64=round(float((t>=64).mean()),4)))
    return out

def scan(m):
    files=bg.bsp.archive_view()
    w=bg.bsp.Bsp(m,files)
    raw=bg.bsp.read_member(files,'maps/'+m+'.bsp')
    doc=load(m)
    assert bg.sha(raw)==doc['bspSha256']
    g=bg.Geometry(w,reflectance())
    ids,_=attributes(w,g)
    space=Space(bg.bsp.bsp_lumps(raw),w.shader_cflags)
    ls=doc['sources']
    rays=escape(m,ls,g,w,ids,space)
    live=[s for s in ls if s['channels']['direct'] and s['channels']['objects']]
    attached={}
    for s in live:
        o=s['origin']
        for i in ([o['surface']] if 'surface' in o else o.get('surfaces',[])):
            attached.setdefault(i,[]).append(s['id'])
    material={x['shader'] for x in rows(BASE/'coverage.csv') if x['map']==m}
    atlas=json.loads((SCAN/'atlas'/m/'faces.json').read_bytes())
    pool=np.load(AUDIT/(m+'.npz'))
    p=pool['p']
    tree=cKDTree(p)
    lamps=cKDTree(np.array([center(s['emitter']) for s in live]))
    faces=[]
    for key,(name,lo,hi,n) in atlas.items():
        if name not in material:continue
        i=int(key)
        c=np.mean([lo,hi],0)
        n=bg.unit(np.asarray(n))
        size=np.sort(np.subtract(hi,lo))
        d,j=lamps.query(c)
        dist,idx=tree.query(c,k=min(32,len(p)))
        v=p[idx]-c
        ok=(dist<512)&(v@n>2)
        vis=[]
        if ok.any():
            _,t=g.trace(p[idx[ok]],bg.unit(-v[ok]))
            vis=idx[ok][t>=dist[ok]-2]
        faces.append(dict(map=m,face=i,shader=name,linked=' '.join(attached.get(i,[])),nearest=live[j]['id'],
                     gap=round(float(d),1),span=round(size[2],1),width=round(size[1],1),visible=len(vis),
                     dc=round(float(np.median(pool['dc'][vis])),6) if len(vis) else '',
                     probe=int(vis[0]) if len(vis) else '',world=int(w.world_first<=i<w.world_first+w.world_surface_count)))
    print(m,len(rays),len(faces),flush=True)
    return rays,faces

if __name__=='__main__':
    ROOT.mkdir(exist_ok=True)
    with ProcessPoolExecutor(3) as pool:result=list(pool.map(scan,MAPS))
    for i,file in enumerate(('escape','faces')):table(ROOT/(file+'.csv'),[x for group in result for x in group[i]])
