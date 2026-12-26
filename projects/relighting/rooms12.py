"""Rooms12. Keep light on the visible apertures and preserve FX ownership."""
from copy import deepcopy
import numpy as np
from scipy.spatial import ConvexHull
from .rooms12_views import BASE,OUT,TARGETS,bg
from .rooms9 import publish,tint
from .rooms10 import crop,prepare

def bounds(world,s):
    return world.verts[world.surface_triangles(s['origin']['surface'])].reshape(-1)

def lit_ranges(lo,hi,a,b):
    return [(max(lo,k+a),min(hi,k+b)) for k in range(int(np.floor(lo)),int(np.ceil(hi)))
            if max(lo,k+a)<min(hi,k+b)]

def aperture(world,s):
    # Include the three bars in a single soft rectangle. The dark endcaps wrap across U=0.
    v=bounds(world,s)
    if s['id']=='fixture-17780':
        # BSP merged a separate, unlit lower lip with a remote UV island.
        assert np.all(v[6:]['st'][:,0]<.13)
        v=v[:6]
    uv=v['st'].astype(float)
    lo,hi=uv.min(0),uv.max(0)
    u=lit_ranges(lo[0],hi[0],.232,.799)
    t=lit_ranges(lo[1],hi[1],.132,.852)
    if not u or not t:return []
    parts=[]
    for r in u:
        for h in t:
            q=deepcopy(s)
            if parts:q['id']+='-r12'+str(len(parts))
            fit(q,v,uv,r,h,len(u)*len(t))
            parts.append(q)
    return parts

def fit(s,v,uv,u,t,count):
    e=s['emitter']
    basis=np.array([e['right'],np.cross(e['direction'],e['right'])])
    xy=(v['xyz']-e['center'])@basis.T
    a=np.c_[uv,np.ones(len(v))]
    transform=np.linalg.lstsq(a,xy,rcond=None)[0]
    assert np.max(abs(a@transform-xy))<.1
    mid=np.array([np.mean(u),np.mean(t),1])@transform
    span=np.array([np.ptp(u),np.ptp(t)])@abs(transform[:2])
    hull=ConvexHull(xy).equations
    scale=min(1.,np.min((-hull[:,2]-hull[:,:2]@mid)/(abs(hull[:,:2])@(span/2))))
    assert scale>.55,(s['id'],scale)
    e['center']=(e['center']+mid@basis).tolist()
    ratio=span*scale/e['size']
    crop(e,*ratio,min(.84/count,1.85*np.prod(ratio)))
    e['luminanceNits']=min(e['luminanceNits'],36500 if max(span)>50 else 66500)
    tint(s,[.61,.79,1])

def edit(doc):
    m=doc['map']
    if m in ('hoth2','t3_bounty'):world=bg.bsp.Bsp(m,bg.bsp.archive_view())
    out=[]
    for s in doc['sources']:
        e=s['emitter']
        o=s['origin']
        key=s['id']
        name=o.get('shader',o.get('model','')).split('/')[-1]
        w,h=e.get('size',[0,0])
        power=e.get('luminanceNits',0)
        if m=='taspir1':
            if name=='lamp_rotated.md3':
                # Keep the door accents stronger than their twins in quiet passages.
                tint(s,[.78,.85,1])
                if w>40 and power>200000:e['luminanceNits']=186000
                if w<30:e['luminanceNits']=355000
            elif name=='light_ceiling' and np.allclose([w,h],[64,32]):
                crop(e,.87,.74,.78 if power>100000 else .94)
                tint(s,[.96,.98,1])
        if m=='t3_bounty':
            if name=='new_wall1_light':
                out.extend(aperture(world,s))
                continue
            if name=='light_floor.md3':
                tint(s,[1,.85,.65])
                e['luminanceNits']=278000
        if m=='hoth3':
            if key.startswith('pin-'):
                # White inset in a black hood, paired along the route.
                tint(s,[1,.94,.85])
                if power>600000:e['luminanceNits']=525000
            elif key.startswith('bay-ltc-'):
                crop(e,.89,.78,.76)
                tint(s,[.68,.86,1])
            elif name=='light_ceiling' and key.startswith('ltc-'):
                crop(e,.84,.84,.94)
                tint(s,[1,.94,.82])
        if m=='kor1':
            if key.startswith(('aisle','stone-return-')):
                assert s['bounceProxy'] and not s['channels']['specular']
                # Warm bounce under the flame pairs, softer at the stairs.
                if key.startswith('aisle'):
                    e['luminanceNits']=8100
                    tint(s,[1,.55,.21])
                elif s.get('efxBounce'):
                    e['luminanceNits']*=.77
                    tint(s,[1,.62,.29])
                else:
                    e['luminanceNits']*=.83
                    tint(s,[1,.73,.45])
        if m=='hoth2':
            if name=='light_01b':
                uv=bounds(world,s)['st'].astype(float)
                lo,hi=uv.min(0),uv.max(0)
                if not lit_ranges(lo[0],hi[0],.34,.69) or not lit_ranges(lo[1],hi[1],.30,.69):
                    continue
                # Existing small sources already cover the central lens group.
                if np.allclose([w,h],[18,18]) and power>550000:
                    e['luminanceNits']=465000
                elif w<=12 and power>900000:
                    e['luminanceNits']*=.78
                # Bevelled outer rings can be narrower than an 18x18 emitter.
                basis=np.array([e['right'],np.cross(e['direction'],e['right'])])
                xy=(bounds(world,s)['xyz']-e['center'])@basis.T
                hull=ConvexHull(xy).equations
                scale=min(1.,float(np.min((-hull[:,2]-.2)/(abs(hull[:,:2])@(np.array([w,h])/2)))))
                assert scale>.72
                if scale<1:crop(e,scale,scale,1)
                tint(s,[.84,.91,1])
            elif name=='lights_tube' and np.allclose([w,h],[60,np.sqrt(288)]):
                crop(e,.89,.78,.80)
                tint(s,[.71,.88,1])
        out.append(s)
    doc['sources']=out

REMOVALS={
    't3_bounty':['fixture-'+str(i) for i in (17703,17705,17709,17711,17714,17716,17720,17723,17742,17744,
        17746,17747,17749,17751,17773,17774,17775,17777,17779,17781,17782)],
    'hoth2':['panel-5921-0','panel-5922-0']}

if __name__=='__main__':publish(BASE,OUT,TARGETS,edit,'rooms12',prepare,REMOVALS)
