"""Publish the campaign and compare changes using isolated direct and one-bounce paths."""
from .rooms8 import *
from .rooms7_materials import FOCUS

def publish():
    changed=json.loads((ROOT/'changes.json').read_bytes())
    (ROOT/'maps').mkdir(exist_ok=True)
    manifest={}
    edits=[]
    for m in MAPS:
        name=m+'.lightscene.json'
        raw=(BASE/'maps'/name).read_bytes()
        doc=load(m)
        prior={s['id']:s for s in doc['sources']}
        data=(ROOT/'draft'/(m+'.json')).read_bytes() if m in changed else raw
        final=json.loads(data)
        check(final)
        compile_scene(final)
        current={s['id']:s for s in final['sources']}
        assert prior.keys()<=current.keys()
        added=sorted(current.keys()-prior.keys())
        tuned=sorted(k for k in prior if prior[k]!=current[k])
        for k in tuned+added:
            s=current[k]
            assert not any(s.get(f) for f in (*FLAGS,'efx','efxBounce'))
            edits.append(dict(map=m,id=k,action='add' if k in added else 'edit',shader=s['origin'].get('shader',''),
                              direct=s['channels']['direct'],specular=s['channels']['specular']))
        for s in current.values():
            if s.get('bounceProxy'):assert not s['channels']['specular']
        (ROOT/'maps'/name).write_bytes(data)
        manifest[m]=dict(base=digest(raw),sha256=digest(data),bytes=len(data),sources=len(current),
                         added=added,tuned=tuned,removed=[])
    (ROOT/'manifest.json').write_text(json.dumps(manifest,indent=2))
    table(ROOT/'edits.csv',edits)
    for key in ('links','catalog','instances','effects','roles','proposed'):
        shutil.copyfile(BASE/(key+'.csv'),ROOT/(key+'.csv'))
    print(len(changed),sum(x['sources'] for x in manifest.values()),len(edits),flush=True)

def measure(m):
    files=bg.bsp.archive_view()
    g=bg.Geometry(bg.bsp.Bsp(m,files),reflectance())
    data=np.load(AUDIT/(m+'.npz'))
    p=data['p']
    a,b=load(m),load(m,ROOT)
    entry=json.loads((ROOT/'manifest.json').read_bytes())[m]
    keys=set(entry['added']+entry['tuned'])
    for doc in [a,b]:
        doc['sources']=[s for s in doc['sources'] if s['id'] in keys and s['channels']['objects'] and
                        (s['channels']['direct'] or s['channels']['indirect'])]
        doc['environment']=dict(dome=None,directional=None)
    # Same deterministic rays on both sides. Transport is linear in emitted radiance.
    delta=np.zeros(len(p))
    for doc,sign in [(a,-1),(b,1)]:
        if not doc['sources']:continue
        for i in range(0,len(p),2048):
            delta[i:i+2048]+=sign*(bg.bake(g,doc,{},p[i:i+2048])[:,0]@Y*.282094792e-4)
    assert np.isfinite(delta).all()
    np.savez_compressed(ROOT/(m+'.npz'),p=p,delta=delta)
    result=dict(map=m,points=len(p),brighter=int(sum(delta>.001)),darker=int(sum(delta<-.001)),
                gain=round(delta.max(),6),loss=round(delta.min(),6),peakAt=' '.join(map(str,p[np.argmax(abs(delta))])))
    print(result,flush=True)
    return result

if __name__=='__main__':
    publish()
    with ProcessPoolExecutor(3) as pool:
        table(ROOT/'summary.csv',list(pool.map(measure,json.loads((ROOT/'changes.json').read_bytes()))))
