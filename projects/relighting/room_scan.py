"""Map-wide receiver triage. Compare legacy L1, visible lightmaps and traced LightScene."""
import json
import io
import sys
import numpy as np
from pathlib import Path
from PIL import Image
from .grid_lightmap import bg, attributes, linear_page, bilinear, Y, decode

ROOT=Path('build/relighting/rooms')
SOURCE=ROOT.parent/'deep/review/maps'
MAPS=sorted(f.name.split('.')[0] for f in SOURCE.glob('*.lightscene.json'))


def legacy(world,raw,p):
    lumps=bg.bsp.bsp_lumps(raw)
    old=np.frombuffer(lumps[15],"u1").reshape(-1,30)[np.frombuffer(lumps[17],"<u2")]
    step=np.array(world.worldspawn.get("gridsize","64 64 128").split(),float)
    origin=np.ceil(world.models[0]["mins"]/step)*step
    dims=(np.floor(world.models[0]["maxs"]/step)-origin/step+1).astype(int)
    assert len(old)==np.prod(dims)
    x=(p-origin)/step
    corners=np.floor(x).astype(int)[:,None,:]+np.indices((2,2,2)).reshape(3,-1).T
    inside=((corners>=0)&(corners<dims)).all(2)
    ids=np.ravel_multi_index(corners[:,:,::-1].transpose(2,0,1),dims[::-1],mode='clip')
    values=old[ids]
    w=np.prod(1-abs(x[:,None,:]-corners),2)*inside*(values[:,:,24]!=255)
    styled=((values[:,:,24:28]!=[0,255,255,255]).any(2)&(w>0)).any(1)
    total=w.sum(1)
    rgb=.6*decode(values[:,:,:3])+.25*decode(values[:,:,12:15])
    return (w*(rgb@Y)).sum(1)/np.maximum(total,1e-9),styled,total


def walls(w,g,p,count=64,*,samples=False):
    ids,coords=attributes(w,g)
    d=np.tile(bg.sphere(count),(len(p),1))
    o=np.repeat(p,count,axis=0)
    hit,t=g.trace(o,d)
    surf=w.surfs[ids[hit]]
    page=surf['lmnum'][:,0]
    valid=((hit>=0)&~g.sky[hit]&(t>1)&(t<480)&(page>=0)&(page<len(w.pages))
           &(surf['lmstyles']==[0,255,255,255]).all(1))
    h=hit[valid]
    a,b,c=g.tri[h].astype(float).transpose(1,0,2)
    q=o[valid]+t[valid,None]*d[valid]-a
    n=np.cross(b-a,c-a)
    n/=np.maximum(bg.dot(n,n)[:,None],1e-25)
    u=bg.dot(np.cross(q,c-a),n)
    v=bg.dot(np.cross(b-a,q),n)
    uv=np.einsum('ij,ijk->ik',np.column_stack((1-u-v,u,v)),coords[h,:,:2])
    lm=np.zeros((len(h),3))
    for k in np.unique(page[valid]):
        mask=page[valid]==k
        lm[mask]=bilinear(linear_page(w.pages[k]),uv[mask],False)
    if samples:
        return np.flatnonzero(valid)//count,t[valid],lm
    values=np.zeros(len(hit))
    values[valid]=lm@Y
    values=values.reshape(-1,count)
    support=valid.reshape(-1,count).sum(1)
    level=values.sum(1)/np.maximum(support,1)
    sky=((hit>=0)&g.sky[hit]).reshape(-1,count).mean(1)
    return level,support,sky


def points(m,w):
    views=json.loads((ROOT.parent/m/'survey/index.json').read_bytes())['views']
    eyes=[v['pose'][:3] for v in views]
    more=[]
    for e in w.entities:
        k=e['keys']
        if k.get('classname','').lower().startswith(('waypoint','info_player','npc_')) and 'origin' in k:
            xyz=np.fromstring(k['origin'],sep=' ')
            if xyz.shape==(3,):more.append(xyz+[0,0,24])
    return np.unique(np.round(np.array(eyes+more,float),1),axis=0)


def audit(m,files,variant=None):
    w=bg.bsp.Bsp(m,files)
    raw=bg.bsp.read_member(files,'maps/'+m+'.bsp')
    base=ROOT/variant/'sources' if variant else SOURCE
    src=(base/(m+'.lightscene.json')).read_bytes()
    scene=json.loads(src)
    assert scene['bspSha256']==bg.sha(raw)
    cookies={}
    for s in scene['sources']:
        if 'cookie' in s['emitter']:
            path=s['emitter']['cookie']['path']
            cookies[path]=np.asarray(Image.open(io.BytesIO(bg.bsp.read_member(files,path.lower()))).convert('RGB'))/255
    p=points(m,w)
    p=p[~bg.bsp.in_opaque_brush(raw,w.shader_cflags,p)]
    old,style,total=legacy(w,raw,p)
    rho=np.full((32,3),.25)
    rho[[1,2]]=[.32,.18,.09]
    rho[[3,4,10,13,18,29,30]]=.05
    rho[[5,6,20]]=[.12,.25,.08]
    rho[[8,12,28]]=.5
    rho[14]=.8
    g=bg.Geometry(w,rho)
    if variant:
        prev=np.load(ROOT/(m+'.npz'))
        assert np.array_equal(p,prev['p'])
        cur=bg.bake(g,scene,cookies,p)[:,0]@Y*.282094792e-4
        np.savez(base.parent/(m+'.npz'),cur=cur,sha=bg.sha(src))
        delta=cur-prev['cur']
        seen=(~prev['style'])&(prev['total']>=.5)
        high=seen&(cur>prev['old']*2)&(delta>.015)
        print(m,'gain>.01',sum(delta>.01),'drop>.01',sum(delta<-.01),
              'over',sum(high),'max',round(delta.max(),3),flush=True)
        return
    lm,n,sky=walls(w,g,p)
    cur=bg.bake(g,scene,cookies,p)[:,0]@Y*.282094792e-4
    direct=bg.illuminate(g,scene,cookies,p)[:,0]@Y*.282094792e-4
    ev=np.log2((old+.005)/(cur+.005))
    good=(~style)&(total>=.5)&(old>.055)&(n>=8)&(lm>.07)&(ev>1.35)
    score=np.maximum(ev,0)*np.sqrt(old*np.minimum(lm,.5))*np.minimum(1,n/24)/(1+sky*3)
    # Non-transitive grouping. Require line of sight to the highest-scoring member.
    group=np.zeros(len(p),int)
    clusters=[]
    for i in np.argsort(-score):
        if not good[i] or group[i]:continue
        dist=np.linalg.norm(p-p[i],axis=1)
        js=np.flatnonzero(good&(group==0)&(dist>0)&(dist<420)&(abs(p[:,2]-p[i,2])<144))
        if len(js):
            _,t=g.trace(p[js],bg.unit(p[i]-p[js]))
            js=js[t>=dist[js]-.1]
        group[np.r_[i,js]]=len(clusters)+1
        clusters.append(int(i))
    np.savez(ROOT/(m+'.npz'),p=p,old=old,style=style,total=total,lm=lm,n=n,sky=sky,cur=cur,
             direct=direct,ev=ev,score=score,group=group,clusters=np.array(clusters,int),sha=bg.sha(src))
    print(m,len(p),good.sum(),len(clusters),sum(np.bincount(group)[1:]>=2),flush=True)


if __name__=='__main__':
    ROOT.mkdir(parents=True,exist_ok=True)
    files=bg.bsp.archive_view()
    variant=sys.argv[2] if sys.argv[1:2]==['--variant'] else None
    if variant:assert variant.isalnum()
    for m in (sys.argv[3:] if variant else sys.argv[1:]) or MAPS:
        assert m in MAPS
        audit(m,files,variant)
