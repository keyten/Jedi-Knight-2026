"""Package complete scenes, panorama index and paired SP captures."""
import csv
import json
import re
import shutil
from pathlib import Path
from hashlib import sha256
import numpy as np
from PIL import Image,ImageDraw
from .room_tour import ROOT,VIEWS,series

SOURCE=ROOT.parent/'deep/review/maps'
OUT=ROOT/'review'
DOCS=Path(__file__).parent/'lightscene'

def recording(m):
    name=m+'.lightscene.json'
    for label in ('final','fine','after'):
        path=ROOT/label/'maps'/name
        if path.exists() and path.read_bytes()==(ROOT/'final/sources'/name).read_bytes():
            return label
    raise ValueError('No matching capture for '+m)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def table(name,rows):
    with (OUT/name).open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)


def sp(m,label,*,root=ROOT,route=series,fx_fallback=False):
    home=root/(label+'SP/home/OpenJK')
    text=(home/'qconsole.log').read_text(errors='replace')
    assert 'STAGE07_DONE' in text
    poses,points=route(m)
    doc=root/label/'maps'/(m+'.lightscene.json')
    frames=[]
    for j,p in enumerate(poses):
        block=text.split(f'CHECK_{m}-{j}\n',1)[1].split('CHECK_',1)[0]
        log,post=block.split(f'Wrote screenshots/{m}-{j}.tga',1)
        assert 'scene='+digest(doc) in log and 'Local owner=LightScene' in log
        assert ('unresolved FX overlap' if fx_fallback else 'L2-or-legacy') in log
        assert 'localDirect=legacy' in log
        cmd='setviewpos' if j%2 else 'FX_CAMERA'
        cameras=re.findall(cmd+r'[^\n]+',log)
        assert cameras and len(set(cameras))==1,(m,j,cameras)
        frames.append((cameras[0],np.array(Image.open(home/'screenshots'/f'{m}-{j}.tga').convert('RGB'),int)))
    probes={}
    for pos,values in re.findall(r'Grid probe \(([^)]+)\) ([^\n]+)',post):
        probes[tuple(map(float,pos.split()))]=dict(x.split('=') for x in values.split())
    assert set(probes)==(set() if fx_fallback else set(map(tuple,points))),(m,set(map(tuple,points))-set(probes))
    return frames,probes


def main():
    for folder in ['maps','frames','atlas']:
        (OUT/folder).mkdir(exist_ok=True,parents=True)
    manifest={}
    groups=[]
    probes=[]
    points=[]
    changes=[]
    html=['<!doctype html><meta charset="utf-8"><title>Обзор кампании</title>',
          '<style>body{max-width:1250px;background:#15181c;color:#ecf1f5;font:16px system-ui;margin:2em auto}img{max-width:100%;display:block}a{color:#96daf1}header{background:#15181c;padding:12px 0;position:sticky;top:0}span{width:33%;display:inline-block}</style>',
          '<h1>Помещения кампании</h1><p><a href="groups.csv">Группы</a> · <a href="points.csv">Все позиции</a> · <a href="probes.csv">Игровые пробы</a> · <a href="changes.csv">Источники</a></p>',
          '<p>Скрытый SP, фиксированная экспозиция. Разница включает анимацию и эффекты. В парных кадрах с персонажем совпадает команда перемещения, камера может сместиться. Ниже — панорамы BSP с индивидуальной экспозицией.</p>',
          ' · '.join(f'<a href="#{m}">{m}</a>' for m in sorted(VIEWS)),
          '<header><span>Предыдущая сцена</span><span>Итог</span><span>Разница ×4</span></header>']
    atlas=[]
    for f in sorted(SOURCE.glob('*.lightscene.json')):
        m=f.name.split('.')[0]
        a=dict(np.load(ROOT/(m+'.npz')))
        assert digest(f)==a['sha']
        label=recording(m) if m in VIEWS else 'before'
        final=f if label=='before' else ROOT/label/'maps'/f.name
        if m=='t1_inter':
            assert json.loads(final.read_bytes())==json.loads(f.read_bytes())
            final=f
        shutil.copyfile(final,OUT/'maps'/f.name)
        old={s['id']:s for s in json.loads(f.read_bytes())['sources']}
        new={s['id']:s for s in json.loads(final.read_bytes())['sources']}
        assert old.keys()<=new.keys()
        edited=[i for i in new if i in old and old[i]!=new[i]]
        added=sorted(new.keys()-old.keys())
        for i in edited+added:
            s=new[i]
            changes.append(dict(map=m,id=i,change='added' if i in added else 'edited',
                surface=s['origin'].get('surface'),specular=s['channels']['specular'],fog=s['channels']['fog']))
        manifest[m]=dict(sha256=digest(final),base=digest(f),sources=len(new),added=added,edited=edited)
        cur=a['cur']
        if edited or added:
            scan=np.load(ROOT/label/(m+'.npz'))
            assert scan['sha']==digest(final)==digest(ROOT/'final/sources'/f.name)
            cur=scan['cur']
        for i,p in enumerate(a['p']):
            points.append(dict(map=m,group=a['group'][i],x=p[0],y=p[1],z=p[2],
                legacy=a['old'][i],styled=int(a['style'][i]),support=a['total'][i],lm=a['lm'][i],
                rays=a['n'][i],before=a['cur'][i],after=cur[i]))
        sheet=Image.new('RGB',(4*192,82*((len(a['clusters'])+3)//4)),'#15181c')
        draw=ImageDraw.Draw(sheet)
        for j,i in enumerate(a['clusters']):
            x,y=j%4*192,j//4*82
            sheet.paste(Image.open(ROOT/'atlas'/m/f'{j+1}.jpg'),(x,y))
            count=int(sum(a['group']==j+1))
            draw.text((x+2,y+64),f"#{j+1}  n={count}   {a['old'][i]:.2f} / {a['cur'][i]:.3f}")
            groups.append(dict(**points[-len(a['p'])+i],samples=count,score=a['score'][i],
                               sp=int(j+1 in [v[0] for v in VIEWS.get(m,[])])))
        sheet.save(OUT/'atlas'/f'{m}.jpg',quality=92)
        atlas.append(f'<h2>{m} · {len(a["clusters"])}</h2><img loading="lazy" src="atlas/{m}.jpg">')
        if m not in VIEWS:continue
        first,b=sp(m,'before')
        second,c=sp(m,label)
        assert b.keys()==c.keys()
        html.append(f'<h2 id="{m}">{m} · +{len(added)} / изменено {len(edited)}</h2>')
        for p in b:
            u,v=b[p],c[p]
            assert u['legacy']==v['legacy']
            probes.append(dict(map=m,x=p[0],y=p[1],z=p[2],legacy=u['legacy'],before=u['L2'],
                after=v['L2'],was=u['status'],status=v['status'],weight=v['weight']))
        for j,((cam,u),(cam2,v)) in enumerate(zip(first,second,strict=True)):
            assert cam==cam2,(m,j,cam,cam2)
            data=np.hstack([u,v,np.minimum(abs(u-v)*4,255)])
            path=f'frames/{m}-{j}.jpg'
            Image.fromarray(data.astype('u1')).save(OUT/path,quality=94,subsampling=0)
            html.append(f'<p>#{VIEWS[m][j//2][0]} · {cam}</p><img loading="lazy" src="{path}">')
    html.extend(['<h1>Панорамы BSP</h1><p>Номер группы, число позиций, старая сетка / исходный расчёт LightScene</p>',*atlas])
    remaining=[g for g in groups if np.log2((g['legacy']+.005)/(g['after']+.005))>1.35]
    remaining.sort(key=lambda g:(-int(g['samples']>=2),-g['score']))
    table('remaining.csv',remaining)
    html.insert(3,f'<p><a href="remaining.csv">Дальнейший просмотр · {len(remaining)} групп</a></p>')
    (OUT/'index.html').write_text('\n'.join(html),encoding='utf-8')
    (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2))
    for name,rows in [('points',points),('groups',groups),('probes',probes),('changes',changes)]:
        table(name+'.csv',rows)
    if (DOCS/'ROOMS.md').exists():shutil.copyfile(DOCS/'ROOMS.md',OUT/'ROOMS.md')
    print(len(points),len(groups),len(probes),len(changes),sum(v['sources'] for v in manifest.values()))


if __name__=='__main__':
    main()
