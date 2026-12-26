"""Check whether the art changes survive dense quadrature of the edited direct terms."""
import csv,json
import numpy as np
from .rooms9_views import OUT,BASE,bg
from .rect_quadrature_audit import metrics,ri

def run(OUT=OUT,BASE=BASE,maps=None,gains=False):
    files=bg.bsp.archive_view()
    manifest=json.loads((OUT/'after/manifest.json').read_bytes())
    result=[]
    for m in maps or ['t2_dpred','t3_hevil','t1_surprise','t1_rail']:
        row=manifest[m]
        keys=row['added']+row['tuned']+row['removed']
        w=bg.bsp.Bsp(m,files)
        g=bg.Geometry(w,np.ones((32,3)))
        a=np.load(OUT/(m+'.npz'))
        ids=np.argsort(a['after']-a['before'])[:10]
        if gains:ids=np.r_[ids,np.argsort(a['after']-a['before'])[-3:]]
        p=a['p'][ids]
        cols={}
        for variant,folder in [('before',BASE),('after',OUT/'after')]:
            doc=json.loads((folder/'maps'/(m+'.lightscene.json')).read_bytes())
            for step in (64,128):
                dc=a[variant][ids].copy()
                for s in doc['sources']:
                    if s['id'] not in keys or s['emitter']['kind']!='rect':continue
                    e=s['emitter']
                    dist=np.linalg.norm(p-e['center'],axis=1)
                    near=(dist<min(s['rangeWorld'],2*max(e['size']))) & ((p-e['center'])@e['direction']>0)
                    if near.any():
                        for sign,k in ((-1,2),(1,step)):
                            dc[near]+=sign*metrics(ri.integrate(g,s,p[near],k))[:,0]
                cols[variant+str(step)]=dc
        for j,i in enumerate(ids):
            result.append(dict(map=m,index=a['fieldIndex'][i],before=a['before'][i],after=a['after'][i],
                               **{k:v[j] for k,v in cols.items()}))
        print(m,cols['before128'][0],cols['after128'][0],int(sum(cols['before128']>cols['after128'])),flush=True)
    with (OUT/'dense.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=result[0].keys())
        w.writeheader()
        w.writerows(result)
if __name__=='__main__':run()
