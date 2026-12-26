"""Compare matched physical sites across BSPs, separately from stock-grid screenshots."""
import json,sys,hashlib,csv
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from .rooms14_views import OUT,BASE,MAPS
from .rooms9_receivers import ball
from .adaptive_grid import Y

def dc(sh):return sh[...,0,:]@Y*.2820947918e-4

def compare():
    data=[np.load(OUT/(m+'.npz')) for m in MAPS]
    lookups=[{tuple(p):i for i,p in enumerate(a['p'][:-int(a['extra'])]) if p[0]<-750} for a in data]
    shared=sorted(set.intersection(*map(set,lookups)))
    stats={}
    for variant in ('before','after'):
        sh=np.stack([a[variant][[q[k] for k in shared]] for a,q in zip(data,lookups)])
        x=dc(sh)
        spread=np.ptp(x,0)
        rel=spread/np.maximum(x.mean(0),1e-8)
        stats[variant]=dict(common=len(shared),spread=np.percentile(spread,[50,95,100]).tolist(),
                           relative=np.percentile(rel,[50,95,100]).tolist(),worst=shared[rel.argmax()],
                           maxCoefficientSpreadScaled=float(np.ptp(sh,0).max()*1e-4))
        with (OUT/(variant+'-common.csv')).open('w',newline='') as f:
            w=csv.writer(f)
            w.writerow(['x','y','z',*MAPS,'relative'])
            for p,vals,r in zip(shared,x.T,rel):w.writerow([*p,*vals,r])
    for a in data:
        private=a['p'][:,0]>-750
        assert np.array_equal(a['before'][private],a['after'][private])
    (OUT/'consistency.json').write_text(json.dumps(stats,indent=2))
    print(stats)
    sheet=Image.new('RGB',(1060,435),(21,26,34))
    pen=ImageDraw.Draw(sheet)
    font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',16)
    bold=ImageFont.truetype('C:/Windows/Fonts/arialbd.ttf',18)
    pen.text((18,12),'Академия   /   Свет на объектах при одной экспозиции',font=bold,fill='#ffffff')
    pen.text((18,41),'В каждой паре слева rooms13, справа rooms14. Трассировка в academy2 с одним переотражением. Внизу средняя яркость DC.',font=font,fill='#b9c9dd')
    a=data[1]
    for i,(title,target) in enumerate([('Проём наверху',[-1197,-1581,2136]),('Галерея',[-941,-1325,1464]),
                                        ('Помост',[-1408,-1432,768]),('Проход',[-1389,-365,704]),
                                        ('У входа',[-1389,19,704]),('Ряды учеников',[-1389,-621,704])]):
        j=np.linalg.norm(a['p']-target,axis=1).argmin()
        x,y=12+(i%3)*348,76+(i//3)*178
        pen.text((x,y),title,font=bold,fill='#87d4cf')
        for k in ('before','after'):
            s=a[k][j]
            sheet.paste(ball(s),(x,y+21))
            pen.text((x+34,y+148),f'{dc(s):.4f}',font=font,fill='white')
            x+=128
    sheet.save(OUT/'receivers.png')

def game():
    sheet=Image.new('RGB',(960,6*200),(21,26,34))
    pen=ImageDraw.Draw(sheet)
    for label,base in [('survey',BASE),('final',OUT/'after')]:
        log=(OUT/label/'console.txt').read_text(errors='replace')
        for j,m in enumerate(MAPS):
            raw=(base/'maps'/(m+'.lightscene.json')).read_bytes()
            assert 'bsp='+json.loads(raw)['bspSha256'] in log and 'scene='+hashlib.sha256(raw).hexdigest() in log
            for i in range(8):
                pic=Image.open(OUT/label/'home/RoomsNine/screenshots'/(m+'-'+str(i)+'.tga')).convert('RGB')
                if i==0:print(label,m,np.array(pic)[110:170,318:322].mean((0,1)).round(1))
                if label=='final' and i in (0,1,5):
                    x,y=(0,1,5).index(i)*320,200*j
                    pen.text((x+4,y+2),m+'   /   '+['entry','dais','north wall'][x//320])
                    sheet.paste(pic.resize((320,180)),(x,y+20))
    sheet.save(OUT/'sp-compare.jpg',quality=94)

if __name__=='__main__':
    compare()
    if 'game' in sys.argv:game()
