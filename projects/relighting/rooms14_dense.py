"""Replace only the local direct terms with dense integration at the shared anchors."""
import csv,json,numpy as np
from .rooms14_check import bg,OUT,BASE,Y,common
from .rect_quadrature_audit import metrics,ri
from copy import deepcopy

def run():
    m='academy2'
    a=np.load(OUT/(m+'.npz'))
    g=bg.Geometry(bg.bsp.Bsp(m,bg.bsp.archive_view()),np.ones((32,3)))
    b,c=[a[k][:,0]@Y*.2820947918e-4 for k in ('before','after')]
    order=np.argsort(c-b)
    idx=np.unique(np.r_[order[:6],order[-6:],np.arange(len(b)-int(a['extra']),len(b),9)])
    p=a['p'][idx]
    cols=dict(index=idx,before=b[idx],after=c[idx])
    for label,folder in [('before',BASE),('after',OUT/'after')]:
        lights=[s for s in json.loads((folder/'maps'/(m+'.lightscene.json')).read_bytes())['sources'] if common(s)]
        def integrate(s,k):return metrics(ri.integrate(g,s,p,k))[:,0]
        low=sum(integrate(s,2) for s in lights)
        for step in (32,64):
            cols[label+str(step)]=cols[label]-low+sum(integrate(s,step) for s in lights)
        if label=='after':
            tiles=[s for s in lights if s['id'].startswith('return-dais')]
            single=deepcopy(tiles[0])
            single['emitter'].update(center=[-1408,-1416,724],size=[480,184])
            cols['unsplit']=c[idx]-sum(integrate(s,2) for s in tiles)+integrate(single,2)
    with (OUT/'dense.csv').open('w',newline='') as f:
        w=csv.writer(f)
        w.writerow(cols.keys())
        w.writerows(zip(*cols.values()))
    print({k:v[b[idx].argmax()] for k,v in cols.items()})
    for k in ('after','unsplit','after32'):
        print(k,np.percentile(abs(cols[k]-cols['after64'])[idx>=len(b)-int(a['extra'])],[50,95,100]))
if __name__=='__main__':run()
