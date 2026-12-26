"""Retrace both complete scenes, independent of the older SH8 cache."""
import json,csv,hashlib
import numpy as np
from .rooms14_views import BASE,OUT,MAPS,SH,bg
from .adaptive_grid import Y
from .rooms8_audit import escape,attributes,Space

def common(s):
    return s['id'].startswith(('return-dais','return-high-north','return-high-south'))

def measure(m,files):
    old,new=[json.loads((d/'maps'/(m+'.lightscene.json')).read_bytes()) for d in (BASE,OUT/'after')]
    assert [s for s in old['sources'] if not common(s)]==[s for s in new['sources'] if not common(s)]
    assert old['environment']==new['environment']
    w=bg.bsp.Bsp(m,files)
    raw=bg.bsp.read_member(files,'maps/'+m+'.bsp')
    assert hashlib.sha256(raw).hexdigest()==old['bspSha256']==new['bspSha256']
    rho=np.fromfile(SH/'interiors/layers/maps'/m/'lighting/grid.rho','<f4').reshape(32,3).astype(float)
    g=bg.Geometry(w,rho)
    space=Space(bg.bsp.bsp_lumps(raw),w.shader_cflags)
    ids,_=attributes(w,g)
    data=np.load(SH/'field'/(m+'.npz'))
    clear=np.load(SH/'field/near'/(m+'.npz'))['clear']
    p=data['p'][clear|(data['group']==5)]
    test=np.array([[x,y,z] for x in range(-1632,-1183,16) for y in range(-1496,-1335,32) for z in (768,800)])
    p=np.vstack([p,test])
    checks=[]
    arr={}
    for doc,label in [(old,'before'),(new,'after')]:
        checks.extend(dict(stage=label,**r) for r in escape(m,[s for s in doc['sources'] if common(s)],g,w,ids,space))
        arr[label]=np.concatenate([bg.bake(g,doc,{},p[i:i+1024]) for i in range(0,len(p),1024)])
        dc=arr[label][:,0]@Y*.2820947918e-4
        assert np.isfinite(arr[label]).all() and min(dc)>-1e-6
        print(m,label,len(dc),np.percentile(dc[:-len(test)],[10,50,90,100]),np.percentile(dc[-len(test):],[0,50,100]),flush=True)
    with (OUT/(m+'-geometry.csv')).open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=checks[0].keys())
        writer.writeheader()
        writer.writerows(checks)
    np.savez_compressed(OUT/(m+'.npz'),p=p,extra=len(test),**arr)
    return new['environment'],sorted([s for s in new['sources'] if common(s)],key=lambda s:s['id'])

if __name__=='__main__':
    files=bg.bsp.archive_view()
    ref=measure(MAPS[1],files)
    for m in MAPS:
        if m!=MAPS[1]:assert measure(m,files)==ref
