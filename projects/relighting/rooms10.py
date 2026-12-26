"""Map physical diffusers to their lit footprints in the stock BSP."""
from copy import deepcopy
import numpy as np
from .rooms10_views import BASE,OUT,TARGETS,bg
from .rooms9 import publish,tint

def crop(e,u,v,power):
    w,h=e['size']
    e['size']=[w*u,h*v]
    e['luminanceNits']*=power/(u*v)

def strip(world,s):
    # factory/tracklight_glow at u 6..16 of 256. Position each repeat in BSP space.
    e=s['emitter']
    v=world.verts[world.surface_triangles(s['origin']['surface'])].reshape(-1)
    uv=v['st'].astype(float)
    A=np.c_[uv,np.ones(len(v))]
    xyz=np.linalg.lstsq(A,v['xyz'],rcond=None)[0]
    assert np.max(abs(A@xyz-v['xyz']))<.1
    lo,hi=uv[:,0].min(),uv[:,0].max()
    assert np.allclose([uv[:,1].min(),uv[:,1].max()],[0,1],atol=.002)
    for n in range(int(np.floor(lo)),int(np.ceil(hi))):
        u=n+11.5/256
        if not lo<u<hi:continue
        # First two windows on 11645 are inside a solid caulk brush.
        if s['id']=='fixture-11645' and n in (-3,-2):continue
        q=deepcopy(s)
        lamp=q['emitter']
        lamp['center']=([u,.5,1]@xyz+2*np.array(e['direction'])).tolist()
        lamp['size']=[np.linalg.norm(xyz[0])*0.052,22.]
        # Small navigation lights, with a cap on close highlights.
        lamp['luminanceNits']=118000
        tint(q,[1,.74,.34])
        yield q

def edit(doc):
    m=doc['map']
    if m=='t1_fatal':world=bg.bsp.Bsp(m,bg.bsp.archive_view())
    out=[]
    for s in doc['sources']:
        e=s['emitter']
        o=s['origin']
        name=o.get('shader',o.get('model','')).split('/')[-1]
        parts=[s]
        if m=='t1_sour':
            if name=='wall_light.md3':
                # White glass against ochre plaster. Keep the stronger tier by the doors.
                tint(s,[1,.89,.72])
                e['luminanceNits']=472000 if e['luminanceNits']>600000 else 385000
            elif name=='light_yellow' and np.allclose(e['size'],[64,64]):
                # Keep one broad soft source for the four warm squares.
                crop(e,.88,.88,.96)
        if m=='t1_danger':
            if name=='light_danger':
                crop(e,.6,.42,.78)
                tint(s,[1,.69,.15])
            elif name=='light_01b':
                crop(e,.36,.36,.76)
                tint(s,[.95,.98,1])
            elif name=='light_danger2':
                crop(e,.76,.83,.94)
                tint(s,[1,.83,.54])
        if m=='t2_wedge':
            if name=='pillar_light':
                assert np.allclose(e['size'],[612,90.509668])
                parts=[deepcopy(s) for _ in range(3)]
                for q,d in zip(parts,[0,-204,204]):
                    a=q['emitter']
                    a['center']=(np.array(e['center'])+d*np.array(e['right'])).tolist()
                    a['size']=[62,46]
                    a['luminanceNits']=4800
                    tint(q,[1,.92,.55])
            elif name=='light_hanger':
                crop(e,.89,.61,.89)
                tint(s,[.90,.96,1])
        if m=='t1_fatal':
            if name=='tracklight':
                parts=list(strip(world,s))
            elif name=='u_light02':
                # Bevels cut into the corners of some of the floor and soffit sockets.
                from scipy.spatial import ConvexHull
                v=world.verts[world.surface_triangles(o['surface'])].reshape(-1)['xyz']
                basis=np.array([e['right'],np.cross(e['direction'],e['right'])])
                hull=ConvexHull((v-e['center'])@basis.T).equations
                span=np.abs(hull[:,:2])@(np.array(e['size'])*[.42,.26])
                scale=min(1,float(min((-hull[:,2]-.25)/span)))
                assert scale>.65
                crop(e,.84*scale,.52*scale,.78)
                tint(s,[.68,.93,1])
        if m=='t3_rift':
            # Keep the accent tier above identical regular crystals, below the old 3.5x.
            cap={'crystal_lamp.md3':355000,'crystal_pilar.md3':155000,'crystal_wall_lamp.md3':138000}
            if name in cap and e['luminanceNits']>cap[name]:
                e['luminanceNits']=cap[name]
                if name=='crystal_lamp.md3':tint(s,[.63,.46,1.32])
        for i,q in enumerate(parts):
            if i:q['id']+='-r10'+str(i)
            out.append(q)
    doc['sources']=out

def prepare(row):
    from .tube_surface import settings
    if c:=row.get('tubeTransport'):
        current=settings(c['ids'],c['glass'])
        assert dict(c,baker=current['baker'])==current
        row['tubeTransport']=current

if __name__=='__main__':publish(BASE,OUT,TARGETS,edit,'rooms10',prepare,{'t1_fatal':['fixture-11643']})
