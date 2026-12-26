"""Fresh full scene traces, including reflected diffuse, at changed receivers and dark margins."""
import csv,json
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from .rooms9_views import bg,OUT,BASE,TARGETS
from .adaptive_grid import metrics

def ball(sh):
    y,x=np.mgrid[-64:64,-64:64]
    x,y=(x+.5)/59.,(y+.5)/59.
    keep=x*x+y*y<=1
    normals=np.column_stack([np.sqrt(np.maximum(0,1-x[keep]**2-y[keep]**2)),-x[keep],-y[keep]])
    color=np.maximum(0,bg.basis(normals)@sh[:9])*1.e-4
    image=np.full((128,128,3),[21,26,34],dtype='uint8')
    image[keep]=np.rint(255*(color/(color+.2))**(1/2.2)).astype('uint8')
    return Image.fromarray(image)

def verify(OUT=OUT,BASE=BASE,TARGETS=TARGETS,lamps=None,version=9):
    sheet=Image.new('RGB',(1096,898),(21,26,34))
    pen=ImageDraw.Draw(sheet)
    font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',16)
    bold=ImageFont.truetype('C:/Windows/Fonts/arialbd.ttf',18)
    pen.text((18,12),f'ROOMS {version}     /     Диффузное освещение объектов',font=bold,fill='#e3eefb')
    pen.text((18,42),f'В каждой паре слева rooms{version-1}, справа rooms{version}. Одинаковая экспозиция, без автоэкспозиции. Под шарами — яркость DC.',font=font,fill='#b9c9dd')
    for j,title in enumerate(('Наибольшее снижение','Контроль у лампы','Тёмная граница')):
        pen.text((176+304*j,78),title,font=bold,fill='#87d4cf')
    results=[]
    files=bg.bsp.archive_view()
    lamps=lamps or ['lift-2953','fixture-9334','fixture-7554','model-378-0','rail-6977']
    for i,m in enumerate(TARGETS):
        a=np.load(OUT/(m+'.npz'))
        p,b,g,idx=(a[k] for k in ('p','before','after','fieldIndex'))
        cases=list(csv.DictReader((BASE.parent/'field/causes.csv').open()))
        key=lamps[i]
        target=int(next(r['index'] for r in cases if r['map']==m and r['lamp']==key))
        j=int(np.flatnonzero(idx==target)[0])
        lost=(b>=.01)&(g<.01)
        main=[int(np.argmax(b-g)),j,int(np.argmax(np.where(lost if lost.any() else (g<.01),b-g,-1)))]
        sample=np.unique(np.r_[main,np.flatnonzero(lost),np.argsort(abs(g-b))[-40:],np.linspace(0,len(p)-1,64,dtype=int)])
        rho=np.fromfile(BASE.parent/'interiors/layers/maps'/m/'lighting/grid.rho','<f4').reshape(32,3).astype(float)
        geom=bg.Geometry(bg.bsp.Bsp(m,files),rho)
        y=106+i*157
        pen.text((18,y+45),m,font=bold)
        pen.text((18,y+73),key,font=font,fill='#b9c9dd')
        for k,(folder,expected) in enumerate([(BASE,b),(OUT/'after',g)]):
            doc=bg.load_scene((folder/'maps'/(m+'.lightscene.json')).read_bytes())
            row=json.loads((OUT/'after/manifest.json').read_bytes())[m]
            if row.get('tubeTransport'):
                from .tube_surface import configure
                configure(geom,doc,row['tubeTransport'])
            sh=bg.bake(geom,doc,{},p[sample])
            dc=metrics(sh[:,:9].reshape(-1,27))[:,0]
            np.testing.assert_allclose(dc,expected[sample],atol=1e-7,rtol=1e-7)
            for col,point in enumerate(main):
                x=176+304*col+134*k
                sheet.paste(ball(sh[np.searchsorted(sample,point)]),(x,y))
                pen.text((x+39,y+128),'%.4f'%expected[point],font=font,fill='#cddddf')
        for point in sample:
            results.append(dict(map=m,fieldIndex=idx[point],x=p[point,0],y=p[point,1],z=p[point,2],
                                before=b[point],after=g[point],crossed=int(lost[point]),panel=main.index(point)+1 if point in main else ''))
        print(m,len(sample),sum(lost),flush=True)
    sheet.save(OUT/'receivers.png')
    with (OUT/'receivers.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=results[0].keys())
        w.writeheader()
        w.writerows(results)

if __name__=='__main__':verify()
