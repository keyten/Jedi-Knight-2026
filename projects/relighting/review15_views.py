"""Assemble previously captured hidden SP shots, verifying the actual scene in each log."""
import json,hashlib
from PIL import Image,ImageDraw
import numpy as np
from .review15_geometry import BASE,OUT,table

def main():
    data=[]
    for j,(m,row) in enumerate(sorted(json.loads((BASE/'manifest.json').read_bytes()).items())):
        if j%12==0:
            sheet=Image.new('RGB',(1024,166*((min(12,34-j)+1)//2)),(18,23,29))
        doc=json.loads((BASE/'maps'/(m+'.lightscene.json')).read_bytes())
        for i in range(15,8,-1):
            folder=BASE.parents[1]/('rooms'+str(i))
            candidates=[]
            for path in folder.glob('*/home/RoomsNine/qconsole.log'):
                log=path.read_text(errors='replace')
                if ('scene='+row['sha256'] in log and 'bsp='+doc['bspSha256'] in log and 'STAGE07_DONE' in log
                    and (path.parent/'screenshots'/(m+'-0.tga')).exists()):candidates.append(path)
            if candidates:break
        assert candidates,m
        root=candidates[0].parent
        pics=[]
        for k in range(8):
            raw=root/'screenshots'/(m+'-'+str(k)+'.tga')
            im=Image.open(raw).convert('RGB').resize((256,144))
            pics.append(im)
            data.append(dict(map=m,shot=k,file=str(raw),sha256=hashlib.sha256(raw.read_bytes()).hexdigest(),scene=row['sha256']))
        best=max(range(8),key=lambda k:pics[k].entropy())
        second=max((k for k in range(8) if k!=best),key=lambda k:pics[k].entropy()+np.mean(abs(np.array(pics[k],float)-np.array(pics[best],float)))/60)
        first,second={'t2_trip':(5,7),'yavin1b':(0,2),'kor2':(2,5),'t1_inter':(0,1)}.get(m,(best,second))
        x,y=j%2*512,j%12//2*166
        ImageDraw.Draw(sheet).text((x+4,y+3),f'{m}     /     {first}, {second}',fill='white')
        for b,k in enumerate([first,second]):sheet.paste(pics[k],(x+b*256,y+21))
        if j%12==11 or j==33:sheet.save(OUT/('campaign-'+str(j//12+1)+'.jpg'),quality=93)
    table(OUT/'frames.csv',data)
if __name__=='__main__':main()
