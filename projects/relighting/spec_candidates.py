"""Non-destructive stage 1 sidecars. No deployment, no change to grid hashes."""
from pathlib import Path
import csv
import hashlib
import json
import math
from collections import Counter
import numpy as np
from .export_lightscene import check

ROOT = Path("build/relighting")
OUT = ROOT/'spec-review'
CANDIDATES = OUT/'candidates'
UNITS = 33.333333


def lumens(e,units):
    kind = e['kind']
    if kind=='spot':
        return math.pi*(2-e['cosOuter']-e['cosInner'])*e['peakCandela']
    if kind=='point':
        return 4*math.pi*e['peakCandela']
    area = math.prod(e['size']) if kind=='rect' else 2*math.pi*e['radius']*math.dist(e['start'],e['end'])
    return math.pi*area*e['luminanceNits']/units**2


def point(e,units):
    if e['kind']!='tube':
        raise ValueError('Expected a cylindrical emitter')
    return dict(kind='point',center=[(x+y)/2 for x,y in zip(e['start'],e['end'])],
                radius=e['radius'],peakCandela=lumens(e,units)/(4*math.pi))


def change(name,s,units,reference):
    o,e = s['origin'],s['emitter']
    if (name=='t1_surprise' and o.get('model')=='models/map_objects/desert/cave_lamp.md3') or (
            name=='kor2' and o.get('shader')=='models/map_objects/korriban/torch_hang'
            and o.get('effect')=='env/small_fire'):
        s['emitter']=point(e,units)
        return 'point'
    if (name=='vjun2' and o.get('shader')=='textures/imperial/light_prison'
            and e['kind']=='rect' and min(e['size'])<=2.01):
        s['emitter']=dict(e,luminanceNits=reference)
        return 'trim'
    return 'keep'


def windows():
    lights=json.loads((ROOT/'t2_rogue/ltc.json').read_bytes())['lights']
    geo={s['i']:s for s in json.loads((ROOT/'t2_rogue/geo.json').read_bytes())}
    for l in lights:
        if l.get('name')!='textures/rooftop/building_ext6' or l.get('type')!='rect':
            continue
        x,y,z=l['center']
        if y not in (-1408.25,-1663.75) or not -2496<x<-2112 or not -240<z<-110:
            continue
        if l['review'] or l['animated']:
            continue
        rgb=np.array(l['color'])*l['intensity']
        intensity=rgb@[.2126,.7152,.0722]
        face=5083 if y==-1408.25 else 5076
        surface=geo[face]
        if (surface['k']!=l['name'] or not np.allclose(surface['n'],np.cross(l['right'],l['up']),atol=.001)
                or not np.allclose(np.array(l['center'])-.25*np.array(surface['n']),
                                   np.clip(l['center'],surface['lo'],surface['hi']))):
            raise ValueError(face)
        yield dict(id=f'window-{face}-{abs(round(x))}-{abs(round(z))}',
            origin=dict(kind='shader',shader=l['name'],surface=face),
            channels=dict(direct=False,indirect=False,objects=True,specular=True,fog=False,shadows=False),
            colorY1=(rgb/intensity).tolist(),rangeWorld=l['range'],
            emitter=dict(kind='rect',center=l['center'],direction=[0,-1 if face==5083 else 1,0],
                         right=l['right'],size=[2*l['halfWidth'],2*l['halfHeight']],luminanceNits=intensity*10000))


def run():
    CANDIDATES.mkdir(parents=True,exist_ok=True)
    records,manifest=[],{}
    for f in sorted((ROOT/'lightscene/maps').glob('*.lightscene.json')):
        data=f.read_bytes()
        d=json.loads(data)
        name,u=d['map'],d['worldUnitsPerMeter']
        check(d)
        control=[s['emitter']['luminanceNits'] for s in d['sources']
                 if s['origin'].get('shader')=='textures/imperial/light_prison'
                 and min(s['emitter']['size'])>2.01]
        changes=[]
        for s in d['sources']:
            e,o=s['emitter'],s['origin']
            shape=e['kind']
            aspect=''
            if shape=='tube':
                aspect=math.dist(e['start'],e['end'])/(2*e['radius'])
            elif shape=='rect':
                aspect=max(e['size'])/min(e['size'])
            action=change(name,s,u,float(np.median(control)) if control else None)
            after=s['emitter']
            before_flux,after_flux=lumens(e,u),lumens(after,u)
            if action=='point' and not math.isclose(before_flux,after_flux):
                raise ValueError(s['id'])
            if action!='keep':
                changes.append(dict(id=s['id'],old=e,new=after))
            records.append(dict(map=name,id=s['id'],type=shape,owner=o['kind'],
                asset=o.get('model',o.get('shader',o.get('effect',''))),effect=o.get('effect',''),
                aspect=aspect,nits=e.get('luminanceNits',''),cd=e.get('peakCandela',''),
                nominalLm=before_flux,rangeWorld=s['rangeWorld'],action=action,trialLm=after_flux))
        if name=='t2_rogue':
            for s in windows():
                d['sources'].append(s)
                changes.append(dict(id=s['id'],add=s))
        if changes:
            check(d)
            out=(json.dumps(d,allow_nan=False,sort_keys=True,separators=(',',':'))+'\n').encode()
            (CANDIDATES/f.name).write_bytes(out)
            manifest[name]=dict(input=hashlib.sha256(data).hexdigest(),trial=hashlib.sha256(out).hexdigest(),
                                changes=changes)
    (CANDIDATES/'changes.json').write_text(json.dumps(manifest,indent=2))
    with (OUT/'emitters.csv').open('w',newline='') as fh:
        w=csv.DictWriter(fh,list(records[0]))
        w.writeheader()
        w.writerows(records)
    print(Counter(r['action'] for r in records))


if __name__=='__main__':
    run()
