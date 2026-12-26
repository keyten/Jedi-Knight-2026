"""Audit sampled cells, not an engine grid bake. See PASS2.md for limitations."""
import json
import csv
from pathlib import Path
import numpy as np
from . import bake_grid as bg
from .audit_grid import decode
from .bake_grid import bsp, ROOT, Geometry, unit

WORK=ROOT.parents[1]
OUT=WORK/'pass2'
Y=np.array([.2126,.7152,.0722])


def read(f):
    return json.loads(f.read_bytes())


def writer(name,rows):
    with (OUT/name).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def audit(m,files):
    raw=bsp.read_member(files,'maps/'+m+'.bsp')
    scene=read(ROOT/(m+'.lightscene.json'))
    assert bg.sha(raw)==scene['bspSha256']
    w=bsp.Bsp(m,files)
    g=Geometry(w,np.full((32,3),.25))
    data=bsp.bsp_lumps(raw)
    old=np.frombuffer(data[15],'u1').reshape(-1,30)[np.frombuffer(data[17],'<u2')]
    step=np.array(w.worldspawn.get('gridsize','64 64 128').split(),float)
    origin=np.ceil(w.models[0]['mins']/step)*step
    dims=(np.floor(w.models[0]['maxs']/step)-origin/step+1).astype(int)
    assert len(old)==np.prod(dims)
    eyes=np.unique([v['pose'][:3] for v in read(WORK/m/'survey/index.json')['views']],axis=0)
    poses=np.vstack([eyes,eyes-[0,0,46]])
    ref=read(WORK/'spec-review/retry'/(m+'.json'))
    ids=np.array([x['cell'] for x in ref if x['local']==x['sky']==0],int)
    coords=np.array(np.unravel_index(ids,dims[::-1]))[::-1].T*step+origin
    if len(ids):
        # Trace both directions at each axis to detect grid nodes coincident with faces.
        axes=np.vstack([np.eye(3),-np.eye(3)])
        rays=np.tile(axes,(len(ids),1))
        _,t=g.trace(np.repeat(coords,6,axis=0),rays)
        dist=t.reshape(-1,6)
        inside=bsp.in_opaque_brush(raw,w.shader_cflags,coords,eps=-.01)
        # Look from 1 unit away towards each node, avoiding the t=0 ambiguity.
        _,back=g.trace(np.repeat(coords,6,axis=0)+rays,-rays)
        front=back.reshape(-1,6)
        surface=(np.abs(front-1)<.01)
        # Choose the open side by the clearance from the displaced point.
        _,clear=g.trace(np.repeat(coords,6,axis=0)+rays,rays)
        clear=clear.reshape(-1,6)
        obstructed=bsp.in_opaque_brush(raw,w.shader_cflags,np.repeat(coords,6,axis=0)+rays)
        valid=surface & ~obstructed.reshape(-1,6) & (clear>2)
        score=np.where(valid,np.minimum(clear,256),-1)
        selected=score.argmax(axis=1)
        shifted=coords+axes[selected]
        bg.RAYS=32
        moved=bg.bake(g,scene,{},shifted)[:,0]@Y*.282094792*.0001
        bg.RAYS=128
        direct=bg.illuminate(g,scene,{},coords)[:,0]@Y*.282094792*.0001
        rows=[]
        for j,(index,c,d) in enumerate(zip(ids,coords,direct)):
            rel=np.abs((poses-c)/step)
            near=np.all(rel<1,axis=1)
            p=poses[near]
            weights=np.prod(1-rel[near],axis=1)
            delta=c-p
            _,t=g.trace(p,unit(delta))
            visible=(t>=np.linalg.norm(delta,axis=1)-.01)
            weights=weights*visible
            k=int(np.argmax(weights))
            pos=p[k]
            row=dict(map=m,cell=index,x=c[0],y=c[1],z=c[2],
                     oldDC=(decode(old[index,:3])+.25*decode(old[index,12:15]))@Y,
                     bestWeight=weights[k],visibleSamples=int(visible.sum()),
                     pose=' '.join(map(str,pos)),direct128=d,inside=int(inside[j]),
                     onSurface=int(surface[j].any()),zeroHit=int((dist[j]<.01).any()),
                     offset=selected[j] if valid[j].any() else -1,
                     offsetDC=moved[j] if valid[j].any() else '')
            rows.append(row)
        # Actual single-bounce evaluation at nearby visible receiver positions.
        q=np.unique([np.fromstring(r['pose'],sep=' ') for r in rows],axis=0)
        bg.RAYS=32
        lit=bg.bake(g,scene,{},q)[:,0]@Y*.282094792*.0001
        bypos={tuple(p):v for p,v in zip(q,lit)}
        for r in rows:
            r['nearbyDC']=bypos[tuple(np.fromstring(r['pose'],sep=' '))] if r['bestWeight']>0 else ''
        print(m,len(rows),flush=True)
        return rows
    if m=='t3_stamp':
        points=np.array([[-7628,-48,136],[-4836,1088,560]],float)
        root=Path.home()/'.codex/worktrees/sh-grid/OpenJK-rend2'/ROOT/m/'lighting'
        manifest=read(root/'grid.json')
        assert manifest['sceneSha256']==bg.sha((ROOT/(m+'.lightscene.json')).read_bytes())
        assert manifest['arraySha256']==bg.sha((root/'grid.bin').read_bytes())
        grid=np.fromfile(root/'grid.bin',dtype=[('cell','<u4'),('sh','<f4',(9,3))])
        lookup=np.full(len(old),-1)
        lookup[grid['cell']]=np.arange(len(grid))
        results=[]
        for p in points:
            q=(p-origin)/step
            cells=np.floor(q).astype(int)+np.indices((2,2,2)).reshape(3,-1).T
            ix=np.ravel_multi_index(cells[:,::-1].T,dims[::-1])
            weight=np.prod(1-np.abs(q-cells),axis=1)
            delta=origin+cells*step-p
            _,t=g.trace(np.tile(p,(8,1)),unit(delta))
            weight[(t<np.linalg.norm(delta,axis=1)-.01)|(lookup[ix]<0)]=0
            weight/=weight.sum()
            dc=(weight@grid['sh'][lookup[ix],0])@Y*.282094792*.0001
            olddc=weight@(decode(old[ix,:3])+.25*decode(old[ix,12:15]))@Y
            combined=weight@decode(old[ix,:3]+.25*old[ix,12:15])@Y
            results.append(dict(pos=p.tolist(),grid=dc,old=olddc,oldCombined=combined))
        for n in [32,256]:
            bg.RAYS=n
            values=bg.bake(g,scene,{},points)[:,0]@Y*.282094792*.0001
            for r,v in zip(results,values):r['sample'+str(n)]=v
        (OUT/'stamp.json').write_text(json.dumps(results,indent=2,allow_nan=False))
    return []


if __name__=='__main__':
    files=bsp.archive_view()
    OUT.mkdir(exist_ok=True,parents=True)
    rows=[]
    for p in sorted(ROOT.glob('*.lightscene.json')):
        rows.extend(audit(p.name.split('.')[0],files))
    writer('cells.csv',rows)
