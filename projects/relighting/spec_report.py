"""Stage 1 report for the fixed camera captures. No game invocation."""
from pathlib import Path
import csv
import json
import numpy as np
from PIL import Image, ImageDraw
from .spec_capture import ROOT, MAPS

OUT = ROOT/'spec-review'


def read(mode,key):
    path = OUT/mode/'home/OpenJK/screenshots'/(key+'.tga')
    with Image.open(path) as img:
        return np.array(img.convert('RGB'),dtype=np.int16)


def write(name,rows):
    with (OUT/name).open('w',newline='') as f:
        w=csv.DictWriter(f,list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def metrics(key):
    def delta(a,b,suffix=''):
        return read(a,key+suffix)-read(b,key+suffix)
    scene=delta('scene','empty')
    control=delta('scene','repeat')
    diffuse=delta('debug','emptydebug','-c1')
    peak=np.abs(scene).max(2)
    spec=delta('debug','emptydebug')
    legacy=delta('scene','nodeluxe')
    row=dict(view=key,stable=not control.any(),aa=np.abs(control).mean(),
             local=np.abs(scene).mean(),auto=np.abs(delta('auto','empty')).mean(),
             localVsAuto=np.abs(delta('scene','auto')).mean(),
             spec=np.abs(spec).mean(),diffuse=np.abs(diffuse).mean(),
             pix8=np.mean(peak>=8),deluxe=np.abs(legacy).mean())
    for name,other in [('deluxe','emptydeluxe'),('ssr','emptyssr')]:
        if not (OUT/other/'home/OpenJK/screenshots'/(key+'.tga')).exists():
            continue
        # Screen coincidence, not proof of identical emitter energy.
        extra=delta('empty',other) if name=='deluxe' else delta(other,'empty')
        overlay=(scene.max(2)>=8)&(extra.max(2)>=8)
        row[name+'Common']=int(overlay.sum())
        row[name+'Local']=int((scene.max(2)>=8).sum())
        row[name+'Other']=int((extra.max(2)>=8).sum())
        row[name+'Interaction']=np.abs(scene-delta('nodeluxe' if name=='deluxe' else 'ssr',other)).mean()
    return row


def table():
    rows=[]
    for p in sorted((OUT/'scene/home/OpenJK/screenshots').glob('*.tga')):
        rows.append(metrics(p.stem))
    good=[r for r in rows if r['stable'] and r['diffuse']<.01 and not r['view'].endswith('-1')]
    for r in rows:
        r['included']=r in good
        r['deluxeControl']=r['included'] and not r['view'].startswith('hoth3-')
    keys=dict.fromkeys(k for r in rows for k in r)
    write('views.csv',[{k:r.get(k,'') for k in keys} for r in rows])
    for m in MAPS+['all']:
        a=[r for r in good if m=='all' or r['view'].startswith(m+'-')]
        print(m,len(a),{k:round(float(np.mean([r[k] for r in a])),5)
              for k in ['local','auto','spec','diffuse','pix8','deluxe']})
    for name in ['deluxe','ssr']:
        a=[r for r in good if name+'Common' in r and (name!='deluxe' or r['deluxeControl'])]
        if a:
            print(name,len(a),[sum(r[name+k] for r in a) for k in ['Common','Local','Other']],
                  'interaction',round(float(np.mean([r[name+'Interaction'] for r in a])),4))
    print('stable diffuse exact',sum(r['diffuse']==0 for r in good))


def sheet(filename,keys,columns):
    w,h=336,189
    img=Image.new('RGB',(len(columns)*w,(h+24)*len(keys)),'#131820')
    draw=ImageDraw.Draw(img)
    for i,k in enumerate(keys):
        for j,(caption,m,n,scale) in enumerate(columns):
            a=read(m,k)
            if n:
                a=np.abs(a-read(n,k))
            a=Image.fromarray(np.clip(a*scale,0,255).astype('uint8'))
            x,y=j*w,i*(h+24)
            draw.text((x+6,y+5),k+'   '+caption,fill='white')
            img.paste(a.resize((w,h),Image.Resampling.LANCZOS),(x,y+24))
    img.save(OUT/(filename+'.png'))


def reference():
    rows=[]
    for p in sorted((OUT/'reference').glob('*.json')):
        a=json.loads(p.read_bytes())
        b=json.loads((OUT/'retry'/p.name).read_bytes())
        assert {x['cell'] for x in b}=={x['cell'] for x in a if x['sky']==x['local']==0 and x['legacy']>0}
        rows.append(dict(map=p.stem,n=len(a),zero32=len(b),
            stillZero256=sum(x['local']==x['sky']==0 for x in b),
            legacy=np.median([x['legacy'] for x in a]),local=np.median([x['local'] for x in a]),
            total=np.median([x['local']+x['sky'] for x in a])))
    write('reference.csv',rows)


def shapes(first,second,filename):
    rows=[]
    for p in sorted((OUT/first/'home/OpenJK/screenshots').glob('*.tga')):
        if p.stem.endswith('-c1'):
            continue
        a,b=read(first,p.stem),read(second,p.stem)
        d=np.abs(a-b)
        diffuse=np.abs(read(first,p.stem+'-c1')-read(second,p.stem+'-c1'))
        rows.append(dict(view=p.stem,diffuse=diffuse.mean(),spec=d.mean(),pix8=(d.max(2)>=8).mean(),
                         peak=d.max(),change=(a-b).mean()))
    if rows:
        write(filename,rows)


if __name__=='__main__':
    table()
    reference()
    shapes('trial-settled','shapedebug-settled','trial.csv')
    shapes('debug-actor','emptydebug-actor','actor.csv')
    sheet('actor',['t2_rogue-45-c1','t2_rogue-45','vjun3-122-c1','vjun3-122'],
          [('Base x2','emptydebug-actor',None,2),('LightScene x2','debug-actor',None,2)])
    sheet('shapes',['t1_surprise-68','vjun2-15','kor2-99'],
          [('Base x3','shapedebug-settled',None,3),('Trial x3','trial-settled',None,3),
           ('|Delta| x8','trial-settled','shapedebug-settled',8)])
    sheet('window',['t2_rogue-23','t2_rogue-45','t2_rogue-55'],
          [('Auto','auto',None,1),('LightScene','scene',None,1),('With windows','window',None,1)])
    sheet('compare',['hoth3-122','vjun3-122','taspir1-23','t2_rogue-45','t2_rogue-23'],
          [('Auto','auto',None,1),('LightScene','scene',None,1),
           ('|LightScene - empty| x4','scene','empty',4)])
    sheet('passes',['hoth3-122','vjun3-122','taspir1-23','t2_rogue-45'],
          [('Base spec x3','emptydebug',None,3),('With local spec x3','debug',None,3),
           ('|Spec delta| x6','debug','emptydebug',6)])
