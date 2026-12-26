"""Trace long and split emitters on fixed lines to distinguish quadrature from the art change."""
import json,csv
import numpy as np
from .rooms11_views import OUT,BASE,bg
from .rect_quadrature_audit import metrics,ri

def run():
    files=bg.bsp.archive_view()
    rows=[]
    for m,keys in {'taspir2':['panel-8160-0','panel-8161-0','panel-8149-0','panel-8150-0'],
                   'vjun1':['panel-11771-0','panel-11776-0'],'t3_byss':['fixture-5581']}.items():
        g=bg.Geometry(bg.bsp.Bsp(m,files),np.ones((32,3)))
        old,new=[json.loads((d/'maps'/(m+'.lightscene.json')).read_bytes())['sources'] for d in (BASE,OUT/'after')]
        for key in keys:
            source=next(s for s in old if s['id']==key)
            e=source['emitter']
            # Synthetic test of light in front of the diffuser, not a playable trajectory.
            span=np.linspace(-.49,.49,49)*e['size'][0]
            p=e['center']+span[:,None]*e['right']+np.array(e['direction'])*dict(taspir2=64,vjun1=32,t3_byss=204)[m]
            cols={}
            for variant,objects in [('old',[source]),('new',[s for s in new if s['id']==key or s['id'].startswith(key+'-r11')])]:
                for n in (2,64,128):
                    cols[variant+str(n)]=sum(metrics(ri.integrate(g,s,p,n))[:,0] for s in objects)
                a,b,c=[cols[variant+str(n)] for n in (2,64,128)]
                print(m,key,variant,*np.round([np.mean(c),max(c),np.mean(abs(a-c)),max(abs(b-c))],6),flush=True)
            rows.extend(dict(map=m,id=key,x=x,y=y,z=z,**{k:v[i] for k,v in cols.items()}) for i,(x,y,z) in enumerate(p))
    with (OUT/'focus.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)

def plot():
    from PIL import Image,ImageDraw,ImageFont
    with (OUT/'focus.csv').open() as f:
        rows=[r for r in csv.DictReader(f) if r['id']=='panel-8160-0']
    im=Image.new('RGB',(1120,460),'#111923')
    pen=ImageDraw.Draw(im)
    def label(x,y,t,size=17,color='#d4e3ef'):
        pen.text((x,y),t,font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',size),fill=color)
    label(34,20,'Taspir 2   /   Освещённость вдоль полосы в шахте',26)
    label(34,63,'49 точек в 64 единицах от светильника. Прямой вклад одной полосы, линейная DC.',18)
    for j,(v,title) in enumerate([('old','Rooms10  ·  одна полоса'),('new','Rooms11  ·  шесть секций')]):
        x=85+544*j
        label(x,112,title,20)
        for k in range(6):
            y=370-42*k
            pen.line((x,y,x+440,y),fill='#2c3f52')
            label(x-55,y-9,('%.2f'%(k/50)).replace('.',','),15)
        for n,c in [('2','#ffa562'),('128','#59dfd2')]:
            pen.line([(x+440*i/48,370-float(r[v+n])*2100) for i,r in enumerate(rows)],fill=c,width=3)
    label(85,408,'2 × 2 отсчёта на источник',18,'#ffa562')
    label(629,408,'128 × 128 отсчётов на источник',18,'#59dfd2')
    im.save(OUT/'shaft.png')

if __name__=='__main__':
    run()
    plot()
