"""Re-use the verified alpha16 receipt only for an identical t1_fatal input."""
from pathlib import Path
import json,hashlib,zipfile
ROOT=Path('build/relighting')
OUT=ROOT/'rooms16'
def sha(data):return hashlib.sha256(data).hexdigest()
def main():
    original=ROOT/'review15/rooms15-alpha16-input.zip'
    assert sha(original.read_bytes())==original.with_suffix('.sha256').read_text().split()[0]
    rel='maps/t1_fatal.lightscene.json'
    with zipfile.ZipFile(original) as old:
        ref=json.loads(old.read('manifest.json'))['t1_fatal']
        assert old.read(rel)==(OUT/'after'/rel).read_bytes()
    man=json.loads((OUT/'after/manifest.json').read_bytes())
    assert len(man)==34 and man['t1_fatal']['sha256']==ref['sha256']
    a=man['t1_fatal']['tubeTransport']
    b=ref['tubeTransport']
    assert dict(a,code=b['code'],baker=b['baker'])==b
    man['t1_fatal']['tubeTransport']=b
    target=OUT/'rooms16-alpha16-input.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('manifest.json',json.dumps(man,indent=2))
        for m in sorted(man):
            scene='maps/'+m+'.lightscene.json'
            z.write(OUT/'after'/scene,scene)
    for path in (target,OUT/'rooms16-lightscene.zip'):
        with zipfile.ZipFile(path) as z:
            assert z.testzip() is None and len(z.namelist())==35
            for m,row in man.items():
                raw=z.read('maps/'+m+'.lightscene.json')
                assert sha(raw)==row['sha256']
                old=(ROOT/'rooms15/after/maps'/(m+'.lightscene.json')).read_bytes()
                assert sha(old)==row['base']
                assert (old!=raw)==(m in ['t2_rancor','vjun2','t3_rift','t3_bounty','vjun3'])
                assert [s for s in json.loads(raw)['sources'] if s.get('efx')]==[s for s in json.loads(old)['sources'] if s.get('efx')]
    target.with_suffix('.sha256').write_text(sha(target.read_bytes())+'  '+target.name+'\n')
    print(sum(r['sources'] for r in man.values()))
if __name__=='__main__':main()
