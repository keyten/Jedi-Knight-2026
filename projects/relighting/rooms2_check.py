"""Check tap clearance, direct-light quadrature and source attribution."""
from .rooms2 import ROOT,BASE,SOURCE,VIEWS
from .room_scan import bg,Y
import numpy as np
import json
import sys
import csv
from unittest.mock import patch

def examine(m,label,files,*,source=SOURCE,root=ROOT,views=VIEWS):
    w=bg.bsp.Bsp(m,files)
    g=bg.Geometry(w,np.ones((32,3)))
    f=m+'.lightscene.json'
    old=json.loads((source/f).read_bytes())
    scene=json.loads((root/label/'sources'/f).read_bytes())
    orig={s['id']:s for s in old['sources']}
    edits=[s for s in scene['sources'] if orig.get(s['id'])!=s]
    for s in edits:
        if s['id'] in orig:continue
        e=s['emitter']
        n=np.array(e['direction'])
        u=np.array(e['right'])
        v=np.cross(n,u)
        a,b=np.array(e['size'])/4
        p=np.array([e['center']+i*a*u+j*b*v for i in [1,-1] for j in [1,-1]])
        _,t=g.trace(p,np.tile(n,(4,1)))
        if (t<16).any():print(m,s['id'],'near obstruction',np.round(t,1),flush=True)
    a=np.load(BASE/(m+'.npz'))
    ids=a['clusters'][[v[0]-1 for v in views[m]]]
    p=a['p'][ids]
    def direct(lights):
        data=dict(scene,sources=lights,environment=dict(directional=None,dome=None))
        return bg.illuminate(g,data,{},p)[:,0]@Y*.282094792e-4
    def delta():
        return direct(edits)-direct([orig[s['id']] for s in edits if s['id'] in orig])
    low=delta()
    sample=bg.samples
    with patch.object(bg,'samples',lambda e,p:sample(e,p,8)):
        high=delta()
        indirect=direct([s for s in edits if s['id'] not in orig and not s['channels']['specular']])
    print(m,'2x2',low.round(3),'8x8',high.round(3),'return',indirect.round(3),flush=True)
    for view,x,y,z in zip(views[m],low,high,indirect):
        yield [m,view[0],x,y,z]

if __name__=='__main__':
    files=bg.bsp.archive_view()
    label=sys.argv[1]
    assert label.isalnum()
    with (ROOT/label/'quadrature.csv').open('w',newline='') as h:
        writer=csv.writer(h)
        writer.writerow(['map','group','deltaDirect2','deltaDirect8','proxy8'])
        for m in sys.argv[2:] or VIEWS:writer.writerows(examine(m,label,files))
