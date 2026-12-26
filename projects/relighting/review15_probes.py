"""Estimate dependence on temporary bounce returns at real SH8 sample coordinates."""
from concurrent.futures import ProcessPoolExecutor
import json,numpy as np
from .review15_geometry import BASE,OUT,table,bg,load
from .review15 import rows,Y
SH=OUT.parent/'sh8'

def dense(g,s):
    e=s['emitter']
    u,v=np.meshgrid((np.arange(16)+.5)/16-.5,(np.arange(12)+.5)/12-.5)
    n=np.array(e['direction'])
    p=e['center']+(np.c_[u.ravel(),v.ravel()]*e['size'])@np.array([e['right'],np.cross(n,e['right'])])
    dirs=bg.sphere(1024)
    dirs=dirs[dirs@n>0]
    t=g.trace(np.repeat(p,len(dirs),0),np.tile(dirs,(len(p),1)))[1].reshape(len(p),-1)
    return {'reach'+str(r):round(float(np.mean(t>=r)),6) for r in (15,32,64,128)}

def run(m):
    doc=load(m,BASE)
    proxy=[s for s in doc['sources'] if s.get('bounceProxy') and s['channels']['objects']]
    watch={r['id'] for r in rows('geometry.csv') if r['map']==m and int(r['active']) and r['kind']=='rect' and
           (float(r['point_free64'])<.05 or int(r['point_closed']))}
    if not proxy and not watch:return [],[]
    files=bg.bsp.archive_view()
    rho=np.fromfile(SH/'interiors/layers/maps'/m/'lighting/grid.rho','<f4').reshape(32,3).astype(float)
    g=bg.Geometry(bg.bsp.Bsp(m,files),rho)
    tests=[dict(map=m,id=s['id'],**dense(g,s)) for s in doc['sources'] if s['id'] in watch]
    if not proxy:return [],tests
    a=np.load(SH/'field'/(m+'.npz'))
    p=a['p'][np.load(SH/'field/near'/(m+'.npz'))['clear']|(a['group']==5)]
    indices=[]
    for s in proxy:
        e=s['emitter']
        c=np.array(e['center']) if 'center' in e else np.add(e['start'],e['end'])/2
        dist=np.linalg.norm(p-c,axis=1)
        idx=np.argsort(dist)[:16]
        indices.extend(idx[dist[idx]<s['rangeWorld']])
    p=p[np.unique(indices).astype(int)]
    if not len(p):return [],tests
    if t:=json.loads((BASE/'manifest.json').read_bytes())[m].get('tubeTransport'):
        from .tube_surface import configure
        configure(g,doc,t)
    assert not any('cookie' in s['emitter'] for s in doc['sources'])
    def dc(scene):return (bg.bake(g,scene,{},p)[:,0]@Y)*.2820947918e-4
    full=dc(doc)
    bounce=dc(dict(doc,sources=proxy,environment=dict(dome=None,directional=None)))
    assert np.all(bounce<=full+1e-6)
    print(m,len(p),len(tests),flush=True)
    return [dict(map=m,x=q[0],y=q[1],z=q[2],full=b,proxy=c,without=max(0,b-c)) for q,b,c in zip(p,full,bounce)],tests

if __name__=='__main__':
    with ProcessPoolExecutor(3) as pool:res=list(pool.map(run,sorted(json.loads((BASE/'manifest.json').read_bytes()))))
    for i,name in enumerate(('returns','dense')):table(OUT/(name+'.csv'),[r for result in res for r in result[i]])
