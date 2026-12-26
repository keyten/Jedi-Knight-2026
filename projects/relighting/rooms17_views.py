"""Reproducible camera pairs using the strictly hidden SP harness."""
import json, sys, math
from unittest.mock import patch
import numpy as np
from . import rooms9_views as sp
from .rooms9_views import bg
from .shape_review16 import BASE, ROOT

OUT = ROOT/'rooms17'
FILTERS = {'t1_surprise':['desert/cave_lamp']*8, 't2_rogue':['roof_top/lamp_ground','roof_top/lamp.md3','trim','trim2']*2,
           'academy6':['imperial/floorlight']*8, 't3_bounty':['bounty/light_base','bounty/light.md3']*4,
           't3_stamp':['imperial/light.md3']*8, 't2_rancor':['long']*4, 'taspir2':['long']*4}


def tour():
    files = bg.bsp.archive_view()
    views, ids = {}, {}
    for m, filters in FILTERS.items():
        doc = json.loads((BASE/'maps'/(m+'.lightscene.json')).read_bytes())
        g = bg.Geometry(bg.bsp.Bsp(m,files), np.ones((32,3)))
        p = np.load(ROOT/'sh8/field'/(m+'.npz'))['p'][np.load(ROOT/'sh8/field/near'/(m+'.npz'))['clear']].astype(float)
        views[m], ids[m] = [], []
        for j, filt in enumerate(filters):
            best = None
            for s in doc['sources']:
                if not any(s['channels'].values()): continue
                e = s['emitter']
                if filt in ('long','trim','trim2'):
                    if e['kind']!='rect' or max(e['size']) <= 100*min(e['size']): continue
                    if filt!='long' and not s['origin'].get('shader','').endswith(filt): continue
                elif filt not in s['origin'].get('model',''): continue
                c = np.array(e['center']) if 'center' in e else np.mean([e['start'],e['end']],axis=0)
                n = np.array(e.get('direction',[0,0,0]))
                dist = np.linalg.norm(p-c,axis=1)
                v = (p-c)/np.maximum(.001,dist[:,None])
                target = (100,175,220,300,140,245,320,410)[j]
                score = abs(dist-target)+target*.42*(1-v@n)+500*(dist<32)+150*ids[m].count(s['id'])
                for old in views[m]:
                    score += 500*(np.linalg.norm(p-old[:3],axis=1)<65)
                idx = np.argsort(score)[:16]
                _, t = g.trace(p[idx],-v[idx])
                score[idx] += 800*(t<dist[idx]-5)
                i = idx[np.argmin(score[idx])]
                if best is None or score[i]<best[0]:
                    f = -v[i]
                    best = score[i], s['id'], [*p[i].round(2),round(math.degrees(math.atan2(f[1],f[0])),2),round(-math.degrees(math.asin(f[2]))*.72,2)]
            assert best, (m,filt)
            ids[m].append(best[1])
            views[m].append(best[2])
    (OUT/'tour.json').write_text(json.dumps(views,indent=2))
    (OUT/'ids.json').write_text(json.dumps(ids,indent=2))


if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    label, variant, *names = sys.argv[1:]
    if not names: names=list(FILTERS)
    if not (OUT/'ids.json').exists(): tour()
    targets = {m:' '.join(ids) for m,ids in json.loads((OUT/'ids.json').read_text()).items()}
    with patch.multiple(sp, BASE=BASE, OUT=OUT, TARGETS=targets):
        if variant!='sheet': sp.capture(label,variant,names)
        for m in names: sp.sheet(label,m)
