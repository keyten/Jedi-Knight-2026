"""Compare published static lights with glow, LTC captures and installed emissive overrides."""
from pathlib import Path
import json,re
from zipfile import ZipFile
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from .art_audit import OUT as AUDIT, rows, center
from .rooms6 import ROOT as BASE, bg, reflectance
from .rooms5_fx import BASE as GAME, table
from .grid_lightmap import attributes

ROOT=BASE.parent/'rooms7'
FOCUS=('vjun1','t1_fatal','t2_rogue','t3_stamp','taspir2','t3_rift')
def overrides():
    data={}
    for f in sorted(GAME.glob('*.pk3'),key=lambda f:f.name.upper()):
        with ZipFile(f) as z:
            for name in z.namelist():
                if not name.lower().endswith('.emissive'):continue
                for line in z.read(name).decode('utf8').splitlines():
                    parts=line.partition('//')[0].split()
                    if len(parts)==4:data[parts[0].lower()]=parts[1:]
    return data

def inspect(job):
    m,extra=job
    world=bg.bsp.Bsp(m,bg.bsp.archive_view())
    doc=json.loads((BASE/'maps'/(m+'.lightscene.json')).read_bytes())
    src=[s for s in doc['sources'] if s['channels']['objects'] and s['channels']['direct']]
    assigned={}
    for s in src:
        o=s['origin']
        for i in ([o['surface']] if 'surface' in o else o.get('surfaces',[])):assigned.setdefault(i,[]).append(s['id'])
    captures=json.loads((BASE.parent/m/'ltc.json').read_bytes())['lights']
    material=[]
    for k,name in enumerate(world.shader_names):
        defs=world.shader_defs[k]
        text=re.sub(r'//[^\n]*|/\*.*?\*/','',defs[-1]['text'],flags=re.S) if defs else ''
        flags=sorted(set(re.findall(r'\b(glow|emissive\w*|q3map_surfacelight)\b',text.lower())))
        ltc=sum(x['name']==name for x in captures)
        if not (flags or ltc or name in extra):continue
        ids=np.flatnonzero(world.surfs['shader']==k)
        if len(ids):material.append(dict(map=m,shader=name,signals=' '.join(flags),override=extra.get(name,['','',''])[1],
                          captured=ltc,faces=len(ids),explicitFaces=sum(i in assigned for i in ids),
                          namedLights=sum(s['origin'].get('shader')==name for s in src)))
    seen=[]
    if m in FOCUS:
        g=bg.Geometry(world,reflectance())
        ids,_=attributes(world,g)
        rays=bg.sphere(32768)
        for z in rows(AUDIT/'previous.csv'):
            if z['map']!=m or z['kind']!='source':continue
            p=np.fromstring(z['xyz'],sep=' ')
            hit,dist=g.trace(np.broadcast_to(p,rays.shape),rays)
            h=(hit>=0)&(dist<1200)&~g.sky[hit]
            for face,count in zip(*np.unique(ids[hit[h]],return_counts=True)):
                name=world.shader_names[world.surfs[face]['shader']]
                if count<6 and not any(x['shader']==name for x in material):continue
                seen.append(dict(map=m,zone=z['zone'],face=int(face),shader=name,hits=count,
                                 emitting=int(any(x['shader']==name for x in material)),linked=' '.join(assigned.get(face,[]))))
    return material,seen

if __name__=='__main__':
    ROOT.mkdir(exist_ok=True)
    extra=overrides()
    with ProcessPoolExecutor(3) as pool:
        result=list(pool.map(inspect,[(m,extra) for m in sorted(json.loads((BASE/'manifest.json').read_bytes()))]))
    for k,key in enumerate(('materials','visible')):table(ROOT/(key+'.csv'),[x for pair in result for x in pair[k]])
