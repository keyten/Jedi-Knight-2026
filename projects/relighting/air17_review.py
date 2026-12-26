"""Contact sheets and comparison index for the isolated AIR17 SP replay."""
from pathlib import Path
import csv,json,re,zipfile,hashlib
from PIL import Image,ImageChops,ImageStat,ImageDraw
b=Path('build/air17')
pack=b/'air-27z-v16.pk3'
views=json.loads((b/'views.json').read_bytes())
docs={}
with zipfile.ZipFile(pack) as z,zipfile.ZipFile('build/air16/air-27z-v15.pk3') as old:
    assert z.testzip() is None
    for n in z.namelist():
        if n.startswith('lighting/fixture-beams/'):
            docs[Path(n).stem]=json.loads(z.read(n))['fixtures']
        else:
            assert n.startswith('lighting/atmosphere/') and z.read(n)==old.read(n)
    assert set(old.namelist())<=set(z.namelist())
runs={}
for run in [b/'final',*sorted(b.glob('recheck-*'))]:
    mfile=run/'manifest.json'
    if not mfile.exists():continue
    manifest=json.loads(mfile.read_bytes())
    assert 'improv_30_content' not in str(manifest).lower() and manifest['SW_HIDE']==0 and manifest['CREATE_NO_WINDOW']
    cmd=manifest['command']
    assert Path(cmd[0]).name.lower()=='openjk_sp.x86_64.exe'
    for key,v in [('r_hiddenWindow','1'),('r_offscreenPresent','1'),('r_fullscreen','0')]:assert cmd[cmd.index(key)+1]==v
    home=run/'home/base'
    with zipfile.ZipFile(pack) as release,zipfile.ZipFile(home/'air17.pk3') as mounted:
        same={n for n in release.namelist() if release.read(n)==mounted.read(n)}
        assert all(n in same for n in release.namelist() if 'atmosphere/' in n)
    if not (home/'qconsole.log').exists():continue
    log=(home/'qconsole.log').read_text(errors='ignore')
    for m,s in re.findall(r'Server: (\w+)(.*?)(?=Server: |\Z)',log,re.S):
        if m in views and f'FOG27_READY {m}' in s and (m not in docs or f'lighting/fixture-beams/{m}.json' in same):runs[m]=(home,s)
page=['''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>AIR17 · Свет в воздухе</title>
<style>body{background:#12161c;color:#edf2fc;font:16px system-ui;margin:3% auto;width:94%;max-width:1640px}a{color:#95d5ff}nav{display:flex;flex-wrap:wrap;gap:12px}h2{color:#ffca89}article{display:grid;grid-template-columns:1fr 1fr;gap:6px}img{width:100%}small{color:#afc6db}summary{cursor:pointer}header{display:grid;grid-template-columns:1fr 1fr;background:#12161c;padding:12px 0;position:sticky;top:0}h2,h3{scroll-margin-top:65px}</style>
<h1>AIR17 · Свет в воздухе</h1><p>В обоих кадрах сохранены атмосфера карты, прежние формы и пыль. Справа дополнительно включены направленные лучи и ореолы. Нажмите на кадр для просмотра в исходном размере. Движение сцены может влиять на разницу. Для карт без новых форм показан один контрольный вид.</p>''']
page.append('<nav>'+' '.join(f'<a href="#{m}">{m}</a>' for m in runs)+'</nav><header><b>Без направленного света и ореола</b><b>AIR17</b></header>')
rows=[];summary=[];pairs=[];stock=[]
for m,tags in views.items():
    if m not in runs:continue
    home,s=runs[m];shots=home/'screenshots'
    loaded=re.search(r'Fixture beams lighting/fixture-beams/.*?loaded \((\d+) eligible\)',s)
    n=len(docs.get(m,[]))
    data={};seen=set();count=0;pages=[]
    for tag,v,chunk in re.findall(r'AIR5_BEAMS \w+ ([\w-]+)-([AB])\b(.*?)AIR5_END',s,re.S):
        stats=re.search(r'Fixture beam mode=.*?uploaded=(\d+).*?directional=(\d+)',chunk)
        if not stats:continue
        ids=re.findall(r'Fixture beam result (\S+) gpu=\d+ ',chunk)
        data[tag,v]=(int(stats[1]),int(stats[2]),ids)
    for tag in tags:
        files=[shots/f'{m}-{tag}-{v}.jpg' for v in ('AB' if n else 'B')]
        if not all(x.exists() and x.stat().st_size for x in files):continue
        try:imgs=[Image.open(x).convert('RGB') for x in files]
        except OSError:continue
        count+=1
        up,direc,ids=data.get((tag,'B'),(-1,-1,[]))
        seen.update(ids)
        pixels=0
        if n:
            assert data.get((tag,'A'),(0,0,[]))[1]==0
            pixels=sum(ImageChops.difference(*imgs).convert('L').histogram()[6:])
            if not tag.startswith('step'):pairs.append((m+' '+tag,imgs))
        else:stock.append((m,imgs))
        rows.append([m,tag,up,direc,pixels,' '.join(ids)])
        links=''.join(f'<a href="{x.relative_to(b).as_posix()}"><img loading="lazy" src="{x.relative_to(b).as_posix()}"></a>' for x in files)
        pages.append(f'<h3 id="{m}-{tag}">{tag}</h3><article>{links}</article>')
        if n:pages.append(f'<details><summary>Направленных форм на GPU {direc} · изменилось на 6 и более уровней яркости {pixels} пикселей</summary>{" ".join(ids)}</details>')
    page.append(f'<h2 id="{m}">{m}</h2><small>Форм в пакете {n} · ракурсов {count}</small>'+''.join(pages))
    summary.append([m,n,int(loaded[1]) if loaded else 0,count,len(tags),len(seen)])
for group,per,width in [(pairs,2,208),(stock,4,208)]:
    for i in range(0,len(group),per*6):
        batch=group[i:i+per*6]
        sheet=Image.new('RGB',(832,135*((len(batch)+per-1)//per)))
        draw=ImageDraw.Draw(sheet)
        for j,(label,images) in enumerate(batch):
            x,y=j%per*(832//per),j//per*135
            draw.text((x,y),label)
            for l,img in enumerate(images):sheet.paste(img.resize((width,117)),(x+l*width,y+17))
        sheet.save(b/('%s%d.jpg'%('pairs' if per==2 else 'controls',i//(per*6))),quality=91)
for file,header,values in [('results','map tag uploaded directional changed ids',rows),('coverage','map library loaded views planned seen',summary)]:
    with (b/(file+'.csv')).open('w',newline='') as f:
        w=csv.writer(f);w.writerow(header.split());w.writerows(values)
(b/'index.html').write_text('\n'.join(page),encoding='utf8')
print('maps, views, pairs, controls:',len(runs),len(rows),len(pairs),len(stock))
print('check:',[x for x in summary if x[1]!=x[2] or x[3]!=x[4]])
print('directions missing:',[(m,t) for m,t,u,d,_,_ in rows if m in docs and d<=0 and not t.startswith('step')])
print('sha256',hashlib.sha256(pack.read_bytes()).hexdigest())
