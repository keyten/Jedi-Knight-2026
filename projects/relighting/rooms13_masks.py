"""Measure texture contributions of the rejected rooftop trim, allowing JPEG noise."""
import csv,json,io
import numpy as np
from PIL import Image
from .rooms13 import REMOVALS,bounds
from .rooms13_views import BASE,OUT,bg

def audit():
    m='t2_rogue'
    files=bg.bsp.archive_view()
    world=bg.bsp.Bsp(m,files)
    doc=json.loads((BASE/'maps'/(m+'.lightscene.json')).read_bytes())
    mask='textures/rooftop/light_trim_glw.jpg'
    tex=np.asarray(Image.open(io.BytesIO(bg.bsp.read_member(files,mask))).convert('RGB')).max(axis=2)
    h,w=tex.shape
    rows=[]
    for s in doc['sources']:
        if s['origin'].get('shader')!='textures/rooftop/light_trim':continue
        st=bounds(world,s)['st'].astype(float)
        lo,hi=st.min(0),st.max(0)
        x,y=[np.arange(int(np.floor(l*n))-1,int(np.ceil(r*n))+1)%n for l,r,n in zip(lo,hi,(w,h))]
        v=tex[np.ix_(y,x)]
        rows.append(dict(id=s['id'],peak=int(v.max()),mean=float(v.mean()),u0=lo[0],u1=hi[0],v0=lo[1],v1=hi[1]))
    dim=[r for r in rows if r['peak']<20]
    assert sorted(r['id'] for r in dim)==REMOVALS[m]
    for r in dim:print(r['id'],r['peak'],round(r['mean'],2))
    with (OUT/'trim.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
if __name__=='__main__':audit()
