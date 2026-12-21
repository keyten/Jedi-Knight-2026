"""Attribute changes in absolute step error and crossings of parent quantiles."""
import json
import numpy as np

from .field_tail_cache import PRIOR, OUT, MAPS
from .field_grid import bg, TIERS
from .field_motion import halo, mid, delta
from .field_audit import table


def contributions(b,f,t,g,r):
    # Midpoint product rule, then a secant of abs so signed terms sum to MAE change.
    w = g*r
    old = delta(b-t)
    d = f-b
    terms = np.stack([mid(w)*delta(d),mid(d)*mid(r)*delta(g),mid(d)*mid(g)*delta(r)])
    step = delta(b+w*d-t)
    total = terms.sum(0)
    np.testing.assert_allclose(step-old,total,atol=1e-12)
    change = abs(step)-abs(old)
    factor = np.divide(change,total,out=np.zeros_like(total),where=abs(total)>1e-13)
    return abs(old),abs(step),terms*factor


def read(root,name):
    with np.load(root/(name+".routes.npz")) as d:
        p = d["p"]
        b,f,t = [d[k].reshape(*p.shape[:2],2) for k in ("b","f","t")]
        return p,b,f,t,d["r"].reshape(p.shape[:2])


def geometry(cells,p):
    return halo(bg.cKDTree(np.array(cells)+8).query(p,p=np.inf)[0]) if cells else np.zeros(p.shape[:2])


def extremes(root,tier,method):
    """Largest increases per map, with coordinates and signed attribution."""
    for name in MAPS:
        p,b,f,t,r = read(root,name)
        path = PRIOR if method=="bridge" else OUT
        cells = json.loads((path/(name+".plan")).read_bytes())[str(tier)][method]
        g = geometry(cells,p)
        old,new,terms = contributions(b[:,:,0],f[:,:,0],t[:,:,0],g,r)
        growth = new-old
        for idx in np.argsort(-growth.ravel(),kind="stable")[:10]:
            j,k = np.unravel_index(idx,growth.shape)
            if not growth[j,k]>0:
                break
            x,y,z = p[j,k]
            gradient,blend,support = terms[:,j,k]
            yield dict(routes=root.name,tier=tier,method=method,map=name,route=j,index=k,
                       x=x,y=y,z=z,before=old[j,k],after=new[j,k],gradient=gradient,
                       blend=blend,support=support)


def diagnose(root,tier,method):
    data = {name:read(root,name) for name in MAPS}
    outside = [abs(delta((b-t)[:,:,0])) for name,(_,b,_,t,_) in data.items() if name!="academy1"]
    for name,(p,b,f,t,r) in data.items():
        path = PRIOR if method=="bridge" else OUT
        cells = json.loads((path/(name+".plan")).read_bytes())[str(tier)][method]
        g = geometry(cells,p)
        old,new,terms = contributions(b[:,:,0],f[:,:,0],t[:,:,0],g,r)
        q = np.nanpercentile(old if name=="academy1" else np.vstack(outside),[95,99])
        diff = new-old
        for label,mask in (("all",np.isfinite(diff)),("core",mid(g)==1),
                           ("halo",(mid(g)>0)&(mid(g)<1)),("p95",new>q[0]),("p99",new>q[1])):
            valid = mask & np.isfinite(diff)
            gradient,blend,support = np.sum(terms[:,valid],axis=1)
            row = dict(routes=root.name,tier=tier,method=method,map=name,subset=label,
                       count=int(valid.sum()),growth=diff[valid].sum(),gradient=gradient,
                       blend=blend,support=support)
            if label=="all":
                for k,x in zip((95,99),q):
                    row["threshold"+str(k)] = x
                    row["enter"+str(k)] = int(((old<=x)&(new>x)).sum())
                    row["exit"+str(k)] = int(((old>x)&(new<=x)).sum())
            yield row


if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    rows = [row for tier in TIERS for row in diagnose(PRIOR,tier,"bridge")]
    table(OUT/"baseline.csv",rows)
