"""Verify captures and package all 34 scenes with an updated survey queue."""
import csv
import json
import shutil
from pathlib import Path
import numpy as np
from PIL import Image
from .rooms2 import ROOT,BASE,SOURCE,VIEWS,series
from .room_review import sp,digest

OUT=ROOT/'review'
def variant(m):
    return 'fine' if m=='vjun3' else 'after'

def read(file,base):
    with (base/file).open() as h:return list(csv.DictReader(h))

def write(file,rows,out):
    with (out/file).open('w',newline='') as h:
        w=csv.DictWriter(h,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)

def main(*,ROOT=ROOT,SOURCE=SOURCE,VIEWS=VIEWS,series=series,variant=variant,
         edition='II',docs='ROOMS2.md'):
    OUT=ROOT/'review'
    for d in ('frames','maps'):(OUT/d).mkdir(exist_ok=True,parents=True)
    manifest={}
    changes=[]
    points=read('points.csv',SOURCE.parent)
    groups=read('groups.csv',SOURCE.parent)
    probes=[]
    html=['<!doctype html><meta charset="utf-8"><title>Свет помещений · II</title>',
          '<style>body{margin:30px auto;max-width:1250px;background:#14181c;color:#ecf1f5;font:16px system-ui}a{color:#a7d9ff}header{position:sticky;top:0;padding:12px 0;background:#14181c}img{width:100%}span{width:33%;display:inline-block}</style>',
          '<h1>Свет помещений · II</h1><p>Скрытый SP, фиксированная экспозиция. Мир сохраняет старые lightmaps. Разница включает анимацию, эффекты и движения камеры.</p>',
          '<p><a href="changes.csv">Правки</a> · <a href="probes.csv">SH L2</a> · <a href="quadrature.csv">Квадратура</a> · <a href="remaining.csv">Очередь</a></p>',
          ' · '.join(f'<a href="#{m}">{m}</a>' for m in VIEWS),
          '<header><span>Предыдущая сцена</span><span>Новая сцена</span><span>Разница ×4</span></header>']
    for f in sorted(SOURCE.glob('*.lightscene.json')):
        m=f.name.split('.')[0]
        final=ROOT/variant(m)/'maps'/f.name if m in VIEWS else f
        shutil.copyfile(final,OUT/'maps'/f.name)
        old={s['id']:s for s in json.loads(f.read_bytes())['sources']}
        new={s['id']:s for s in json.loads(final.read_bytes())['sources']}
        assert old.keys()<=new.keys()
        added=sorted(new.keys()-old.keys())
        edited=[k for k in old if old[k]!=new[k]]
        manifest[m]=dict(base=digest(f),sha256=digest(final),added=added,edited=edited,sources=len(new))
        for k in added+edited:
            s=new[k]
            changes.append(dict(map=m,id=k,action='added' if k in added else 'edited',
                type=s['emitter']['kind'],surface=s['origin'].get('surface'),specular=s['channels']['specular'],
                indirect=s['channels']['indirect'],fog=s['channels']['fog'],nits=s['emitter']['luminanceNits']))
    for row in points+groups:
        row['before']=row['after']
    for m in VIEWS:
        a=np.load(BASE/(m+'.npz'))
        data=np.load(ROOT/variant(m)/(m+'.npz'))
        assert data['base']==manifest[m]['base'] and data['sha']==manifest[m]['sha256']
        local=[p for p in points if p['map']==m]
        assert len(local)==len(a['p'])
        for i,row in enumerate(local):
            assert np.allclose([float(row[k]) for k in 'xyz'],a['p'][i])
            assert abs(float(row['before'])-data['before'][i])<1e-6
            row['after']=data['cur'][i]
        for row in groups:
            if row['map']!=m:continue
            j=int(row['group'])
            row['after']=data['cur'][a['clusters'][j-1]]
            if j in [p[0] for p in VIEWS[m]]:row['sp']=1
        def capture(label):
            return sp(m,label,root=ROOT,route=series,fx_fallback=m=='kor1')
        before,b=capture('before')
        after,c=capture(variant(m))
        assert b.keys()==c.keys()
        for p,u in b.items():
            v=c[p]
            assert u['legacy']==v['legacy']
            probes.append(dict(map=m,x=p[0],y=p[1],z=p[2],legacy=u['legacy'],before=u['L2'],
                               after=v['L2'],was=u['status'],status=v['status'],weight=v['weight']))
        html.append(f'<h2 id="{m}">{m}</h2>')
        if not b:html.append('<p>Сетка BSP в обоих вариантах. Движок блокирует SH L2 из-за пересечения с FX. Числа ниже получены офлайн.</p>')
        for i,((cam,x),(other,y)) in enumerate(zip(before,after,strict=True)):
            assert cam==other
            j=VIEWS[m][i//2][0]
            k=a['clusters'][j-1]
            p=tuple(a['p'][k])
            path=f'frames/{m}-{i}.jpg'
            img=np.hstack([x,y,np.minimum(255,np.abs(x-y)*4)])
            Image.fromarray(img.astype('u1')).save(OUT/path,quality=94,subsampling=0)
            note=(f"SH {float(b[p]['L2']):.3f} → {float(c[p]['L2']):.3f} · {c[p]['status']}" if b else
                  f"Расчёт {data['before'][k]:.3f} → {data['cur'][k]:.3f}")
            html.append(f'<p>#{j} · {cam} · {note}</p><img loading="lazy" src="{path}">')
    remaining=[g for g in groups if np.log2((float(g['legacy'])+.005)/(float(g['after'])+.005))>1.35]
    remaining.sort(key=lambda g:(int(g['samples'])<2,-float(g['score'])))
    for key,rows in [('points',points),('groups',groups),('changes',changes),('probes',probes),('remaining',remaining)]:
        write(key+'.csv',rows,OUT)
    write('quadrature.csv',[row for label in sorted(set(map(variant,VIEWS))) for row in
        csv.DictReader((ROOT/label/'quadrature.csv').read_text().splitlines()) if variant(row['map'])==label],OUT)
    (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2))
    (OUT/'index.html').write_text('\n'.join(html).replace('· II','· '+edition),encoding='utf-8')
    doc=Path(__file__).parent/'lightscene'/docs
    if doc.exists():shutil.copyfile(doc,OUT/doc.name)
    print(len(remaining),len(changes),len(probes),sum(x['sources'] for x in manifest.values()))

if __name__=='__main__':main()
