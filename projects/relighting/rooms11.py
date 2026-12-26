"""Rooms11. Preserve roles and channel ownership while fitting visible diffusers."""
from copy import deepcopy
import numpy as np
from .rooms11_views import BASE,OUT,TARGETS,bg
from .rooms9 import publish,tint
from .rooms10 import crop,prepare

def byss_row(world,s):
    # Four round grilles on one ceiling section. Keep the proven clearance below the frame.
    e=s['emitter']
    v=world.verts[world.surface_triangles(s['origin']['surface'])].reshape(-1)
    u=v['st'][:,0]
    t=(v['xyz']-e['center'])@e['right']
    a,b=np.polyfit(u,t,1)
    assert np.max(abs(a*u+b-t))<.05
    offsets=sorted(a*(i+.5)+b for i in range(int(np.floor(min(u))),int(np.ceil(max(u)))) if min(u)<i+.5<max(u))
    assert len(offsets)==4
    for offset in offsets:
        q=deepcopy(s)
        lamp=q['emitter']
        lamp['center']=(e['center']+np.array(e['right'])*offset).tolist()
        # Include the short side slots. Keep the existing brighter tier over crates.
        lamp['size']=[60.,30.]
        lamp['luminanceNits']=min(390000,e['luminanceNits']*np.prod(e['size'])*.85/7200)
        tint(q,[.74,.89,1])
        yield q

def edit(doc):
    m=doc['map']
    if m in ('t3_byss','vjun1'):world=bg.bsp.Bsp(m,bg.bsp.archive_view())
    out=[]
    for s in doc['sources']:
        e=s['emitter']
        o=s['origin']
        name=o.get('shader',o.get('model','')).split('/')[-1]
        w,h=e.get('size',[0,0])
        power=e.get('luminanceNits',0)
        parts=[s]
        if m=='vjun2':
            if name=='light_prison' and h<3:
                # Narrow returns on a folded housing belong to the same lamp.
                e['luminanceNits']=power*h/np.sqrt(128.)
            elif name=='imp_light.md3':
                e['luminanceNits']=325000 if w>12 else 825000
                tint(s,[.84,.93,1])
        if m=='t3_byss':
            if name=='lights' and o.get('shader')=='textures/byss/lights':
                parts=list(byss_row(world,s))
            elif name=='light_white' and h==16 and w>=128:
                crop(e,.99,.79,.68)
                tint(s,[.78,.92,1])
            elif name=='byss_basic1_piller_light' and h>=15 and 63<w<100:
                # Cool narrow kick at floor level. Keep the red band visible.
                crop(e,.92,.64,.72)
                tint(s,[.73,.86,1])
        if m=='vjun3':
            if name=='archway_lights':
                # Slide the light into the inset on the bevel, retaining the air gap.
                offset=7.5 if s['id']=='arch-446' else -7.5
                e['center']=(e['center']+offset*np.cross(e['direction'],e['right'])).tolist()
                tint(s,[1,.93,.8])
                if s['id']=='arch-436':e['luminanceNits']=184000
            elif name=='light_white' and np.allclose([w,h],[12,12]) and e['direction'][2]>.99:
                crop(e,.82,.82,.59)
                tint(s,[1,.88,.81])
            elif name=='light_vjun' and np.allclose([w,h],[64,16]) and power>70000:
                crop(e,.89,.66,.67)
            elif name=='light_blue' and np.allclose([w,h],[12,12]):
                tint(s,[.66,.79,1])
                e['luminanceNits']=585000
        if m=='vjun1':
            if name=='light_vjun' and h==40 and w>=146:
                # Map the vertical white lenses, including the clipped second repeat at the seam.
                v=world.verts[world.surface_triangles(o['surface'])].reshape(-1)
                u=v['st'][:,0]
                t=(v['xyz']-e['center'])@e['right']
                a,b=np.polyfit(u,t,1)
                assert np.max(abs(a*u+b-t))<.1
                parts=[]
                for i in range(-1,2):
                    lo=max(min(u),i+.055)
                    hi=min(max(u),i+.945)
                    if hi-lo<.04:continue
                    q=deepcopy(s)
                    lamp=q['emitter']
                    lamp['center']=(e['center']+np.array(e['right'])*(a*(lo+hi)/2+b)).tolist()
                    lamp['size']=[float(abs(a)*(hi-lo)),21.]
                    lamp['luminanceNits']=power*1.62
                    tint(q,[.8,.91,1])
                    parts.append(q)
                parts.sort(key=lambda q:-q['emitter']['size'][0])
            elif name=='light_vjun_amber' and 144<=w<=152 and h==32:
                crop(e,.89,.63,.83)
                tint(s,[1,.51,.16])
            elif name=='light_hanger':
                crop(e,.89,.61,.74 if power>80000 else .91)
                tint(s,[.9,.96,1])
        if m=='taspir2':
            if name=='lamp2_bulb' and w==2208:
                parts=[deepcopy(s) for i in range(6)]
                for i,q in enumerate(parts):
                    lamp=q['emitter']
                    lamp['center']=(e['center']+(i-2.5)*368*np.array(e['right'])).tolist()
                    lamp['size']=[368,h*.9]
                    lamp['luminanceNits']=power/.9
                    q['rangeWorld']=740.
            elif name=='lamp2_bulb' and np.allclose([w,h],[32,24]):
                crop(e,.90,.9,.78)
                tint(s,[1,.9,.61])
            elif name=='lamp2_bulb' and w<=12 and power>250000:
                e['luminanceNits']=114000
            elif name=='lightnew' and w==128 and h==32:
                crop(e,.96,.72,.80)
                tint(s,[.62,.91,1])
        assert parts
        for i,q in enumerate(parts):
            if i:q['id']+='-r11'+str(i)
            out.append(q)
    doc['sources']=out

if __name__=='__main__':publish(BASE,OUT,TARGETS,edit,'rooms11',prepare)
