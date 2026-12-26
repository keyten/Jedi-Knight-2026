"""Finish the campaign. All effects retain their existing owner and channels."""
from copy import deepcopy
import numpy as np
from .rooms15_views import BASE,OUT,TARGETS,bg
from .rooms9 import publish,tint
from .rooms10 import crop,prepare
from .rooms8_audit import Space

def tile(s,i):
    q=deepcopy(s)
    if i:q['id']+='-r15'+str(i)
    return q

def pool(s,space):
    # Clip the six trapped corner patches in their own UV frame.
    e=s['emitter']
    basis=np.array([e['right'],np.cross(e['direction'],e['right'])])*np.array(e['size'])[:,None]
    def free(p):return space.leaf(p)[0]>=0 and not any(max(v)<=0 for _,v in space.nearby(p,.125))
    axis=np.linspace(-.5,.5,21)
    mask=np.array([[free(e['center']+np.array([x,y])@basis) for x in axis] for y in axis])
    best=(0,None)
    for a in range(20):
        for b in range(a+1,21):
            row=mask[a:b+1].all(0)
            ends=np.flatnonzero(np.diff(np.r_[False,row,False])).reshape(-1,2)
            for l,r in ends:
                area=(b-a)*(r-1-l)
                if area>best[0]:best=(area,(l,r-1,a,b))
    l,r,a,b=best[1]
    e['center']=(e['center']+np.array([axis[[l,r]].mean(),axis[[a,b]].mean()])@basis).tolist()
    e['size']=(np.array(e['size'])*[(r-l)/20,(b-a)/20]).tolist()
    print(s['id'],best[0]/400)

def edit(doc):
    m=doc['map']
    if m=='kor2':
        files=bg.bsp.archive_view()
        raw=bg.bsp.read_member(files,'maps/kor2.bsp')
        space=Space(bg.bsp.bsp_lumps(raw),bg.bsp.Bsp(m,files).shader_cflags)
    out=[]
    for s in doc['sources']:
        k=s['id']
        e=s['emitter']
        if m=='yavin1b':
            if k.startswith('fixture-'):
                crop(e,.60,.42,.78)
                tint(s,[1,.69,.15])
            if k=='return-aisle':
                tint(s,[1,.95,.84])
                e['luminanceNits']=1680
        if m=='t2_trip':
            # Centre the warm returns on the flat faces of the sandstone vaults.
            if k=='return-passage':
                for i in range(3):
                    t=tile(s,i)
                    t['emitter'].update(center=[16280,13496+224*i,2036],size=[72,224],luminanceNits=4180)
                    tint(t,[1,.87,.69])
                    out.append(t)
                continue
            if k=='return-mountain':
                e.update(center=[-3180,-2212,1848],size=[334,244],luminanceNits=3960)
                tint(s,[1,.9,.75])
            if k=='return-vault':
                e.update(center=[-18240,-5632,2016],size=[358,184],luminanceNits=4720)
                tint(s,[1,.86,.64])
        if m=='t1_inter':
            if k=='return-stone':
                e.update(center=[-64,-215,310],direction=bg.unit(np.array([0.,-6.,-1.])).tolist(),
                         size=[572,172],luminanceNits=2550)
                out.append(s)
                # The disk reaches three separate patches on the ground in this BSP.
                for i,x in enumerate((-336,-80,176),1):
                    t=tile(s,i)
                    t['emitter'].update(center=[x,-460,68],direction=[0,0,1],
                                       size=[88,88],luminanceNits=270)
                    tint(t,[1,.85,.57])
                    out.append(t)
                # The pale stone threshold continues into the shaded doorway.
                for i,y in enumerate((-186,-94),4):
                    t=tile(s,i)
                    t['emitter'].update(center=[-64,y,68],direction=[0,0,1],
                                        size=[80,92],luminanceNits=410 if i==4 else 215)
                    tint(t,[1,.9,.73])
                    out.append(t)
                continue
            if k=='return-window':
                for i,x in enumerate((-320,-64,192)):
                    t=tile(s,i)
                    t['emitter'].update(center=[x,-771,204],direction=bg.unit(np.array([0.,6.,-1.])).tolist(),
                                        size=[212,78],luminanceNits=3050)
                    tint(t,[.86,.93,1])
                    out.append(t)
                continue
        if m=='kor2':
            if k.endswith('-slope'):
                e['size']=[124,176]
                e['luminanceNits']=8360
            if k.startswith('lava-4652-') and int(k.split('-')[-1]) in (1,5,7,13,17,19):pool(s,space)
            if k.startswith('panel-'):
                idx=int(k.split('-')[-1])
                if idx<4890:
                    crop(e,.52,.52,.8)
                    tint(s,[.61,.82,1])
                elif idx<4906:
                    e['luminanceNits']*=.72
                    tint(s,[.90,.95,1])
                else:
                    e['luminanceNits']*=.68
                    tint(s,[.85,.9,1])
        out.append(s)
    doc['sources']=out
if __name__=='__main__':publish(BASE,OUT,TARGETS,edit,'rooms15',prepare)
