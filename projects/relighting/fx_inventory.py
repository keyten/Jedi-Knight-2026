"""Audit static scenes against stock BSP effects and nearby lightmap samples."""
import csv
import json
import re
import sys
from pathlib import Path
import numpy as np
from tools.rend2.stock_lights.extract import entities, bsp_lumps
from .room_scan import bg, walls, legacy, Y
from .export_lightscene import check


def audit(folder):
    files = bg.bsp.archive_view()
    models = json.loads(Path(__file__).with_name('model-lights.json').read_bytes())['models']
    rows = []
    for path in sorted((folder/'maps').glob('*.lightscene.json')):
        scene = json.loads(path.read_bytes())
        check(scene)
        m = scene['map']
        raw = bg.bsp.read_member(files, 'maps/'+m+'.bsp')
        assert bg.sha(raw) == scene['bspSha256']
        fx = {}
        for ent in entities(bytes(bsp_lumps(raw)[0])):
            k = {key.lower():v for key,v in ent['keys'].items()}
            name = k.get('fxfile') or k.get('effect')
            if name:
                fx[ent['index']] = (name,k)
        lights = scene['sources']
        for s in lights:
            o = s['origin']
            if ('fxEntity' in o or 'effect' in o or o.get('entity') in fx
                    or models.get(o.get('model',''),{}).get('role') == 'fx'
                    or re.match(r'^(fire|fx|flame|brazier|torch)-',s['id'])):
                raise ValueError((m,s['id'],o))
        if not fx:
            continue
        p = np.array([k.get('origin','0 0 0').split() for name,k in fx.values()],float)
        w = bg.bsp.Bsp(m,files)
        geom = bg.Geometry(w,np.zeros((32,3)))
        group,dist,rgb = walls(w,geom,p,512,samples=True)
        def stats(mask):
            count=np.bincount(group[mask],minlength=len(p))
            mean=np.stack([np.bincount(group[mask],c,minlength=len(p)) for c in rgb[mask].T],1)
            return mean/np.maximum(count[:,None],1),count
        all_rgb,n=stats(dist<480)
        lm=all_rgb@Y
        inner,ni=stats(dist<96)
        outer,no=stats((dist>=160)&(dist<320))
        old,_,support = legacy(w,raw,p)
        distances = []
        for s in lights:
            e = s['emitter']
            if e['kind']=='tube':
                a = np.array(e['start'])
                d = np.subtract(e['end'],a)
                center = a+np.clip((p-a)@d/(d@d),0,1)[:,None]*d
            else:
                center = e.get('center',e.get('origin'))
            distances.append(np.linalg.norm(p-center,axis=1))
        for i,(index,(name,k)) in enumerate(fx.items()):
            key = 'effects/'+name.lower().removesuffix('.efx')+'.efx'
            data = bg.bsp.read_member(files,key) if key in files else None
            block = 'missing' if data is None else int(bool(re.search(rb'(?im)^\s*light\s*\{',data)))
            near = sorted((round(d[i],1),s['id']) for d,s in zip(distances,lights) if d[i]<=96)
            rows.append(dict(map=m,entity=index,fx=name,flags=k.get('spawnflags','0'),
                             origin=k.get('origin',''),directLightBlock=block,
                             meanVisibleLM=round(lm[i],4),rays=int(n[i]),legacy=round(old[i],4),
                             innerRGB=" ".join(map(str,inner[i].round(4))),innerRays=ni[i],
                             outerRGB=" ".join(map(str,outer[i].round(4))),outerRays=no[i],
                             support=round(support[i],3),nearby=json.dumps(near)))
    with (folder/'effects.csv').open('w',newline='') as h:
        writer=csv.DictWriter(h,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows),'effect entities,',len(set(r['fx'] for r in rows)),'raw names')


if __name__=='__main__':
    audit(Path(sys.argv[1]))
