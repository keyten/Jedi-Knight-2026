"""Static campaign after transferring flames to FX. Keep archived packages immutable."""
import json
import sys
from pathlib import Path
from .pipeline import digest
from .proxy_roles import tag_package
from .export_lightscene import check

ROOT=Path('build/relighting/rooms4')
BASE=Path('../relighting/rooms3-unified')
REMOVED={'kor1':292,'kor2':30,'yavin2':30,'taspir2':5}


def publish(base=BASE,out=ROOT,edit=None):
    manifest=json.loads((base/'manifest.json').read_bytes())
    assert len(manifest)==34 and base.resolve()!=out.resolve()
    (out/'maps').mkdir(exist_ok=True,parents=True)
    for m,record in manifest.items():
        name=m+'.lightscene.json'
        raw=(base/'maps'/name).read_bytes()
        assert digest(raw)==record['sha256']
        scene=json.loads(raw)
        gone=[s for s in scene['sources'] if 'effect' in s['origin']]
        assert len(gone)==REMOVED.get(m,0)
        assert all(s['origin']['effect']==('env/lava_flow2' if m=='taspir2' else 'env/small_fire') for s in gone)
        scene['sources']=[s for s in scene['sources'] if s not in gone]
        prior={s['id']:s for s in json.loads(raw)['sources']}
        changed=edit(scene) if edit else False
        current={s['id']:s for s in scene['sources']}
        check(scene)
        data=json.dumps(scene,sort_keys=True,separators=(',',':'),allow_nan=False).encode() if changed or gone else raw
        (out/'maps'/name).write_bytes(data)
        manifest[m]=dict(base=digest(raw),sha256=digest(data),bytes=len(data),
                         removed=sorted(prior.keys()-current.keys()),added=sorted(current.keys()-prior.keys()),
                         tuned=sorted(k for k in prior.keys() & current.keys() if prior[k]!=current[k]),sources=len(scene['sources']))
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2))
    tag_package(out,{})
    print(sum(x['sources'] for x in manifest.values()),'static sources')


if __name__=='__main__':
    publish(BASE,Path(sys.argv[1]) if len(sys.argv)>1 else ROOT.parent/'rooms4-static')
