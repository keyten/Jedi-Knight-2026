"""Fixed SH8 receivers. Direct component only, isolated by family."""
import json
import numpy as np
from .rooms17_views import OUT, BASE, ROOT, FILTERS, bg
from .rect_integral import integrate
from .rect_quadrature_audit import metrics
import csv


def test():
    files = bg.bsp.archive_view()
    rows, strips, worst = [], [], []
    for m in FILTERS:
        print(m,flush=True)
        path = m+'.lightscene.json'
        doc, new = [json.loads((d/'maps'/path).read_bytes()) for d in (BASE, OUT/'pilot')]
        assert bg.sha(bg.bsp.read_member(files,'maps/'+m+'.bsp'))==doc['bspSha256']
        p = np.load(ROOT/'sh8/field'/(m+'.npz'))['p'][np.load(ROOT/'sh8/field/near'/(m+'.npz'))['clear']].astype(float)
        p = np.unique(p,axis=0)
        g = bg.Geometry(bg.bsp.Bsp(m,files),np.ones((32,3)))
        groups = {}
        for s,t in zip(doc['sources'],new['sources'],strict=True):
            assert s['id']==t['id']
            if s!=t:
                assert dict(s,emitter=t['emitter'])==t
                groups.setdefault(s['origin']['model'],[]).append((s,t))
            e=s['emitter']
            if e['kind']!='rect' or max(e['size'])<=100*min(e['size']) or not any(s['channels'].values()): continue
            v = p-e['center']
            n,r = np.array(e['direction']),np.array(e['right'])
            u = np.cross(n,r)
            x,y = np.array(e['size'])/2
            dist = np.sqrt(np.maximum(abs(v@r)-x,0)**2+np.maximum(abs(v@u)-y,0)**2+(v@n)**2)
            q = p[(v@n>0)&(dist<s['rangeWorld'])]
            if not len(q):
                strips.append(dict(map=m,id=s['id'],n=0,peak2='',peak32='',error2='',errorAdaptive=''))
                continue
            a,b,c = [metrics(integrate(g,s,q,k))[:,0] for k in (2,32,'adaptive')]
            assert np.isfinite(a+b+c).all()
            i = int(np.argmax(abs(a-b)))
            pos = q[i:i+1]
            from .rect_integral import correction
            fixed = a[i]+metrics(correction(g,s,pos))[0,0]
            fine = metrics(integrate(g,s,pos,128))[0,0]
            worst.append(dict(map=m,id=s['id'],x=q[i,0],y=q[i,1],z=q[i,2],base=a[i],ref32=b[i],
                              adaptive=c[i],corrected=fixed,ref128=fine))
            strips.append(dict(map=m,id=s['id'],n=len(q),peak2=a.max(),peak32=b.max(),
                               error2=abs(a-b).max(),errorAdaptive=abs(c-b).max()))
        for model,pairs in groups.items():
            before,after=zip(*pairs)
            keep=np.zeros(len(p),bool)
            for s in after:
                keep |= np.linalg.norm(p-s['emitter']['center'],axis=1)<s['rangeWorld']
            q=p[keep]
            def dc(lights):
                d=dict(doc,sources=lights,environment=dict(directional=None,dome=None))
                return metrics(bg.illuminate(g,d,{},q))[:,0]
            a,b=dc(before),dc(after)
            rows.append(dict(map=m,model=model,count=len(pairs),samples=len(q),before=a.sum(),after=b.sum(),
                             litBefore=int(sum(a>=.001)),litAfter=int(sum(b>=.001)),
                             lost=int(sum((a>=.001)&(b<.001))),gained=int(sum((a<.001)&(b>=.001))),
                             peakGain=max(b-a),peakLoss=max(a-b)))
    assert len(strips)==72
    for name,data in [('worst',worst),('strips',strips),('direct',rows)]:
        with (OUT/(name+'.csv')).open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=data[0])
            w.writeheader()
            w.writerows(data)


if __name__=='__main__': test()
