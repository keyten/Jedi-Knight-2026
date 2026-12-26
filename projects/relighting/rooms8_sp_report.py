"""Verify each capture from game logs, export view metrics and a contact sheet."""
import csv,hashlib,re
import numpy as np
from PIL import Image,ImageDraw
from .rooms8_sp import out,root,names,peaks

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def collect(label):
    home=out/label/'home/RoomsReview'
    log=(home/'qconsole.log').read_text(errors='replace')
    maps=re.split(r'Server: (\w+)\n',log)
    records=[]
    for m,part in zip(maps[1::2],maps[2::2]):
        if m not in names or (label=='b8' and m=='kor1' and 'BSP hash mismatch' in part): continue
        match=list(re.finditer('LightScene mode=2 map='+m+r' status=ready reason=- active=yes',part))
        count=0
        for a,b in zip(match,[*match[1:],None]):
            block=part[a.start():b.start() if b else None]
            stem=re.search(r'Wrote screenshots/([\w-]+)\.tga',block)
            probe=re.search(r'Grid probe \((.*?)\).*?L2=(\S+).*?support=(\S+).*?status=(\S+)',block)
            if not (stem or probe): continue
            key=stem[1] if stem else ''
            scene=re.search(r' scene=([0-9a-f]{64})',block)[1]
            variant='rooms8' if scene==sha(root/'rooms8/maps'/(m+'.lightscene.json')) else 'rooms7'
            assert scene==sha(root/variant/'maps'/(m+'.lightscene.json'))
            grid=re.search(r'valid=(\d+) .*?characters=(\d+)',block)
            assert grid and int(grid[1])>0,(label,m)
            assert (out/variant/'maps'/m/'lighting/grid.bin').stat().st_size==int(grid[1])*112
            fog=re.search(r'LightScene fog local=(\S+)',block)[1]
            dropped=sum(map(int,re.findall(r'Local \w+ total=.*? dropped=(\d+)',block)))
            r=dict(run=label,map=m,scene=variant,shot=key,hash=scene,nodes=grid[1],characters=grid[2],fog=fog,
                   dropped=dropped,probe=probe[1] if probe else '',L2=probe[2] if probe else '',
                   support=probe[3] if probe else '',status=probe[4] if probe else '',median='',white='',black='')
            if stem:
                count+=1
                rgb=np.asarray(Image.open(home/'screenshots'/(key+'.tga')).convert('RGB'))
                r.update(median=np.median(rgb@np.array([.2126,.7152,.0722])).round(1),
                         white=round((rgb.min(2)>=250).mean()*100,2),black=round((rgb.max(2)<=5).mean()*100,2))
            records.append(r)
        if 'STAGE07_DONE' in log:
            assert count>0 and any(r['scene']=='rooms8' and r['shot'] and r['map']==m for r in records),m
    return records

def sheets(rows,stem,cols=4):
    w,h=288,162
    for i in range(0,len(rows),6):
        chunk=rows[i:i+6]
        canvas=Image.new('RGB',(w*cols,(h+19)*len(chunk)),(20,23,30))
        draw=ImageDraw.Draw(canvas)
        for j,row in enumerate(chunk):
            for k,(label,key) in enumerate(row):
                im=Image.open(out/label/'home/RoomsReview/screenshots'/(key+'.tga'))
                x,y=k*w,j*(h+19)
                canvas.paste(im.resize((w,h)),(x,y))
                draw.text((x+3,y+h+2),label+'  '+key)
        canvas.save(out/(stem+str(i//6)+'.jpg'),quality=93)

def summary(records):
    from .rooms8_sp import poses
    result=[]
    for m in names:
        rows=[r for r in records if r['map']==m and r['scene']=='rooms8']
        shots=[r for r in rows if r['shot'] and r['fog']=='scene']
        if not shots:continue
        pos={tuple(float(format(x,'.6g')) for x in p[:3]) for p in poses(m)}
        probes={tuple(map(float,r['probe'].split())):r for r in rows if r['probe']}
        missing=pos-set(probes)
        ok=[xyz for xyz in pos if xyz in probes and probes[xyz]['status']=='accepted']
        result.append(dict(map=m,nodes=shots[0]['nodes'],shots=len(shots),accepted=len(ok),targeted=len(pos),
                           missing=len(missing),peakDrop=max(r['dropped'] for r in shots),
                           whiteMax=max(r['white'] for r in shots),hash=shots[0]['hash']))
    return result

def gallery(records):
    import io,base64
    from .rooms8_sp import order
    html=['<!doctype html><html lang="ru"><meta charset=utf-8><title>Rooms8 · SP</title>\n<style>body{background:#101318;color:#e0e4ef;font:16px system-ui;max-width:1480px;margin:auto;padding:1rem}\nsection{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(420px,100%),1fr));gap:12px}\nfigure{margin:0}img{width:100%;display:block}figcaption{padding:5px;color:#bcc5d9}a{color:#8fd9fc;text-decoration:none}\nnav{line-height:1.8}h2{border-top:1px solid #485564;padding-top:16px}</style>\n<h1>Rooms8 · Jedi Academy SP</h1>\n<p>Снимки из игры, 480 × 270. В парных сериях при f/8 сначала два кадра rooms7 для контроля движения, затем rooms8 после перезагрузки сцены и сетки. Дальше идут виды rooms8. В остальных сериях работает автоэкспозиция. Сетки рассчитаны локально, вне выборки возможен возврат к штатному свету.</p>\n<p>Белое — процент пикселей с R, G и B ≥ 250. Отсев — сумма dropped из журнала для этой камеры. Видимость отдельных отброшенных ламп по этому числу определить нельзя.</p><nav>']
    html.extend(f'<a href="#{m}">{m}</a> &nbsp; ' for m in names)
    html.append('</nav>')
    for m in names:
        run='pair8' if m in peaks else 'retry8' if m in ('kor1','t1_inter','t3_stamp') or m.startswith('academy') else 'b8'
        rows=[r for r in records if r['map']==m and r['run']==run and r['shot']]
        assert rows and all(r['fog']=='scene' for r in rows),m
        html.append(f'<h2 id="{m}">{m} · {run} &nbsp; <a href="#">↑</a></h2><section>')
        for r in rows:
            buf=io.BytesIO()
            Image.open(out/run/'home/RoomsReview/screenshots'/(r['shot']+'.tga')).convert('RGB').save(buf,'JPEG',quality=94)
            src=base64.b64encode(buf.getvalue()).decode()
            html.append(f'<figure><img loading="lazy" src="data:image/jpeg;base64,{src}"><figcaption>{r["scene"]} · {r["shot"]} · белое {r["white"]}% · отсев {r["dropped"]}</figcaption></figure>')
        html.append('</section>')
        if m in peaks:
            html.append('<details><summary>Обзор с автоэкспозицией · a8, возможен переход загрузки</summary><section>')
            for r in records:
                if r['map']!=m or not r['shot'] or r['run']!='a8': continue
                buf=io.BytesIO()
                Image.open(out/'a8/home/RoomsReview/screenshots'/(r['shot']+'.tga')).convert('RGB').save(buf,'JPEG',quality=92)
                src=base64.b64encode(buf.getvalue()).decode()
                html.append(f'<figure><img loading="lazy" src="data:image/jpeg;base64,{src}"><figcaption>{r["shot"]} · fog {r["fog"]} · белое {r["white"]}%</figcaption></figure>')
            html.append('</section></details>')
    (out/'review.html').write_text(''.join(html)+'</html>',encoding='utf-8')

def pairs(records):
    from .rooms8_sp import order
    log=(out/'pair8/home/RoomsReview/qconsole.log').read_text(errors='replace')
    result=[]
    for m in order[:len(peaks)]:
        p=[r for r in records if r['map']==m and r['run']=='pair8']
        shots={r['shot']:r for r in p}
        if m+'-new' not in shots: continue
        assert [shots[m+'-'+i]['scene'] for i in ['0','control','new']]==['rooms7','rooms7','rooms8']
        probes=[r for r in p if r['probe']]
        a,b=probes[:2]
        assert a['scene']=='rooms7' and b['scene']=='rooms8' and a['probe']==b['probe']
        section=log.split('CHECK_'+m+'-0')[1].split('CHECK_'+m+'-1')[0]
        # Match an actual ghoul2 receiver at the requested coordinate, ignoring synthetic probes.
        hits=[]
        for part in section.split('GridStart ')[1:]:
            line=part.splitlines()[0].split()
            if line[1].strip('0') and line[3:6]==a['probe'].split():
                end=re.search('GridEnd .*? (\\d)\\n',part)
                if end:hits.append(int(end[1]))
        def frame(key):
            return np.array(Image.open(out/'pair8/home/RoomsReview/screenshots'/(m+'-'+key+'.tga')).convert('RGB'),float)
        first,control,new=map(frame,['0','control','new'])
        def change(x,y):
            return round(float((np.max(abs(x-y),axis=2)>=8).mean()*100),2)
        result.append(dict(map=m,xyz=a['probe'],L2_7=a['L2'],L2_8=b['L2'],support=b['support'],
                           status=b['status'],realAccepted=sum(hits),realTraced=len(hits),
                           controlPct=change(first,control),changedPct=change(control,new)))
    return result

def write_csv(filename,records):
    with (out/filename).open('w',newline='') as f:
        w=csv.DictWriter(f,records[0].keys())
        w.writeheader()
        w.writerows(records)

if __name__=='__main__':
    import sys
    records=[r for label in sys.argv[1:] for r in collect(label)]
    write_csv('checks.csv',records)
    if 'pair8' in sys.argv:
        write_csv('pairs.csv',pairs(records))
    write_csv('maps.csv',summary(records))
    if 'retry8' in sys.argv: gallery(records)
    print(len(records),'records')
