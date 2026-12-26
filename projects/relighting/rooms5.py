"""Rooms 5. A single tagged source file for the baker and the game."""
import copy
import csv
import json
from pathlib import Path
import numpy as np
from .rooms5_fx import ROOT, SOURCE, audit, table
from .rooms4 import BASE
from .export_lightscene import check
from .pipeline import digest
from .proxy_roles import FLAGS, compile_scene

MAPS=('t2_wedge','t2_rogue','kor2','hoth2','t1_rail')
RINGS={258:124,259:76,260:73,261:72,262:75,263:74,264:123,265:122}
# Warm floor returns under the two banks of braziers, not new direct fire.
RETURNS={
 'kor1':{'aisle256-7142':[394,395],'aisle480-7142':[396,397,398,399],
         'aisle704-7142':[400,401],'stone-return-884':[359,360],
         'stone-return-883':[363,364],'stone-return-6475':[243,246],
         'stone-return-6763':[247,250]},
 'kor2':{'bounce-broken-stair':[143],'bounce-landing':[482,483]},
 'yavin2':{'return-entrance':[514,537],'return-turn':[450,454],'return-vault':[501,499]},
}


def park(s):
    # Keep authored radiometry, shape and the original routing for future filtering.
    s['authoredChannels']=s['channels']
    s['channels']=dict.fromkeys(s['channels'],False)


def attach(s,fx):
    s['efx']=True
    s['origin'].update(effect=fx['effect'],fxEntity=int(fx['entity']))
    park(s)


def adjust(m, lamps):
    def scale(pattern, numbers, factor):
        for i in numbers:
            lamps[pattern.format(i)]['emitter']['luminanceNits']*=factor
    if m=='t2_wedge':
        # Pair on the tall landing, then four downlights on the bottom shaft tier.
        scale('fixture-{}',[9381,9382],1.7)
        scale('fixture-{}',[9387,9390,9393,9396],1.45)
    elif m=='t2_rogue':
        # End markers, then perimeter uplights. Keep the central lane cooler and darker.
        scale('fixture-{}',[5205,5206,5207,5208],1.55)
        scale('fixture-{}',[5201,5202,5203,5204,5209,5210,5211,5212],1.22)
    elif m=='kor2':
        # Keep the ward distinct from the amber bowls in the tomb.
        scale('panel-{}',[4643,4644,4645,4646,4647],1.25)
    elif m=='hoth2':
        # Second row washes the lower lift deck. Avoid strengthening the top-facing side.
        scale('model-{}-0',range(653,659),1.35)
        scale('panel-{}-0',[5914],1.22)
    elif m=='t1_rail':
        scale('rail-{}',[4763,4764,4765,4766],1.45)


def build():
    instances=audit()
    fx={(x['map'],int(x['entity'])):x for x in instances}
    fog=json.loads(Path('docs/fog-scale/recommendations.json').read_bytes())
    manifest=json.loads((SOURCE/'manifest.json').read_bytes())
    archived=json.loads((BASE/'manifest.json').read_bytes())
    links,roles=[],[]
    (ROOT/'maps').mkdir(exist_ok=True,parents=True)
    for m,entry in manifest.items():
        name=m+'.lightscene.json'
        raw=(SOURCE/'maps'/name).read_bytes()
        prev=(BASE/'maps'/name).read_bytes()
        assert digest(raw)==entry['sha256'] and digest(prev)==archived[m]['sha256']
        doc=json.loads(raw)
        lamps={s['id']:s for s in doc['sources']}
        prior=copy.deepcopy(lamps)
        adjust(m,lamps)
        for key,change in fog.get(m,{}).items():
            lamps[key]['channels'].update(change['channels'])
            lamps[key]['fogScale']=change['fogScale']
        for s in json.loads(prev)['sources']:
            key=s['id']
            if key in lamps:continue
            o=s['origin']
            if 'effect' in o:
                i=o.get('fxEntity',o.get('entity'))
                owner=fx[m,i]
                assert owner['effect']==('env/small_fire_kor1' if m=='kor1' else o['effect'])
                if o['effect']!=owner['effect']:o['stockEffect']=o['effect']
                attach(s,owner)
            else:
                assert s['bounceProxy'] and key in ('return-arch','return-west-grille')
                s['replacedBy']=[x for x in lamps if x.startswith('ceiling-14537-' if key=='return-west-grille' else ('ceiling-14022-','ceiling-14023-','ceiling-14024-'))]
                park(s)
            lamps[key]=s
        for key,ids in RETURNS.get(m,{}).items():
            s=lamps[key]
            assert s['bounceProxy'] and all(lamps[f'fire-{i}']['efx'] for i in ids)
            s['efxBounce']={'effect':fx[m,ids[0]]['effect'],'entities':ids}
        if m=='t3_bounty':
            # Three more small fires on the ledge. EFX owns emission.
            for i in (1332,1333,1334):
                owner=fx[m,i]
                assert owner['effect']=='env/small_fire'
                p=np.fromstring(owner['origin'],sep=' ')
                key=f'fire-{i}'
                s=dict(id=key,origin=dict(kind='manual'),rangeWorld=104,
                       channels=dict(direct=True,objects=True,indirect=True,specular=True,fog=True,shadows=True),
                       emitter=dict(kind='tube',start=(p+[0,0,3]).tolist(),end=(p+[0,0,17]).tolist(),
                                    radius=7,luminanceNits=18000))
                rgb=np.array([1,.59,.34])
                s['colorY1']=(rgb/(rgb@[.2126,.7152,.0722])).tolist()
                attach(s,owner)
                lamps[key]=s
        if m=='t1_rail':
            # The blue panel remains lit. Transfer a fraction of the assembly to the pulse.
            for i,surface in RINGS.items():
                owner=fx[m,i]
                lamp=lamps[f'rail-{surface}']
                assert owner['effect']=='misc/genrings'
                p=np.fromstring(owner['origin'],sep=' ')
                assert np.linalg.norm(lamp['emitter']['center']-p)<96
                s=copy.deepcopy(lamp)
                s['id']=f'ring-{i}'
                s['origin']=dict(kind='manual',pairedFixture=lamp['id'])
                s['emitter']['luminanceNits']*=.25
                lamp['emitter']['luminanceNits']*=.75
                attach(s,owner)
                lamps[s['id']]=s
        doc['sources']=list(lamps.values())
        check(doc)
        compile_scene(doc)
        for s in doc['sources']:
            if s.get('efx') or s.get('efxBounce'):
                b=s.get('efxBounce')
                o=s['origin']
                if not b:assert not any(s['channels'].values())
                links.append(dict(map=m,id=s['id'],role='bounce' if b else 'direct',
                                  effect=b['effect'] if b else o['effect'],
                                  entities=' '.join(map(str,b['entities'])) if b else o['fxEntity']))
            for flag in FLAGS:
                if s.get(flag):roles.append(dict(map=m,id=s['id'],flag=flag,specular=s['channels']['specular']))
        changed=sorted(k for k in prior if prior[k]!=lamps[k])
        added=sorted(lamps.keys()-prior.keys())
        data=json.dumps(doc,sort_keys=True,separators=(',',':'),allow_nan=False).encode() if changed or added else raw
        (ROOT/'maps'/name).write_bytes(data)
        manifest[m]=dict(base=digest(raw),sha256=digest(data),bytes=len(data),sources=len(lamps),
                         added=added,tuned=changed,removed=[])
        if changed or added:print(m,len(added),len(changed))
    table(ROOT/'links.csv',links)
    table(ROOT/'roles.csv',roles)
    (ROOT/'manifest.json').write_text(json.dumps(manifest,indent=2))
    print(sum(x['sources'] for x in manifest.values()),len(links),len(roles))


if __name__=='__main__':
    build()
