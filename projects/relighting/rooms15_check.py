"""Reuse the frozen SH8 receivers only where the starting scenes are identical."""
import sys,json,hashlib
from unittest.mock import patch
from .rooms15_views import BASE,OUT,TARGETS,SH
from . import rooms9_check as check,rooms9_compare as sheets

SELECT={'yavin1b':[0,2,5],'t2_trip':[2,5,7],'t1_inter':[0,1,3],'kor2':[0,2,5]}

def verify():
    import csv,numpy as np
    from PIL import Image,ImageDraw,ImageFont
    from .rooms9_receivers import ball,bg
    from .adaptive_grid import Y
    files=bg.bsp.archive_view()
    image=Image.new('RGB',(997,774),(21,26,34))
    pen=ImageDraw.Draw(image)
    font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',16)
    bold=ImageFont.truetype('C:/Windows/Fonts/arialbd.ttf',18)
    pen.text((15,10),'Свет на объектах    /    В каждой паре слева rooms14, справа rooms15. Одна экспозиция.',font=bold)
    for j,title in enumerate(('Максимальное снижение','Вблизи источника','Тёмная граница')):
        pen.text((130+290*j,47),title,font=bold,fill='#87d4cf')
    results=[]
    anchors=[[1296,1084,166],[-18240,-5632,1720],[-64,-680,120],[12896,928,-3010]]
    for row,m in enumerate(TARGETS):
        a=np.load(OUT/(m+'.npz'))
        p,b,c,idx=(a[k] for k in ('p','before','after','fieldIndex'))
        lost=(b>=.01)&(c<.01)
        nearest=np.linalg.norm(p-anchors[row],axis=1).argmin()
        main=[np.argmax(b-c),nearest,np.argmax(np.where(lost if lost.any() else c<.01,b-c,-1))]
        sample=np.unique(np.r_[main,np.flatnonzero(lost),np.argsort(abs(c-b))[-40:],np.linspace(0,len(p)-1,64,dtype=int)])
        rho=np.fromfile(SH/'interiors/layers/maps'/m/'lighting/grid.rho','<f4').reshape(32,3).astype(float)
        g=bg.Geometry(bg.bsp.Bsp(m,files),rho)
        y=75+row*173
        pen.text((14,y+56),m,font=bold)
        for k,(folder,ref) in enumerate(((BASE,b),(OUT/'after',c))):
            doc=bg.load_scene((folder/'maps'/(m+'.lightscene.json')).read_bytes())
            sh=bg.bake(g,doc,{},p[sample])
            dc=(sh[:,0]@Y)*.2820947918e-4
            np.testing.assert_allclose(dc,ref[sample],atol=1e-7,rtol=1e-7)
            for col,i in enumerate(main):
                x=130+290*col+130*k
                image.paste(ball(sh[np.searchsorted(sample,i)]),(x,y))
                pen.text((x+39,y+129),'%.4f'%ref[i],font=font,fill='#cddddf')
        for i in sample:
            results.append(dict(map=m,fieldIndex=idx[i],x=p[i,0],y=p[i,1],z=p[i,2],before=b[i],after=c[i],crossed=int(lost[i])))
        print(m,len(sample),sum(lost),flush=True)
    image.save(OUT/'receivers.png')
    with (OUT/'receivers.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=results[0].keys())
        w.writeheader()
        w.writerows(results)

if __name__=='__main__':
    if 'verify' in sys.argv:
        verify()
    elif 'dense' in sys.argv:
        from .rooms9_dense import run
        run(OUT,BASE,list(TARGETS),gains=True)
    elif 'game' in sys.argv:
        profiles={'t1_inter':'threshold'}
        for m in TARGETS:
            for label,folder in [('survey',BASE),(profiles.get(m,'final'),OUT/'after')]:
                data=(folder/'maps'/(m+'.lightscene.json')).read_bytes()
                log=(OUT/label/'home/RoomsNine/qconsole.log').read_text(errors='replace')
                assert 'bsp='+json.loads(data)['bspSha256'] in log
                assert 'scene='+hashlib.sha256(data).hexdigest() in log and 'STAGE07_DONE' in log
        with patch.multiple(sheets,OUT=OUT,TARGETS=TARGETS,SELECT=SELECT):
            sheets.compare(14,profiles)
        from PIL import Image
        with Image.open(OUT/'sp-compare.jpg') as image:
            cropped=image.crop((0,0,image.width,406*len(TARGETS)))
        cropped.save(OUT/'sp-compare.jpg',quality=96)
    else:
        with patch.multiple(check,BASE=SH/'input',OUT=OUT,TARGETS=TARGETS):
            for m in sys.argv[1:] or TARGETS:
                name='maps/'+m+'.lightscene.json'
                assert (BASE/name).read_bytes()==(SH/'input'/name).read_bytes()
                check.measure(m)
