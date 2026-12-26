"""How much direct irradiance survives around the worst apparent occluders?"""
import numpy as np
from .review15_probes import BASE,OUT,SH,load,bg,rows,table
from .rect_quadrature_audit import ri,metrics

def main():
    data=rows('dense.csv')
    files=bg.bsp.archive_view()
    for m in sorted(set(r['map'] for r in data)):
        sources={s['id']:s for s in load(m,BASE)['sources']}
        g=bg.Geometry(bg.bsp.Bsp(m,files),np.ones((32,3)))
        a=np.load(SH/'field'/(m+'.npz'))
        p=a['p'][np.load(SH/'field/near'/(m+'.npz'))['clear']|(a['group']==5)]
        for r in data:
            if r['map']!=m:continue
            s=sources[r['id']]
            e=s['emitter']
            rel=p-e['center']
            dist=np.linalg.norm(rel,axis=1)
            idx=np.flatnonzero((rel@e['direction']>0)&(dist<s['rangeWorld']))
            idx=idx[np.argsort(dist[idx])[:128]]
            r.update(material=s['origin'].get('shader',''),tested=len(idx))
            for k in [2,32]:
                dc=metrics(ri.integrate(g,s,p[idx],k))[:,0]
                r['maxDC'+str(k)]=float(dc.max(initial=0))
                r['lit'+str(k)]=int(sum(dc>.0001))
        print(m,flush=True)
    table(OUT/'local.csv',data)
if __name__=='__main__':main()
