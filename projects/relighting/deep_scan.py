"""Offline candidate scan. No inferred lights are written to game data."""
from pathlib import Path
import json
import re
import math
from collections import Counter
import numpy as np
from tools.rend2.relight_probe import bspdata as bsp
from .stage07_grid import ROOT as STAGE

ROOT=STAGE.parent/'deep'
SOURCE=STAGE/'review/maps'


def scan(m,files):
    src=json.loads((SOURCE/(m+'.lightscene.json')).read_bytes())['sources']
    covered={s['origin'].get('surface') for s in src}
    covered.update(i for s in src for i in s['origin'].get('surfaces',[]))
    positions=[s['emitter'].get('center',s['emitter'].get('start')) for s in src]
    w=bsp.Bsp(m,files)
    ents=[e['keys'] for e in w.entities]
    marks=[list(map(float,e['origin'].split())) for e in ents if e.get('classname')=='info_null' and 'origin' in e]
    result=[]
    for i,s in enumerate(w.surfs[:w.world_surface_count]):
        shader=w.shader_names[s['shader']]
        if i in covered or not re.search('light|lamp|neon|glow|spot|fluor|lantern|torch|sconce|grate|field|bulb',shader):continue
        v=w.verts[s['fv']:s['fv']+s['nv']]
        if not len(v):continue
        f=dict(i=i,k=shader,lo=v['xyz'].min(0).tolist(),hi=v['xyz'].max(0).tolist(),n=v['n'].mean(0).tolist())
        c=[(a+b)*.5 for a,b in zip(f['lo'],f['hi'])]
        size=sorted(b-a for a,b in zip(f['lo'],f['hi']))
        if size[1]<3 or size[2]>650:continue
        near=min((math.dist(c,p) for p in positions),default=9999)
        if near<26:continue
        aim=[p for p in marks if 60<math.dist(c,p)<480 and
             sum((a-b)*n for a,b,n in zip(p,c,f['n']))>.82*math.dist(c,p)]
        result.append(dict(**f,c=c,nearest=round(near),aim=aim))
    return result


if __name__=='__main__':
    ROOT.mkdir(parents=True,exist_ok=True)
    files=bsp.archive_view()
    for f in sorted(SOURCE.glob('*.json')):
        m=f.name.split('.')[0]
        rows=scan(m,files)
        (ROOT/(m+'.json')).write_text(json.dumps(rows))
        print(m,len(rows),sum(bool(x['aim']) for x in rows),Counter(x['k'].split('/')[-1] for x in rows).most_common(3))
