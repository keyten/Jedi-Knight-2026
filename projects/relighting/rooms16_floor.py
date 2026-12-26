"""Run with the alpha16 checkout first on PYTHONPATH, in the main workspace."""
from pathlib import Path
from copy import deepcopy
import csv,json,numpy as np
from projects.relighting import bake_grid as bg
from projects.relighting.rect_integral import integrate
from projects.relighting.grid_positions import Space
OUT=Path('build/relighting/rooms16')
SH=OUT.parent/'sh8'
def dc(x):return x[:,0]@[.2126,.7152,.0722]*.2820947918e-4
def main():
    from projects.relighting.alpha_visibility import Masks
    files=bg.bsp.archive_view()
    m='t2_rancor'
    w=bg.bsp.Bsp(m,files)
    space=Space(bg.bsp.bsp_lumps(bg.bsp.read_member(files,'maps/'+m+'.bsp')),w.shader_cflags)
    rho=np.fromfile(SH/'interiors/layers/maps'/m/'lighting/grid.rho','<f4').reshape(32,3).astype(float)
    g=bg.Geometry(w,rho)
    doc=json.loads((OUT.parent/'rooms15/after/maps/t2_rancor.lightscene.json').read_bytes())
    lamp=next(s for s in doc['sources'] if s['id']=='east-9590')
    doc['sources'].remove(lamp)
    p=np.array([[x,y,z] for x in np.arange(-412.75,-255,24) for y in np.arange(2963.25,3375,16) for z in (1608.,1640.)])
    p=p[[space.leaf(q)[0]>=0 and not any(max(v)<=0 for _,v in space.nearby(q,1)) for q in p]]
    cols=dict(x=p[:,0],y=p[:,1],z=p[:,2])
    for mode in ('opaque','point'):
        if mode=='point':g.masks=Masks(g,files,mode)
        cols[mode]=dc(bg.bake(g,doc,{},p))
    for key,ids in [('grates',range(11437,11449)),('wall',range(11385,11401))]:
        ss=[s for s in doc['sources'] if s['id'] in {'fixture-'+str(i) for i in ids}]
        cols[key]=dc(bg.bake(g,dict(doc,sources=ss,environment=dict(dome=None,directional=None)),{},p))
    for label,lights in [('old',[lamp]),('new',panels(lamp))]:
        for k in (2,32):
            cols[label+str(k)]=sum(dc(integrate(g,s,p,k)) for s in lights)
    for k,v in list(cols.items())[3:]:print(k,np.percentile(v,[0,50,95,100]).round(6))
    for key in ('old','new'):
        print(key,'absolute DC error',np.percentile(abs(cols[key+'2']-cols[key+'32']),[50,95,100]))
    with (OUT/'floor.csv').open('w',newline='') as f:
        wr=csv.writer(f);wr.writerow(cols);wr.writerows(zip(*cols.values()))
def panels(s):
    # Floor between the crates. Divide along both axes for near-field sampling.
    out=[]
    for y in (2990,3056,3122,3188):
        for x in (-378,-296):
            if (y,x) in ((2990,-296),(3188,-378)):continue
            t=deepcopy(s)
            if out:t['id']+='-r16'+str(len(out))
            t['emitter'].update(center=[x,y,1590],size=[82,66],luminanceNits=1200)
            t['colorY1']=(np.array([1,.94,.9])/np.dot([1,.94,.9],[.2126,.7152,.0722])).tolist()
            out.append(t)
    # A second stretch of the same floor continues into the darker corner behind the crate.
    for x in (-374,-302):
        t=deepcopy(out[0])
        t['id']=s['id']+'-r16'+str(len(out))
        t['emitter'].update(center=[x,3292,1590],size=[72,104],luminanceNits=370)
        out.append(t)
    return out
if __name__=='__main__':main()
