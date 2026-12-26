"""Verify a complete, unbaked campaign against BSPs and SP captures."""
from collections import Counter
import json
import zipfile
from .rooms17_views import OUT, BASE, bg
from .adaptive_grid import verify
from .export_lightscene import check


def main():
    root = OUT/'after'
    files = bg.bsp.archive_view()
    man = verify(root, files)
    assert len(man)==34
    print('manifest',bg.sha((root/'manifest.json').read_bytes()))
    pack = OUT/'rooms17-lightscene.zip'
    assert bg.sha(pack.read_bytes()) == pack.with_suffix('.sha256').read_text().split()[0]
    logs = [(OUT/v/'home/RoomsNine/qconsole.log').read_text(errors='replace') for v in ('survey','trial')]
    forms = Counter()
    with zipfile.ZipFile(pack) as z:
        assert not z.testzip() and len(z.namelist())==35
        assert z.read('manifest.json')==(root/'manifest.json').read_bytes()
        for m,row in man.items():
            rel = 'maps/'+m+'.lightscene.json'
            before, after = (BASE/rel).read_bytes(), (root/rel).read_bytes()
            assert z.read(rel)==after and bg.sha(before)==row['base']
            scene = json.loads(after)
            check(scene)
            forms.update(s['emitter']['kind'] for s in scene['sources'])
            if before==after: continue
            assert after==(OUT/'pilot'/rel).read_bytes()
            for log,data in zip(logs,[before,after]):
                assert 'scene='+bg.sha(data) in log and 'bsp='+scene['bspSha256'] in log
            original = json.loads(before)
            assert dict(scene,sources=original['sources'])==original
            for a,b in zip(original['sources'],scene['sources'],strict=True):
                assert dict(a,emitter=b['emitter'])==b
                if a.get('efx') or a.get('bounceProxy'): assert a==b
            print(m,len(row['tuned']))
    print(forms)
    assert sum(forms.values())==10566


if __name__=='__main__': main()
