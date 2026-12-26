"""Sample the corners actually used near failed grid nodes. No sidecars are installed."""
import csv
import json
import numpy as np
from .pass2_grid import OUT, WORK, Y, writer
from .bake_grid import Geometry, ROOT, bsp, bake, unit, sha
from .audit_grid import decode


def audit(m,files,rows):
    world=bsp.Bsp(m,files)
    scene=json.loads((ROOT/(m+'.lightscene.json')).read_bytes())
    geom=Geometry(world,np.full((32,3),.25))
    raw=bsp.read_member(files,'maps/'+m+'.bsp')
    assert sha(raw)==scene['bspSha256']
    data=bsp.bsp_lumps(raw)
    step=np.array(world.worldspawn.get('gridsize','64 64 128').split(),float)
    origin=np.ceil(world.models[0]['mins']/step)*step
    dims=(np.floor(world.models[0]['maxs']/step)-origin/step+1).astype(int)
    old=np.frombuffer(data[15],'u1').reshape(-1,30)[np.frombuffer(data[17],'<u2')]
    valid=(old[:,24:28]==[0,255,255,255]).all(1)&old[:,:24].any(1)
    points=np.unique([np.fromstring(r['pose'],sep=' ') for r in rows if float(r['bestWeight'])>0],axis=0)
    if not len(points):return []
    x=(points-origin)/step
    corners=np.floor(x).astype(int)[:,None,:]+np.indices((2,2,2)).reshape(3,-1).T
    inside=((corners>=0)&(corners<dims)).all((1,2))
    x,points,corners=x[inside],points[inside],corners[inside]
    if not len(x):return []
    cell=np.ravel_multi_index(corners[:,:,::-1].transpose(2,0,1),dims[::-1])
    support=np.prod(1-np.abs(x[:,None,:]-corners),axis=-1)
    badstyle=((old[cell,24]!=255)&(old[cell,24:28]!=[0,255,255,255]).any(-1)&(support>0)).any(1)
    delta=origin+corners*step-points[:,None,:]
    _,t=geom.trace(np.repeat(points,8,axis=0),unit(delta.reshape(-1,3)))
    support[(t.reshape(-1,8)<np.linalg.norm(delta,axis=2)-.01)|~valid[cell]]=0
    total=support.sum(1)
    support/=np.maximum(total[:,None],1e-12)
    selected=np.unique(cell[support>0])
    xyz=origin+np.array(np.unravel_index(selected,dims[::-1]))[::-1].T*step
    def eval_dc(p):
        return bake(geom,scene,{},p)[:,0]@Y*.282094792*.0001
    if not len(selected):return []
    base=np.zeros(len(old))
    base[selected]=eval_dc(xyz)
    moved=base.copy()
    failed=np.zeros(len(old),bool)
    # Restrict experiment to the original failing cells, preserving all other values.
    for r in rows:
        idx=int(r['cell'])
        failed[idx]=True
        if r['offsetDC']:
            moved[idx]=float(r['offsetDC'])
    old_dc=(decode(old[cell,:3])+.25*decode(old[cell,12:15]))@Y
    dc=lambda v:(support*v).sum(1)
    result=[]
    for p,weight,before,after,reference,actual,style,wt in zip(
            points,dc(failed[cell]),dc(base[cell]),dc(moved[cell]),dc(old_dc),eval_dc(points),badstyle,total):
        if weight>0 and not style and wt>=.05:
            result.append(dict(map=m,position=' '.join(map(str,p)),zeroWeight=weight,before=before,
                               after=after,legacyRaw=reference,traced=actual))
    return result


if __name__=='__main__':
    with (OUT/'cells.csv').open() as f:
        rows=list(csv.DictReader(f))
    files=bsp.archive_view()
    results=[]
    for m in sorted(set(r['map'] for r in rows)):
        a=audit(m,files,[r for r in rows if r['map']==m])
        print(m,len(a),flush=True)
        results.extend(a)
    writer('receivers.csv',results)
