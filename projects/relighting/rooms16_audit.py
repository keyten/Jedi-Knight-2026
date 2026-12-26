"""Indirect and direct contributions in field positions, including a tiled reference."""
import numpy as np,json
from copy import deepcopy
from .rooms16_views import OUT,BASE,TARGETS,bg,SH
from .adaptive_grid import Y
from .rooms5_fx import table

def split(s,n):
    e=s['emitter'];sz=np.array(e['size'])/n
    basis=np.array([e['right'],np.cross(e['direction'],e['right'])])
    for i in range(n):
        for j in range(n):
            q=deepcopy(s)
            q['emitter'].update(size=sz.tolist(),center=(e['center']+((np.array([i,j])-(n-1)/2)*sz)@basis).tolist())
            yield q

def dc(sh):return sh[:,0]@Y*.2820947918e-4

def run():
    files=bg.bsp.archive_view()
    results=[]
    for m,names in TARGETS.items():
        scene=json.loads((BASE/'maps'/(m+'.lightscene.json')).read_bytes())
        rho=np.fromfile(SH/'interiors/layers/maps'/m/'lighting/grid.rho','<f4').reshape(32,3).astype(float)
        g=bg.Geometry(bg.bsp.Bsp(m,files),rho)
        a=np.load(SH/'field'/(m+'.npz'))
        p=a['p'][np.load(SH/'field/near'/(m+'.npz'))['clear']|(a['group']==5)]
        for s in scene['sources']:
            k=s['id']
            if k not in names.split() and k not in ['panel-12859-0','panel-12868-0']:continue
            dist=np.linalg.norm(p-s['emitter']['center'],axis=1)
            q=p[np.argsort(dist)[:150]]
            col={}
            for n in (1,4):
                test=dict(scene,sources=list(split(s,n)),environment=dict(directional=None,dome=None))
                x=dc(bg.illuminate(g,test,{},q))
                y=dc(bg.bake(g,test,{},q))-x
                col.update({'direct'+str(2*n):x.max(),'bounce'+str(2*n):y.max(),'mean'+str(2*n):(x+y).mean()})
            results.append(dict(map=m,id=k,**col))
        print(m,flush=True)
    table(OUT/'contributions.csv',results)
if __name__=='__main__':run()
