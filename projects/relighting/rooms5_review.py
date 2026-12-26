"""Offline comparison of the five static rooms5 edits against rooms4."""
from pathlib import Path
import csv
import json
from contextlib import ExitStack
from zipfile import ZipFile
from unittest.mock import patch
import numpy as np
from . import rooms4_preview as preview
from .rooms5 import ROOT, SOURCE, MAPS, digest, table
from .rooms4_art import bg, reflectance, Y, SCAN

VIEWS={'t2_wedge':[(1,-90),(4,40)],'t2_rogue':[(1,35),(5,0)],
       'kor2':[(3,-90),(2,0)],'hoth2':[(2,90),(5,-10)],
       't1_rail':[(1,0),(3,0)]}


def verify():
    manifest=json.loads((ROOT/'manifest.json').read_bytes())
    assert len(manifest)==34
    with (ROOT/'instances.csv').open() as f:
        instances={(r['map'],int(r['entity'])):r['effect'] for r in csv.DictReader(f)}
    for m,entry in manifest.items():
        data=(ROOT/'maps'/(m+'.lightscene.json')).read_bytes()
        assert entry['sha256']==digest(data)
        src=json.loads(data)['sources']
        assert len(src)==entry['sources']
        for l in src:
            if l.get('efx'):
                assert instances[m,l['origin']['fxEntity']]==l['origin']['effect']
            if l.get('efx') or l.get('replacedBy'):
                assert not any(l['channels'].values()) and l['authoredChannels']
            if l.get('efxBounce'):
                assert l['bounceProxy']
                b=l['efxBounce']
                assert all(instances[m,i]==b['effect'] for i in b['entities'])


def trace(files):
    summary=[]
    for m in MAPS:
        g=bg.Geometry(bg.bsp.Bsp(m,files),reflectance())
        data=np.load(SCAN/(m+'.npz'))
        p=data['p']
        def evaluate(folder):
            scene=json.loads((folder/'maps'/(m+'.lightscene.json')).read_bytes())
            assert not any('cookie' in x['emitter'] for x in scene['sources'])
            return bg.bake(g,scene,{},p)[:,0]@Y*.282094792e-4
        old=evaluate(SOURCE)
        new=evaluate(ROOT)
        assert np.isfinite(new).all()
        d=new-old
        for i in np.argsort(-abs(d))[:6]:
            summary.append(dict(map=m,position=' '.join(map(str,p[i])),before=old[i],after=new[i]))
        print(m,len(d),sum(d>.001),sum(d<-.001),d.min(),d.max(),flush=True)
        np.savez(ROOT/(m+'.npz'),p=p,before=old,after=new)
    table(ROOT/'samples.csv',summary)


def fx_preview(files):
    # Temporary in-memory-equivalent variant rendered through the stock offline atlas.
    # The local preview helper excludes any source carrying origin.effect.
    import tempfile
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        folder=Path(temp)
        (folder/'maps').mkdir()
        views={'kor2':[(2,0),(6,-50)], 'kor1':[([-480,-32,-2992],180)],
               't1_rail':[(3,0)]}
        for m in views:
            name=m+'.lightscene.json'
            scene=json.loads((ROOT/'maps'/name).read_bytes())
            for s in scene['sources']:
                if s.get('efx'):
                    s['channels']=s['authoredChannels']
                    del s['origin']['effect']
            (folder/'maps'/name).write_text(json.dumps(scene))
        with patch.multiple(preview,BASE=ROOT,ROOT=folder,VIEWS=views):
            preview.run(files)
        (ROOT/'fx-study.png').write_bytes((folder/'direct.png').read_bytes())


if __name__=='__main__':
    verify()
    with ExitStack() as stack:
        files=bg.bsp.archive_view()
        archives={p:stack.enter_context(ZipFile(p)) for p in {p for p,_ in files.values()}}
        def read(index,key):
            path,name=index[key]
            return archives[path].read(name)
        with patch.object(bg.bsp,'read_member',read):
            import sys
            fx_preview(files)
            if "--fx-only" in sys.argv:sys.exit(0)
            trace(files)
            with patch.multiple(preview,BASE=SOURCE,ROOT=ROOT,VIEWS=VIEWS):
                preview.run(files)
