"""Compare direct and one-bounce transport on the same physical receivers as SH8."""
import csv,json,sys,hashlib
import numpy as np
from .rooms9_views import BASE,OUT,TARGETS,bg
from .adaptive_grid import Y
from .rooms8_audit import escape,attributes,Space

def measure(m):
    name=m+'.lightscene.json'
    old,new=[json.loads((d/'maps'/name).read_bytes()) for d in (BASE,OUT/'after')]
    row=json.loads((OUT/'after/manifest.json').read_bytes())[m]
    keys=set(row['tuned']+row['added']+row['removed'])
    w=bg.bsp.Bsp(m,files:=bg.bsp.archive_view())
    raw=bg.bsp.read_member(files,'maps/'+m+'.bsp')
    assert hashlib.sha256(raw).hexdigest()==old['bspSha256']==new['bspSha256']
    rho=np.fromfile(BASE.parent/'interiors/layers/maps'/m/'lighting/grid.rho','<f4').reshape(32,3).astype(float)
    g=bg.Geometry(w,rho)
    space=Space(bg.bsp.bsp_lumps(raw),w.shader_cflags)
    ids,_=attributes(w,g)
    d=BASE.parent/'field'
    data=np.load(d/(m+'.npz'))
    near=np.load(d/'near'/(m+'.npz'))
    sel=np.flatnonzero(near['clear']|(data['group']==5))
    p=data['p'][sel]
    before=data['truth'][sel,0]
    after=before.copy()
    direct=np.zeros_like(after)
    checks=[]
    for doc,sign in [(old,-1),(new,1)]:
        if row.get('tubeTransport'):
            from .tube_surface import configure
            configure(g,doc,row['tubeTransport'])
        doc['sources']=[s for s in doc['sources'] if s['id'] in keys]
        assert len(doc['sources'])==len(row['tuned'])+(len(row['added']) if sign>0 else len(row['removed']))
        checks+= [dict(variant='old' if sign<0 else 'new',**row) for row in escape(m,doc['sources'],g,w,ids,space)]
        doc['environment']=dict(dome=None,directional=None)
        if not keys:continue
        for i in range(0,len(p),2048):
            q=p[i:i+2048]
            after[i:i+len(q)]+=sign*(bg.bake(g,doc,{},q)[:,0]@Y)*.2820947918e-4
            direct[i:i+len(q)]+=sign*(bg.illuminate(g,doc,{},q)[:,0]@Y)*.2820947918e-4
    assert np.isfinite(after).all() and min(after)>-1e-6
    if checks:
        with (OUT/(m+'-geometry.csv')).open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=checks[0].keys())
            writer.writeheader()
            writer.writerows(checks)
    np.savez_compressed(OUT/(m+'.npz'),p=p,fieldIndex=sel,before=before,after=after,directDelta=direct)
    delta=after-before
    summary=dict(map=m,changed=len(keys),points=len(p),darker=int(sum(delta<-.001)),brighter=int(sum(delta>.001)),
        medianBefore=np.median(before),medianAfter=np.median(after),maxBefore=max(before),maxAfter=max(after),
        p95Before=np.percentile(before,95),p95After=np.percentile(after,95),
        crossedDark=int(sum((before>=.01)&(after<.01))),maxLoss=-min(delta),maxGain=max(delta))
    print(summary,flush=True)
    (OUT/(m+'-summary.json')).write_text(json.dumps(summary))

if __name__=='__main__':
    for m in sys.argv[1:] or TARGETS:measure(m)
