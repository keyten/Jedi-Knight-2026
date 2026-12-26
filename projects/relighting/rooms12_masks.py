"""Audit rejected apertures against all texels of the repeated emissive masks."""
import csv,io,json
from PIL import Image,ImageDraw,ImageFont
import numpy as np
from .rooms12 import bounds,REMOVALS
from .rooms12_views import BASE,OUT,bg

def audit():
    files=bg.bsp.archive_view()
    result=[]
    canvas=Image.new('RGB',(1064,660),'#131b24')
    draw=ImageDraw.Draw(canvas)
    def label(x,y,t,size=19,c='#dae5ed'):
        draw.text((x,y),t,font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',size),fill=c)
    label(28,18,'Светящиеся участки текстур  /  проверка удалённых источников',26)
    label(28,63,'Зелёный — поверхность с лампой. Оранжевый — соседние грани, на которые свечение не попадает.',17)
    for col,(m,control,examples) in enumerate([('t3_bounty','fixture-17769',['fixture-17709','fixture-17711']),
                                              ('hoth2','panel-5917-0',['panel-5921-0','panel-5922-0'])]):
        world=bg.bsp.Bsp(m,files)
        doc=json.loads((BASE/'maps'/(m+'.lightscene.json')).read_bytes())
        src={s['id']:s for s in doc['sources']}
        f=next(f for f in files if f.startswith(src[control]['origin']['shader']+'_glow.'))
        tex=Image.open(io.BytesIO(bg.bsp.read_member(files,f))).convert('RGB')
        a=np.asarray(tex).max(axis=2)
        width,height=tex.size
        x=28+col*522
        y=158
        label(x,112,m+'   /   '+str(len(REMOVALS[m]))+' удалено',21)
        size=(456,round(height*456/width))
        if size[1]>368:size=(368,368)
        canvas.paste(tex.resize(size), (x,y))
        for key in [control]+REMOVALS[m]:
            v=bounds(world,src[key])
            low,high=v['st'].min(0),v['st'].max(0)
            # Conservative rectangle including a one-texel margin and wrapping.
            u,t=[np.arange(int(np.floor(l*n))-1,int(np.ceil(h*n))+1)%n for l,h,n in zip(low,high,tex.size)]
            peak=int(np.max(a[np.ix_(t,u)]))
            result.append(dict(map=m,id=key,mask=f,peak=peak,removed=int(key!=control)))
            if key!=control:assert peak<20,(key,peak)
            else:assert peak>100
            if key in examples or key==control:
                c='#ff9355' if key!=control else '#47e2bd'
                for dx in (-1,0,1):
                    for dy in (-1,0,1):
                        lo=np.maximum(0,low+[dx,dy])
                        hi=np.minimum(1,high+[dx,dy])
                        if min(hi-lo)<.001:continue
                        draw.rectangle([tuple(np.array([x,y])+lo*size),tuple(np.array([x,y])+hi*size)],outline=c,width=3)
        label(x,546,control,18,'#47e2bd')
        label(x,577,'  и  '.join(examples),18,'#ff9355')
        label(x,609,'Пик удалённых граней до '+str(max(r['peak'] for r in result if r['map']==m and r['removed']))+' из 255',16)
    canvas.save(OUT/'mask-check.png')
    with (OUT/'mask-check.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=result[0]);w.writeheader();w.writerows(result)
if __name__=='__main__':audit()
