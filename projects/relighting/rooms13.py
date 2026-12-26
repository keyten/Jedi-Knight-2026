"""Fit real diffusers and retain the shared Academy hall and Yavin FX ownership."""
from copy import deepcopy
import numpy as np
from scipy.spatial import ConvexHull
from .rooms13_views import BASE,OUT,TARGETS,bg
from .rooms9 import publish,tint
from .rooms10 import crop,prepare
from .rooms12 import bounds,lit_ranges

REMOVALS={'t2_rogue':['fixture-'+str(i) for i in (5683,5858,5859,5916)]}

def trim(world,s,amber):
    v=bounds(world,s)
    uv=v['st'].astype(float)
    e=s['emitter']
    basis=np.array([e['right'],np.cross(e['direction'],e['right'])])
    xy=(v['xyz']-e['center'])@basis.T
    a=np.c_[uv,np.ones(len(v))]
    t=np.linalg.lstsq(a,xy,rcond=None)[0]
    if np.max(abs(a@t-xy))>.05:return [s]  # multiple UV islands
    lo,hi=uv.min(0),uv.max(0)
    u=lit_ranges(lo[0],hi[0],*( (.295,.80) if amber else (.50,.83)))
    z=lit_ranges(lo[1],hi[1],*( (.012,.048) if amber else (.325,.64)))
    if not u or not z:
        assert s['id'] in REMOVALS['t2_rogue'],s['id']
        return []
    if len(z)>1 or abs(t[0,1])>.05 or abs(t[1,0])>.05:return [s]
    u=[pair for pair in u if np.ptp(pair)>.04]
    if not u:return [s]
    # Group repeated distant windows. Resolve individual nearby white ovals.
    if s['id'] in ('fixture-5741','fixture-5804'):
        # First sliver is entirely within the pad or wall.
        assert np.ptp(u[0])<.10
        u=u[1:]
    if amber or (len(u)>2 and s['id']!='fixture-5707'):
        u=[(u[0][0],u[-1][1])]
    parts=[]
    hull=ConvexHull(xy).equations
    for left,right in u:
        mid=np.array([(left+right)/2,np.mean(z),1])@t
        span=np.array([right-left,np.ptp(z)])@abs(t[:2])
        scale=min(1.,np.min((-hull[:,2]-hull[:,:2]@mid)/(abs(hull[:,:2])@(span/2))))
        if scale<.7 or min(span)<1:return [s]
        q=deepcopy(s)
        if parts:q['id']+='-r13'+str(len(parts))
        lamp=q['emitter']
        lamp['center']=(e['center']+mid@basis).tolist()
        ratio=span*scale/e['size']
        crop(lamp,*ratio,min((.55 if amber else .78)/len(u),np.prod(ratio)*(18 if amber else 8)))
        tint(q,[1,.58,.17] if amber else [.62,.69,1])
        parts.append(q)
    return parts

def exposed(parts):
    # Visible spans along the original right vector, sampled at three heights.
    spans={'fixture-11525':[(.44,1)],'fixture-5607':[(.45,1)],'fixture-5611':[(0,.56)],
           'fixture-5832':[(0,.56),(.9,1)],'fixture-5925':[(0,.65)]}
    for s in parts:
        if s['id'] not in spans:
            yield s
            continue
        e=s['emitter']
        for i,(a,b) in enumerate(spans[s['id']]):
            q=deepcopy(s)
            if i:q['id']+='-r13'+str(i)
            lamp=q['emitter']
            lamp['center']=(e['center']+np.array(e['right'])*e['size'][0]*((a+b)/2-.5)).tolist()
            lamp['size'][0]*=b-a
            yield q

def edit(doc):
    m=doc['map']
    if m=='t2_rogue':world=bg.bsp.Bsp(m,bg.bsp.archive_view())
    out=[]
    for s in doc['sources']:
        e=s['emitter']
        o=s['origin']
        name=o.get('shader',o.get('model','')).split('/')[-1]
        w,h=e.get('size',[0,0])
        n=e.get('luminanceNits',0)
        if m=='t2_rancor':
            if name=='grate_light_amber':
                crop(e,.98,.81,.85)
                tint(s,[1,.55,.19])
            elif name=='rocky_light':
                crop(e,.68,.68,.69 if w<10 else .88)
                tint(s,[1,.89,.74])
            elif name=='grate_light' and h==8 and w>=64:
                # Keep light behind the lip, avoid lighting the entire foot of the bar.
                crop(e,.99,.88,.82)
                tint(s,[1,.93,.81])
            elif name=='light_rancor.md3':
                e['luminanceNits']=1220000
                tint(s,[1,.89,.73])
        if m=='t2_rogue':
            if name in ('light_trim','light_trim2'):
                out.extend(trim(world,s,name=='light_trim2'))
                continue
            if name=='lamp.md3':
                e['luminanceNits']=302000
                tint(s,[1,.9,.74])
            if name=='groundlight':
                crop(e,.96,.72,.87)
                tint(s,[.69,.89,1])
            if name=='rooftop_light':
                for i in (-1,1):
                    q=deepcopy(s)
                    if i>0:q['id']+='-r131'
                    lamp=q['emitter']
                    lamp['center']=(np.array(e['center'])+np.array(e['right'])*i*w*.25).tolist()
                    crop(lamp,.38,.69,.38)
                    tint(q,[1,.96,.88])
                    out.append(q)
                continue
        if m in ('yavin1','yavin2') and name=='glowlight.md3':
            tint(s,[1,.73,.37])
            e['luminanceNits']=211000 if n>220000 else 159000
        if m=='yavin2' and name=='supports_light':
            # The round plate includes a dark rim, keep only the frosted centre.
            crop(e,.51,.51,.82)
            tint(s,[1,.87,.53])
        if m=='academy6':
            if name=='met_light01':
                crop(e,.78,.73,.92)
                tint(s,[.46,.94,1])
            elif name=='light_floor.md3':
                e['luminanceNits']=278000
                tint(s,[1,.87,.71])
            elif name=='floorlight.md3':
                e['luminanceNits']=min(n,447000)
                tint(s,[.86,.93,1])
        if m=='yavin1':
            # Same equipment as t1_danger. Retain this map's own power tier.
            if name=='light_danger':
                crop(e,.6,.42,.78)
                tint(s,[1,.69,.15])
            elif name=='light_01b':
                crop(e,.36,.36,.76)
                tint(s,[.95,.98,1])
        out.append(s)
    doc['sources']=list(exposed(out)) if m in ('t2_rancor','t2_rogue') else out

if __name__=='__main__':publish(BASE,OUT,TARGETS,edit,'rooms13',prepare,REMOVALS)
