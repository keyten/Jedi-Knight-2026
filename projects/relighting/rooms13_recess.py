"""Measure geometric escape at the recessed t2_rancor grilles from the rooms8 watch list."""
from collections import Counter
import csv,json,io
from PIL import Image
import numpy as np
from .rooms13_views import bg,OUT
from .rooms8_audit import attributes

def run():
    m='t2_rancor'
    fs=bg.bsp.archive_view()
    w=bg.bsp.Bsp(m,fs)
    mask=np.asarray(Image.open(io.BytesIO(bg.bsp.read_member(fs,'textures/rocky_ruins/grate2.png'))))[:,:,3]
    g=bg.Geometry(w,np.ones((32,3)))
    ids,_=attributes(w,g)
    uv=np.zeros((len(g.tri),3,2))
    grating=np.zeros(len(g.tri),bool)
    for i,(lo,hi,name) in g.faces.items():
        if name!='textures/rocky_ruins/grate2':continue
        v=w.verts[w.surface_triangles(i)]
        np.testing.assert_allclose(v['xyz'],g.tri[lo:hi])
        uv[lo:hi]=v['st']
        grating[lo:hi]=True

    def cutout(p,d,hit,t):
        # One shader only. Nearest wrapped mip-zero alpha, no texture filtering.
        hit,t=hit.copy(),t.copy()
        for _ in range(8):
            j=np.flatnonzero((hit>=0)&grating[hit]&(t<128))
            if not len(j):break
            k=hit[j]
            tri=g.tri[k].astype(float)
            rel=p[j]+t[j,None]*d[j]-tri[:,0]
            bary=np.einsum('ni,nij->nj',rel,np.linalg.pinv(tri[:,1:]-tri[:,0:1]))
            st=uv[k,0]+np.einsum('ni,nij->nj',bary,uv[k,1:]-uv[k,0:1])
            x,y=np.floor((st%1)*mask.shape[::-1]).astype(int).T
            j=j[mask[y,x]<128]
            if not len(j):break
            advance=t[j]+.01
            hit[j],more=g.trace(p[j]+advance[:,None]*d[j],d[j])
            t[j]=advance+more
        else:raise ValueError('unresolved grating layers')
        return t
    doc=json.loads((OUT/'after/maps/t2_rancor.lightscene.json').read_bytes())
    keys={'fixture-'+str(i) for i in range(11437,11449)}
    rows=[]
    dirs=bg.sphere(2048)
    for s in doc['sources']:
        if s['id'] not in keys:continue
        e=s['emitter']
        a,b=np.meshgrid((np.arange(8)+.5)/8-.5,(np.arange(4)+.5)/4-.5)
        basis=np.array([e['right'],np.cross(e['direction'],e['right'])])
        p=e['center']+(np.c_[a.ravel(),b.ravel()]*e['size'])@basis
        d=dirs[dirs@e['direction']>0]
        hit,t=g.trace(np.repeat(p,len(d),0),np.tile(d,(len(p),1)))
        faces=Counter(w.shader_names[w.surfs[i]['shader']] for i in ids[hit[(hit>=0)&(t<64)]])
        r=dict(id=s['id'],rays=len(t),**{'reach'+str(n):float(np.mean(t>=n)) for n in (15,32,64,128)},
               materials=json.dumps(faces.most_common(4)))
        masked=cutout(np.repeat(p,len(d),0),np.tile(d,(len(p),1)),hit,t)
        assert np.all(masked>=t)
        r.update({'alpha'+str(n):float(np.mean(masked>=n)) for n in (15,32,64,128)})
        rows.append(r)
    assert len(rows)==12
    for k in ('reach15','reach32','reach64','reach128','alpha32','alpha64','alpha128'):
        print(k,min(r[k] for r in rows),max(r[k] for r in rows))
    print(rows[0])
    with (OUT/'recess.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
if __name__=='__main__':run()
