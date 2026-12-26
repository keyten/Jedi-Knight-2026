"""Verify SP logs and make an isolated, reproducible authoring package."""
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import numpy as np
from PIL import Image
from .deep_art import EDITED
from .deep_views import series,expand,ACTORS
from .deep_scan import ROOT,SOURCE

OUT=ROOT/'review'
LABELS={m:'final' for m in EDITED}


def digest(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def records(label,m,count,actor=False):
    home=ROOT/(label+('Actors' if actor else 'SP'))/'home/OpenJK'
    text=(home/'qconsole.log').read_text(errors='replace')
    doc=ROOT/label/'maps'/(m+'.lightscene.json')
    blocks=[]
    for i in range(count):
        part=text.split(f'CHECK_{m}-{i}\n',1)[1].split('CHECK_',1)[0]
        before,after=part.split(f'Wrote screenshots/{m}-{i}.tga',1)
        assert 'scene='+digest(doc) in before and 'Local owner=LightScene' in before
        assert 'L2-or-legacy' in before and 'localDirect=legacy' in before
        cameras=re.findall(r'FX_CAMERA[^\n]+',before)
        if actor:
            cameras=[str(ACTORS[m][i])]
        else:
            assert len(cameras)==3 and len(set(cameras))==1
        frame=home/'screenshots'/f'{m}-{i}.tga'
        blocks.append((cameras[0],np.asarray(Image.open(frame).convert('RGB'),int)))
    probes=[]
    for position,values in re.findall(r'Grid probe \(([^)]+)\) ([^\n]+)',after):
        probes.append(dict(position=position,**dict(kv.split('=') for kv in values.split())))
    return blocks,probes


def writecsv(name,rows):
    with (OUT/name).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)


def main():
    tour,points=series(EDITED)
    expand(tour,points)
    (OUT/'maps').mkdir(parents=True,exist_ok=True)
    (OUT/'frames').mkdir(exist_ok=True)
    (OUT/'prompts').mkdir(exist_ok=True)
    docs=Path(__file__).parent/'lightscene'
    for f in docs.glob('07?.md'):
        shutil.copyfile(f,OUT/'prompts'/f.name)
    if (docs/'DEEP.md').exists():
        shutil.copyfile(docs/'DEEP.md',OUT/'DEEP.md')
    manifest={}
    html=['<!doctype html><meta charset="utf-8"><title>Свет кампании</title>',
          '<style>body{background:#12171e;color:#e9edf5;max-width:1250px;font:16px system-ui;margin:2em auto}img{width:100%;display:block}p{color:#b8c9d9}header{position:sticky;top:0;padding:1em 0;background:#12171e}span{display:inline-block;width:33%}a{color:#9bd3ff}</style>',
          '<h1>Свет кампании · дополнительные ракурсы</h1><p>Фиксированная экспозиция. Показан весь кадр, включая анимацию и эффекты. Разница усилена в четыре раза. Яркость SH измерена отдельно в <a href="receivers.csv">контрольных точках</a>.</p>',
          '<header><span>Этап 07</span><span>Новая версия</span><span>Разница ×4</span></header>']
    frames=[]
    probes=[]
    actors=[]
    for f in sorted(SOURCE.glob('*.lightscene.json')):
        m=f.name.split('.')[0]
        label=LABELS.get(m)
        trial=ROOT/label/'maps'/f.name if label else f
        src=f if m=='hoth3' else trial
        shutil.copyfile(src,OUT/'maps'/f.name)
        old,new=[json.loads(p.read_bytes()) for p in (f,src)]
        a,b=[{s['id']:s for s in x.pop('sources')} for x in (old,new)]
        assert old==new and a.keys()<=b.keys()
        added=sorted(b.keys()-a.keys())
        modified=sorted(k for k in a if a[k]!=b[k])
        manifest[m]=dict(sha256=digest(src),stage07=digest(f),added=added,modified=modified,total=len(b))
        if m=='hoth3':
            manifest[m]['rejected']=digest(trial)
        if not label:continue
        if m in ACTORS:
            assert digest(ROOT/'baseActors/rdsp-rend2_x86_64.dll')==digest(ROOT/(label+'Actors/rdsp-rend2_x86_64.dll'))
            before,_=records('base',m,len(ACTORS[m]),True)
            after,_=records(label,m,len(ACTORS[m]),True)
            actors.append(f'<h2>{m}</h2>')
            if m=='hoth3':
                actors.append('<p>Оба варианта отклонены. В maps оставлен исходный свет слева.</p>')
            alt=records('floor',m,len(ACTORS[m]),True)[0] if m in ('hoth3','vjun3') else None
            if alt:
                actors.append('<p>Третья колонка — отклонённая проба отражённого света от пола.</p>')
            for i,((_,u),(_,v)) in enumerate(zip(before,after)):
                key=f'actor-{m}-{i}'
                pair=[u,v]+([alt[i][1]] if alt else [])
                Image.fromarray(np.hstack(pair).astype('uint8')).save(OUT/'frames'/(key+'.png'))
                actors.append(f'<p>{key}</p><img src="frames/{key}.png" alt="{key}">')
        html.append(f'<h2>{m}</h2><p>Добавлено {len(added)}, изменено {len(modified)}</p>')
        if m=='hoth3':
            html.append('<p>Проба отклонена. В maps сохранён левый вариант. Данные after для этой карты относятся к пробе.</p>')
        assert digest(ROOT/'base/maps'/f.name)==digest(f)
        before,x=records('base',m,len(tour[m]))
        after,y=records(label,m,len(tour[m]))
        assert len(x)==len(y)==len(points[m]), (m,len(x),len(y),len(points[m]))
        for l,r in zip(x,y):
            assert l['position']==r['position'] and l['legacy']==r['legacy']
            probes.append(dict(map=m,apply=m!='hoth3',xyz=l['position'],legacy=l['legacy'],before=l['L2'],after=r['L2'],
                               statusBefore=l['status'],statusAfter=r['status'],support=r['support']))
        for i,((ca,u),(cb,v)) in enumerate(zip(before,after)):
            assert ca==cb
            diff=abs(u-v)
            key=f'{m}-{i}'
            frames.append(dict(map=m,apply=m!='hoth3',index=i,camera=ca,delta=round(diff.mean(),4),
                               clipBefore=round((u.min(2)>248).mean(),5),clipAfter=round((v.min(2)>248).mean(),5)))
            rgb=np.hstack([u,v,np.minimum(255,4*diff)]).astype('uint8')
            Image.fromarray(rgb).save(OUT/'frames'/(key+'.png'))
            html.append(f'<p>{key} · Δ RGB {diff.mean():.2f}</p><img src="frames/{key}.png" alt="{key}">')
    html.insert(3,'<p><a href="actors.html">Сравнение на персонаже</a></p>')
    (OUT/'index.html').write_text('\n'.join(html),encoding='utf8')
    actorPage=html[:2]+['<h1>Персонаж при ручной экспозиции</h1><p>Изолированные статичные позиции. Камера третьего лица зависит от коллизий. Это визуальный контроль, а не измерение яркости конкретного материала.</p><header>Первая колонка — этап 07, вторая — пробная версия</header>']+actors
    (OUT/'actors.html').write_text('\n'.join(actorPage),encoding='utf8')
    (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2))
    writecsv('frames.csv',frames)
    writecsv('receivers.csv',probes)
    print(len(frames),len(probes),sum(r["total"] for r in manifest.values()))


if __name__=='__main__':
    main()
