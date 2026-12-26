"""Pair captures only when SP actually loaded the expected map and scene."""
import hashlib,json
from PIL import Image,ImageDraw
import numpy as np
from .rooms16_views import TARGETS,OUT,BASE
from .rooms5_fx import table
SELECT={'t2_rancor':[0,3,6],'vjun2':[0,2,6],'t3_rift':[0,4,5],'t3_bounty':[0,1,3],'vjun3':[0,4,6]}
def main():
    data=[]
    canvas=Image.new('RGB',(1020,405*len(TARGETS)),(18,22,28))
    pen=ImageDraw.Draw(canvas)
    for j,(m,names) in enumerate(TARGETS.items()):
        profiles=['survey','approved' if m in ('t2_rancor','vjun2','t3_rift') else 'final']
        shots=[]
        for label,source in zip(profiles,[BASE,OUT/'after']):
            raw=(source/'maps'/(m+'.lightscene.json')).read_bytes()
            home=OUT/label/'home/RoomsNine'
            log=(home/'qconsole.log').read_text(errors='replace')
            assert 'STAGE07_DONE' in log and 'scene='+hashlib.sha256(raw).hexdigest() in log and 'bsp='+json.loads(raw)['bspSha256'] in log
            shots.append([Image.open(home/'screenshots'/(m+'-'+str(i)+'.tga')).convert('RGB') for i in range(8)])
        for i,(a,b) in enumerate(zip(*shots)):
            delta=np.abs(np.array(a,dtype=float)-np.array(b,dtype=float))
            data.append(dict(map=m,view=i,mean=delta.mean(),peak=delta.max(),above5=int(sum((delta.max(2)>5).flat))))
            if i in SELECT[m]:
                x,y=SELECT[m].index(i)*340,j*405
                pen.text((x+4,y+4),m+'   /   '+names.split()[i])
                for t,pic in enumerate([a,b]):
                    dy=y+22+t*191
                    canvas.paste(pic.resize((340,191)),(x,dy))
                    pen.rectangle((x,dy,x+31,dy+16),fill='#112030')
                    pen.text((x+4,dy+1),'R'+str(15+t))
        print(m,max(t['peak'] for t in data[-8:]),sum(t['above5'] for t in data[-8:]))
    table(OUT/'frames.csv',data)
    canvas.save(OUT/'sp-compare.jpg',quality=95)
if __name__=='__main__':main()
