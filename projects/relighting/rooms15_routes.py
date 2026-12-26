"""Additional torso/head samples through the narrow passage and the meeting room door."""
import csv,numpy as np
from .rooms15_views import BASE,OUT,SH,bg
from .rooms8_audit import Space
from .adaptive_grid import Y

def run():
    files=bg.bsp.archive_view()
    rows=[]
    for m,tracks in {
        't2_trip':{'passage':([16200,16280,16360],range(13336,14105,16),[1516,1540]),
                   'vault':([-18560,-18240,-17920],range(-5800,-5450,16),[1708,1732])},
        't1_inter':{'door':([-96,-64,-32],range(-700,5,8),[104,120])},
        'kor2':{'bridge':([13152,13248,13344],range(3410,4040,16),[-2952,-2928])},
        'yavin1b':{'aisle':([1232,1296,1360],range(955,1215,8),[164,184])}
    }.items():
        w=bg.bsp.Bsp(m,files)
        raw=bg.bsp.read_member(files,'maps/'+m+'.bsp')
        space=Space(bg.bsp.bsp_lumps(raw),w.shader_cflags)
        rho=np.fromfile(SH/'interiors/layers/maps'/m/'lighting/grid.rho','<f4').reshape(32,3).astype(float)
        g=bg.Geometry(w,rho)
        for name,(xs,ys,zs) in tracks.items():
            p=np.array([[x,y,z] for z in zs for x in xs for y in ys],dtype=float)
            p=p[[space.leaf(q)[0]>=0 and not any(max(v)<=0 for _,v in space.nearby(q,1)) for q in p]]
            dc=[]
            for folder in (BASE,OUT/'after'):
                doc=bg.load_scene((folder/'maps'/(m+'.lightscene.json')).read_bytes())
                dc.append((bg.bake(g,doc,{},p)[:,0]@Y)*.2820947918e-4)
            b,c=dc
            assert np.isfinite(dc).all()
            print(name,len(p),np.percentile(b,[0,50,100]),np.percentile(c,[0,50,100]),sum((b>=.01)&(c<.01)),flush=True)
            for q,l,r in zip(p,b,c):rows.append([m,name,*q,l,r])
    with (OUT/'routes.csv').open('w',newline='') as f:
        w=csv.writer(f)
        w.writerow(['map','track','x','y','z','before','after'])
        w.writerows(rows)
if __name__=='__main__':run()
