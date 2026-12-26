"""Explain the t3_bounty low-light crossings with independent source groups."""
import csv,json
from collections import Counter
import numpy as np
from .rooms12_views import BASE,OUT,SH,bg
from .adaptive_grid import Y

def audit():
    m='t3_bounty'
    a=np.load(OUT/(m+'.npz'))
    b,g=a['before'],a['after']
    idx=np.unique(np.r_[np.flatnonzero((b>=.01)&(g<.01)),np.argmin(g-b),np.argmax(g-b)])
    p=a['p'][idx]
    rho=np.fromfile(SH/'interiors/layers/maps'/m/'lighting/grid.rho','<f4').reshape(32,3).astype(float)
    geom=bg.Geometry(bg.bsp.Bsp(m,bg.bsp.archive_view()),rho)
    row=json.loads((OUT/'after/manifest.json').read_bytes())[m]
    keys=set(row['removed']+row['tuned']+row['added'])
    delta={k:np.zeros(len(p)) for k in ('endcaps','floor','panels')}
    for sign,d in [(-1,BASE),(1,OUT/'after')]:
        doc=json.loads((d/'maps'/(m+'.lightscene.json')).read_bytes())
        doc['environment']=dict(dome=None,directional=None)
        groups={k:[] for k in delta}
        for s in doc['sources']:
            key=s['id']
            if key in keys:
                group='endcaps' if key in row['removed'] else 'floor' if key.startswith('model-') else 'panels'
                groups[group].append(s)
        for k,sources in groups.items():
            if sources:
                doc['sources']=sources
                delta[k]+=sign*(bg.bake(geom,doc,{},p)[:,0]@Y)*.2820947918e-4
    np.testing.assert_allclose(sum(delta.values()),g[idx]-b[idx],atol=1.e-7)
    result=[]
    for j,i in enumerate(idx):
        v={k:d[j] for k,d in delta.items()}
        result.append(dict(fieldIndex=a['fieldIndex'][i],x=p[j,0],y=p[j,1],z=p[j,2],before=b[i],after=g[i],
            crossed=int(b[i]>=.01 and g[i]<.01),main=min(v,key=v.get),**v))
    print(Counter(r['main'] for r in result if r['crossed']))
    print(min(result,key=lambda r:r['after']-r['before']))
    with (OUT/'bounty.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=result[0]);w.writeheader();w.writerows(result)
if __name__=='__main__':audit()
