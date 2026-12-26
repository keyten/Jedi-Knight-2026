"""Build an offline SP contact sheet and an auditable table from finished captures."""
import csv
import hashlib
from pathlib import Path
import json
import re
import numpy as np
from PIL import Image
from .stage07_grid import ROOT, MAPS, poses, SOURCE

MIST=('hoth2','taspir1','t1_rail')


def home(label):
    return ROOT/label/'home/OpenJK'


def compare():
    labels=['pilot','integrated','control','reshoot','revised','mistTest']
    logs={k:(home(k)/'qconsole.log').read_text(errors='replace') for k in labels
          if (home(k)/'qconsole.log').is_file()}
    blocks={k:{part.splitlines()[0].strip():part.split('Wrote screenshots/')[0]
               for part in data.split('CHECK_')[1:]} for k,data in logs.items()}
    out=ROOT/'review'
    (out/'frames').mkdir(parents=True,exist_ok=True)
    rows=[]
    (out/'maps').mkdir(exist_ok=True)
    manifest={}
    html=['<!doctype html><meta charset="utf-8"><title>LightScene 07</title>',
          '<style>body{background:#15171a;color:#ddd;max-width:1260px;margin:2em auto;font:16px system-ui}img{width:100%}h2{margin-top:2em}header{position:sticky;top:0;background:#15171a;padding:1em 0}span{display:inline-block;width:33%}</style>',
          '<h1>Кампания · LightScene 07</h1><p>Штатные lightmaps, автоэкспозиция. Справа усилена абсолютная разница итоговых RGB8. На неё влияют экспозиция, анимация и эффекты. Оценивать вклад ламп по одной разнице нельзя.</p>',
          '<p><a style="color:#aef" href="art.html">Художественные правки до и после</a></p>',
          '<header><span>Без LightScene</span><span>LightScene</span><span>Разница ×4</span></header>']
    art=html[:2]+['<h1>Художественные правки</h1><header>Слева предыдущая LightScene, справа новая. В цехе ручная экспозиция, на остальных картах автоматическая.</header>']
    for m in MAPS:
        label='reshoot' if m.startswith('academy') else 'pilot' if m in MAPS[:3] else 'integrated'
        if m=='t3_stamp': label='revised'
        source=ROOT/'blue/maps' if m=='t3_stamp' else SOURCE
        if m in MIST:
            label='mistTest'
            source=ROOT/'mist/maps'
        sha=hashlib.sha256((source/(m+'.lightscene.json')).read_bytes()).hexdigest()
        (out/'maps'/(m+'.lightscene.json')).write_bytes((source/(m+'.lightscene.json')).read_bytes())
        manifest[m]=dict(sha256=sha,previous=hashlib.sha256((SOURCE/(m+'.lightscene.json')).read_bytes()).hexdigest(),
                         added=['gate-task-2943','gate-task-2942','gate-field-6678'] if m=='t3_stamp' else [])
        if m in MIST:
            orig=json.loads((SOURCE/(m+'.lightscene.json')).read_bytes())
            new=json.loads((source/(m+'.lightscene.json')).read_bytes())
            muted=[]
            for s,t in zip(orig['sources'],new['sources']):
                if s!=t:
                    s['channels']['fog']=False
                    muted.append(s['id'])
            assert orig==new and muted
            manifest[m]['fogOff']=muted
        if m in MIST or m=='t3_stamp':
            art+=['<h2>'+m+'</h2>']
        html+=['<h2>'+m+'</h2>']
        for i,p in enumerate(poses(m)):
            key=m+'-'+str(i)
            a,b=[blocks[k][key] for k in ('control',label)]
            assert 'usage (developer)' not in a+b and 'scene='+sha in b and 'localDirect=legacy' in b, key
            if m not in MAPS[:3]:
                def camera(msg):
                    return re.findall(r'FX_CAMERA[^\r\n]*',msg)
                assert camera(a) and camera(a)==camera(b), key
            def read(k):
                return np.array(Image.open(home(k)/'screenshots'/(key+'.tga')).convert('RGB'),dtype=int)
            x,y=read('control'),read(label)
            if m in MIST or m=='t3_stamp':
                old,new=('study','blueTest') if m=='t3_stamp' else ('integrated',label)
                pair=np.hstack([read(old),read(new)]).astype('uint8')
                Image.fromarray(pair).save(out/'frames'/('art-'+key+'.png'))
                art+=['<img loading="lazy" src="frames/art-'+key+'.png" alt="'+key+'">']
            diff=abs(x-y)
            assert x.shape==y.shape==(234,416,3)
            rgb=np.hstack([x,y,np.minimum(255,4*diff)]).astype('uint8')
            Image.fromarray(rgb).save(out/'frames'/(key+'.jpg'),quality=92,subsampling=0)
            html+=['<img loading="lazy" src="frames/'+key+'.jpg" alt="'+key+'">']
            def number(pattern):
                match=re.search(pattern,b)
                return float(match[1]) if match else None
            rows.append(dict(map=m,id=i,profile=label,pose=' '.join(map(str,p)),scene=sha,
                             grid='L2-or-legacy' in b,local='Local owner=LightScene' in b,
                             selectionMs=number(r'selection=([\d.]+)'),gridUs=number(r'meanUs=([\d.]+)'),
                             dropped=number(r'Local rect .*?dropped=(\d+)'),
                             delta=round(diff.mean(),3),clipA=round((x.min(2)>=250).mean(),4),
                             clipB=round((y.min(2)>=250).mean(),4),
                             black=round((y.max(2)<8).mean(),4)))
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2))
    (out/'STAGE07.md').write_bytes((Path(__file__).parent/'lightscene/STAGE07.md').read_bytes())
    probes=re.findall(r'Grid probe \(([^)]+)\) ([^\r\n]+)',logs['revised'])[-20:]
    assert len(probes)==20 and len({p for p,_ in probes})==20
    with (out/'stamp.csv').open('w',newline='') as f:
        data=[dict(position=p,**dict(kv.split('=') for kv in line.split())) for p,line in probes]
        w=csv.DictWriter(f,fieldnames=data[0])
        w.writeheader()
        w.writerows(data)
    (out/'index.html').write_text('\n'.join(html),encoding='utf8')
    (out/'art.html').write_text('\n'.join(art),encoding='utf8')
    with (out/'shots.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
    print(len(rows),sum(r['grid'] for r in rows),sum(r['local'] for r in rows))


if __name__=='__main__':
    compare()
