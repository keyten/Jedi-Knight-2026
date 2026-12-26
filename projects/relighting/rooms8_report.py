"""Record the art pass and keep a reproducible list of remaining review candidates."""
from .rooms8_audit import *
from .proxy_roles import FLAGS
from .export_lightscene import check

# Artist decisions keyed by the sorted 297-material campaign contact sheet.
def policy(i):
    if i in (234,235):return 'sky'
    if i in {0,20,24,25,26,27,29,30,31,32,33,34,40,48,49,55,66,67,68,69,70,75,76,85,87,94,99,100,
             101,102,103,112,131,133,134,135,138,144,145,152,154,155,159,160,161,226,227,238,251,252,
             254,255,262,271,278,279,284,286,287,288}:return 'effect-state-or-skybox'
    if i in {6,10,11,12,19,21,22,28,35,38,39,78,79,92,93,120,121,140,168,169,175,176,177,194,
             266,269,283,289,295}:return 'inspect-assembly'
    if i in {1,5,7,8,13,14,15,16,17,18,23,36,37,46,54,72,73,74,80,81,113,114,115,116,117,118,
             130,132,142,143,149,156,164,165,166,167,193,237,257,259,260,261,292,294}:return 'local-indicators'
    if i in {178,179,180,181,202,203,204,205,206,207,208,209,210,211,212,220,223,228,229,
             230,231,232,233}:return 'background-or-window'
    if 184<=i<=192:return 'animated-rune'
    return 'decorative-or-trim'

def report():
    mask=rows(ROOT/'mask-index.csv')
    assert len(mask)==297 and mask[197]['shader'].endswith('/screen1')
    ids={x['shader']:int(x['index']) for x in mask}
    material=rows(BASE/'coverage.csv')
    faces=rows(ROOT/'faces.csv')
    edits=rows(ROOT/'edits.csv')
    tests=rows(ROOT/'placement.csv')
    assert len(material)==433 and len(MAPS)==34
    assert len(rows(ROOT/'escape.csv'))==sum(len(load(m)['sources']) for m in MAPS)
    for m in MAPS:
        old=load(m)
        new=load(m,ROOT)
        check(new)
        prior={s['id']:s for s in old['sources']}
        current={s['id']:s for s in new['sources']}
        assert prior.keys()<=current.keys()
        assert new['environment']==old['environment']
        for key,s in prior.items():
            if any(s.get(k) for k in (*FLAGS,'efx','efxBounce')):assert current[key]==s
        for x in material:
            if x['map']!=m:continue
            shader=x['shader']
            match=[s for s in current.values() if s['origin'].get('shader')==shader and
                   s['channels']['direct'] and s['channels']['objects']]
            subset=[f for f in faces if f['map']==m and f['shader']==shader]
            x['index']=ids[shader]
            x['rooms8NamedLights']=len(match)
            x['rooms8IDs']=' '.join(l['id'] for l in match)
            x['visibleUnlinked7']=sum(bool(f['dc']) and not f['linked'] for f in subset)
            x['decision']=('edited' if any(e['map']==m and e['shader']==shader for e in edits)
                           else 'existing' if match else 'geometry-rejected' if any(t['map']==m and t['shader']==shader for t in tests)
                           else policy(x['index']))
    table(ROOT/'coverage.csv',material)
    before={(x['map'],x['id']):x for x in rows(ROOT/'escape.csv')}
    after={(x['map'],x['id']):x for x in rows(ROOT/'after.csv')}
    assert set(after)=={(x['map'],x['id']) for x in edits}
    assert all(int(x['solid'])==0 and float(x['free64'])>0 for x in after.values() if x['active']=='1')
    combined=before|after
    risks=[]
    for key,x in combined.items():
        if x['active']!='1':continue
        if float(x['own'])>.8 or x['closed']==x['samples']:raise ValueError(key)
        if float(x['free64'])==0 or float(x['blocked'])>.75:
            risks.append(x)
    table(ROOT/'watch.csv',risks)
    original={s['id']:s for s in load('t1_fatal',BASE.parent/'rooms6')['sources']}
    final=load('t1_fatal',ROOT)['sources']
    migration=[]
    for l in final:
        if not l['id'].startswith('coolant-'):continue
        replacements=[s['id'] for s in final if s['id'].startswith(('r7-coolant-','r8-pipe-'))
                      and s['origin']['surface']==l['origin']['surface']]
        if not replacements:continue
        src=original[l['id']]
        assert src['emitter']==l['emitter'] and l['channels']==dict(src['channels'],direct=False,indirect=False)
        migration.append(dict(map='t1_fatal',tube=l['id'],face=l['origin']['surface'],
                              originalChannels=json.dumps(src['channels'],sort_keys=True),
                              replacements=' '.join(replacements)))
    assert len(migration)==35
    table(ROOT/'migration.csv',migration)
    print(Counter(x['decision'] for x in material),len(risks))
    print(Counter(x['map'] for x in risks))
    print([(k,sum(int(x[k]) for x in rows(ROOT/'summary.csv'))) for k in ('points','brighter','darker')])

if __name__=='__main__':report()
