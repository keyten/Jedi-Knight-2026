"""Rebuild contact sheets and quantitative receipts from original SP output."""
import csv
import re
import json
from hashlib import sha256
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from fog_scale_review import ROOT, MAPS, SCALES

OUT = Path('docs/fog-scale')
ROI = {'hoth2':(175,110,286,197), 'taspir1':(40,30,137,197), 't1_rail':(151,185,264,230),
       'room0':(250,91,310,118), 'room1':(260,48,352,150)}
def sha(path):
    return sha256(path.read_bytes()).hexdigest()

def frame(label, m):
    return ROOT/label/'home/OpenJK/screenshots'/(m+'.tga')

def logs(label):
    return (ROOT/label/'home/OpenJK/qconsole.log').read_text(errors='replace')

def stats(label, m):
    text=logs(label).split('SAMPLE_'+m)[-1].split('END_'+m)[0]
    if m.startswith('room'):
        text=logs(label).split('ROOM_'+m[-1])[1]
    hdr=float(re.search(r'SceneMeter \d+ \d+ (\S+)',text)[1])
    path=frame(label,m)
    im=Image.open(path).convert('RGB')
    region=np.asarray(im.crop(ROI[m]),float)
    y=region @ [.2126,.7152,.0722]
    return im,[label,m,hdr,round(y.mean(),3),round(y.std()/y.mean(),5),sha(path),
               sha(ROOT/label/'rdsp-rend2_x86_64.dll')]

def sheet(mode):
    maps=['room0','room1'] if mode=='rooms' else list(MAPS)
    sheet=Image.new('RGB',(5*416,len(maps)*260),'#141414')
    draw=ImageDraw.Draw(sheet)
    for i,m in enumerate(maps):
        for j,k in enumerate(SCALES):
            im,row=stats(mode+str(k),m)
            sheet.paste(im,(j*416,i*260+26))
            draw.text((j*416+8,i*260+6),f'{m}    {mode}    {k}     HDR Y {row[2]:.6f}    CV {row[4]:.3f}')
            yield row
    sheet.save(OUT/(mode+'.jpg'),quality=93,subsampling=0)

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/'frames.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['case','map','HDR_Y','mean_Y8','sd_over_mean','TGA_SHA256','SP_SHA256'])
        for mode in ('manual','auto','rooms'):
            w.writerows(sheet(mode))
        for label in ('base','off','aa','finaloff','finalzero','manualNone','dry0','dry1','guard'):
            for m in MAPS:
                w.writerow(stats(label,m)[1])
        for scale in [*SCALES,None]:
            w.writerow(stats('iso'+str(scale),'hoth2')[1])
    for m in MAPS:
        for a,b in [('base','off'),('base','finaloff'),('off','manual1'),('manual0','aa'),
                    ('finalzero','manual0'),('manual0','manualNone'),('dry0','dry1')]:
            assert sha(frame(a,m))==sha(frame(b,m)),(a,b,m)
    with (OUT/'grids.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['case','map','scene','grid.json','grid.bin'])
        for d in [ROOT/(tag+str(k))/'maps' for tag in ('s','i') for k in [*SCALES,None]]+sorted(ROOT.glob('shapes/*/maps'))+sorted(ROOT.glob('rooms/*/maps')):
            for scene in sorted(d.glob('*.lightscene.json')):
                m=scene.name.split('.')[0]
                g=d/m/'lighting'
                w.writerow([d.parent.name,m,sha(scene),sha(g/'grid.json'),sha(g/'grid.bin')])
    assert sha(frame('iso0','hoth2'))==sha(frame('isoNone','hoth2'))
    for label in ('verify','packing'):
        checks=re.findall(r'(\d+) violation',logs(label))
        assert checks and set(checks)=={'0'}
    for m,status in [('taspir1','error'),('t1_rail','missing')]:
        assert re.search('map='+m+' status='+status+'.*active=no',logs('broken'))
    patch={}
    for m,k in zip(MAPS,[.05,.05,.3]):
        def scene(tag):
            return json.loads((ROOT/tag/'maps'/(m+'.lightscene.json')).read_bytes())
        trial=scene('sNone')
        patch[m]={}
        for source,edited in zip(trial['sources'],scene('s'+str(k))['sources']):
            if 'fogScale' in edited:
                source['channels']['fog']=True
                source['fogScale']=k
                patch[m][source['id']]={'channels':{'fog':True},'fogScale':k}
        assert trial==scene('s'+str(k))
    assert list(map(len,patch.values()))==[2,41,11]
    (OUT/'recommendations.json').write_text(json.dumps(patch,indent=2)+'\n')
    with (OUT/'packing.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['case','source','k','Y','normalized','history_changes'])
        for case in ('packing','temporal'):
            readings={}
            for block in logs(case).split('READ_')[1:]:
                kind,k=re.fullmatch(r'([a-z]+)([0-9.]+)',block.splitlines()[0]).groups()
                y=float(re.search(r'SceneMeter \d+ \d+ (\S+)',block)[1])
                history=int(re.search(r'history key changes=(\d+)',block)[1])
                readings.setdefault(kind,{})[float(k)]=(y,history)
            for kind,values in readings.items():
                for k,(y,h) in values.items():
                    ratio=(y-values[0][0])/(values[1][0]-values[0][0])
                    assert abs(ratio-k)<.001
                    w.writerow([case,kind,k,y,round(ratio,6),h])
    perf=[]
    for label in ('cpu0','cpu1'):
        for m in MAPS:
            text=logs(label).split('SAMPLE_'+m)[1].split('END_'+m)[0]
            assert 'SceneMeter ' not in text and 'GridLegacy ' not in text
            times=list(map(float,re.findall(r'CPU build: ([\d.]+) ms',text)))
            assert len(times)==32
            perf.extend((label,m,i,ms) for i,ms in enumerate(times))
            print(label,m,len(times),np.percentile(times,[50,95]))
    with (OUT/'cpu.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['case','map','sample','build_ms'])
        w.writerows(perf)

if __name__=='__main__':
    main()
