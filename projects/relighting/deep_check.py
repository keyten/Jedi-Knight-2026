"""Verify edited sources against stock geometry, not the survey images."""
import sys
from .deep_scan import ROOT,SOURCE,bsp
from .deep_art import EDITED
from .bake_grid import Geometry,sha
from .grid_positions import Space
import numpy as np
import json


def audit(label,m,files):
    data=bsp.read_member(files,'maps/'+m+'.bsp')
    w=bsp.Bsp(m,files)
    space=Space(bsp.bsp_lumps(data),w.shader_cflags)
    geom=Geometry(w,np.ones((32,3)))
    f=m+'.lightscene.json'
    old=json.loads((SOURCE/f).read_bytes())
    new=json.loads((ROOT/label/'maps'/f).read_bytes())
    assert sha(data)==old['bspSha256']==new['bspSha256']
    original={s['id']:s for s in old['sources']}
    changes=[s for s in new['sources'] if original.get(s['id'])!=s]
    if not changes:return
    p=np.array([s['emitter']['center'] for s in changes])
    d=np.array([s['emitter']['direction'] for s in changes])
    hit,t=geom.trace(p,d)
    blocked=[]
    for point,dist,s in zip(p,t,changes):
        if (space.leaf(point)[0]<0 or any(max(b)<=0 for _,b in space.nearby(point,.125))
                or dist<32):
            blocked.append((s['id'],round(float(dist),2)))
    print(m,len(changes),'blocked',blocked,'p10/median',np.percentile(t,[10,50]),flush=True)


if __name__=='__main__':
    files=bsp.archive_view()
    for m in sys.argv[2:] or EDITED:
        audit(sys.argv[1],m,files)
