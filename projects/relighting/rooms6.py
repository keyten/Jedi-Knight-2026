"""Rooms 6. Shared shuttle display materials and daylight in the Academy."""
import json
import shutil
from pathlib import Path
import numpy as np
from .rooms5 import ROOT as SOURCE, digest
from .rooms4_art import SCAN, bg, Y, reflectance
from .export_lightscene import check
from .grid_positions import Space
from .proxy_roles import FLAGS, compile_scene
from .rooms5_fx import table

ROOT=SOURCE.parent/'rooms6'
HALL=tuple('academy'+str(i) for i in range(1,7))
MAPS=('yavin1','yavin1b','t1_danger','t2_trip')+HALL
DISPLAYS={
    'monitor1_danger':([1,.32,.055],4500),
    'monitor2_danger':([1,.52,.095],5200),
    'conpanel_danger':([1,.40,.07],3300)
}


def display(i,face):
    shader,lo,hi,normal=face
    rgb,nits=DISPLAYS[shader.split('/')[-1]]
    n=bg.unit(np.array(normal,float))
    r=bg.unit(np.cross([0,0,1],n))
    size=np.abs(np.stack([r,np.cross(n,r)]))@np.subtract(hi,lo)
    # Exclude the black bezel. Very wide panels have several separated readouts.
    size*=np.array([.72,.56])
    if size[0]>100:nits*=.55
    c=np.mean([lo,hi],0)+n*2
    return dict(id='readout-'+i,origin=dict(kind='shader',surface=int(i),shader=shader),
                colorY1=(np.array(rgb)/(rgb@Y)).tolist(),rangeWorld=220,
                channels=dict(direct=True,indirect=True,objects=True,specular=True,fog=False,shadows=False),
                emitter=dict(kind='rect',center=c.tolist(),size=size.tolist(),right=r.tolist(),
                             direction=n.tolist(),luminanceNits=nits))


def adjust(m,doc):
    lamps={x['id']:x for x in doc['sources']}
    if m in ('yavin1','t1_danger','yavin1b'):
        faces=json.loads((SCAN/'atlas'/m/'faces.json').read_bytes())
        for i,f in faces.items():
            if f[0].split('/')[-1] not in DISPLAYS:continue
            assert not any(s['origin'].get('surface')==int(i) for s in lamps.values())
            l=display(i,f)
            lamps[l['id']]=l
        if m=='yavin1b':
            # Upper and lower light strips have different incidence on the narrow aisle.
            for j in [322,324,326,328]:
                lamps[f'fixture-{j}']['emitter']['luminanceNits']*=1.35
        elif m=='yavin1':
            for j in (40,41,54):
                lamps[f'model-{j}-0']['emitter']['luminanceNits']*=1.3
        else:
            for j in (675,676,677):
                lamps[f'fixture-{j}']['emitter']['luminanceNits']*=1.4
    if m in HALL:
        # South opening faces the sun. Preserve the pair's integrated output.
        lamps['return-high-south']['emitter']['luminanceNits']*=1.18
        lamps['return-high-north']['emitter']['luminanceNits']*=.82
        for k in ('return-high-south','return-high-north','return-dais'):
            assert lamps[k]['bounceProxy']
            lamps[k]['channels']['specular']=False
        if m=='academy6':
            for j in (298,299):lamps[f'fixture-{j}']['emitter']['luminanceNits']*=1.25
            for k,s in lamps.items():
                if k.startswith('return-hangar-') and s.get('bounceProxy'):
                    s['channels']['specular']=False
    if m=='t2_trip':
        for s in lamps.values():
            assert s.get('bounceProxy')
            s['channels']['specular']=False
    doc['sources']=list(lamps.values())


def build():
    manifest=json.loads((SOURCE/'manifest.json').read_bytes())
    assert len(manifest)==34
    (ROOT/'maps').mkdir(exist_ok=True,parents=True)
    roles=[]
    halls=[]
    for m,entry in manifest.items():
        name=m+'.lightscene.json'
        raw=(SOURCE/'maps'/name).read_bytes()
        assert entry['sha256']==digest(raw)
        doc=json.loads(raw)
        prior={s['id']:s for s in json.loads(raw)['sources']}
        if m in MAPS:adjust(m,doc)
        current={s['id']:s for s in doc['sources']}
        assert prior.keys()<=current.keys()
        changed=sorted(k for k in prior if prior[k]!=current[k])
        added=sorted(current.keys()-prior.keys())
        if m in HALL:
            halls.append([doc['environment']]+[current[k] for k in ('return-high-north','return-high-south','return-dais')])
        for s in doc['sources']:
            if s.get('efx') or s.get('efxBounce'):assert prior[s['id']]==s
            for flag in FLAGS:
                if s.get(flag):roles.append(dict(map=m,id=s['id'],flag=flag,specular=s['channels']['specular']))
        check(doc)
        compile_scene(doc)
        data=json.dumps(doc,sort_keys=True,separators=(',',':'),allow_nan=False).encode() if added or changed else raw
        (ROOT/'maps'/name).write_bytes(data)
        manifest[m]=dict(base=digest(raw),sha256=digest(data),bytes=len(data),sources=len(current),
                         added=added,tuned=changed,removed=[])
    assert len(halls)==6 and all(h==halls[0] for h in halls)
    table(ROOT/'roles.csv',roles)
    for name in ['links','effects','catalog','instances','proposed']:
        shutil.copyfile(SOURCE/(name+'.csv'),ROOT/(name+'.csv'))
    (ROOT/'manifest.json').write_text(json.dumps(manifest,indent=2))
    print(sum(x['sources'] for x in manifest.values()),'sources',flush=True)


def measure():
    files=bg.bsp.archive_view()
    summary=[]
    for m in MAPS:
        w=bg.bsp.Bsp(m,files)
        raw=bg.bsp.read_member(files,'maps/'+m+'.bsp')
        space=Space(bg.bsp.bsp_lumps(raw),w.shader_cflags)
        g=bg.Geometry(w,reflectance())
        p=np.load(SCAN/(m+'.npz'))['p']
        results=[]
        for folder in (SOURCE,ROOT):
            scene=json.loads((folder/'maps'/(m+'.lightscene.json')).read_bytes())
            assert bg.sha(raw)==scene['bspSha256']
            for l in scene['sources']:
                e=l['emitter']
                assert 'cookie' not in e
                if not l['id'].startswith('readout-'):continue
                n,r=np.array(e['direction']),np.array(e['right'])
                a,b=e['size']
                q=np.array([e['center']+r*a*x+np.cross(n,r)*b*y for x in (-.4,0,.4) for y in (-.4,0,.4)])
                _,t=g.trace(q,np.tile(n,(len(q),1)))
                if any(space.leaf(x)[0]<0 or any(max(v)<=0 for _,v in space.nearby(x,.125)) for x in q) or t.min()<8:
                    raise ValueError((m,l['id'],t.round(1)))
            results.append(bg.bake(g,scene,{},p)[:,0]@Y*.282094792e-4)
        before,after=results
        delta=after-before
        assert np.isfinite(delta).all()
        row=dict(map=m,points=len(p),brighter=int(sum(delta>.001)),darker=int(sum(delta<-.001)),
                 minDelta=round(delta.min(),6),maxDelta=round(delta.max(),6))
        summary.append(row)
        print(row,flush=True)
        np.savez(ROOT/(m+'.npz'),p=p,before=before,after=after)
    table(ROOT/'samples.csv',summary)


if __name__=='__main__':
    build()
    measure()
