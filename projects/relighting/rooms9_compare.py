"""Fixed-exposure diffuse previews and real SP comparison sheets for rooms9."""
import json,sys
from unittest.mock import patch
from PIL import Image, ImageDraw
import numpy as np
from .rooms9_views import OUT,TARGETS,BASE
from . import rooms8_views as preview

SELECT={'t3_stamp':[0,1,2],'t2_dpred':[0,1,2],'t3_hevil':[0,2,3],
        't1_surprise':[0,2,5],'t1_rail':[1,4,5]}

def diffuse(m):
    poses=json.loads((OUT/'tour.json').read_bytes())[m]
    def camera(m,i,*args):
        x,y,z,yaw,pitch=poses[i]
        a,b=np.radians([yaw,pitch])
        forward=np.array([np.cos(a)*np.cos(b),np.sin(a)*np.cos(b),-np.sin(b)])
        return i,TARGETS[m].split()[i],np.array([x,y,z]),forward
    def load(name,folder=None):
        return json.loads(((BASE if folder is None else OUT/'after')/'maps'/(name+'.lightscene.json')).read_bytes())
    with patch.object(preview,'camera',camera),patch.object(preview,'load',load):
        image=preview.render((m,True,SELECT[m]))
    image.save(OUT/(m+'-lambert.png'))
    print(m,flush=True)

def compare(first=8,profiles=None):
    w,h=340,191
    image=Image.new('RGB',(w*3,5*(h*2+24)),(14,17,22))
    draw=ImageDraw.Draw(image)
    for row,m in enumerate(TARGETS):
        for col,i in enumerate(SELECT[m]):
            x,y=col*w,row*(h*2+24)
            draw.text((x+2,y+4),m+'    '+TARGETS[m].split()[i])
            for j,label in enumerate(['survey','final']):
                if j and profiles:label=profiles.get(m,label)
                file=OUT/label/'home/RoomsNine/screenshots'/(m+'-'+str(i)+'.tga')
                pic=Image.open(file).convert('RGB').resize((w,h),Image.Resampling.LANCZOS)
                image.paste(pic,(x,y+24+j*h))
                draw.rectangle((x,y+24+j*h,x+28,y+39+j*h),fill='#14181e')
                draw.text((x+4,y+24+j*h),'R'+str(first+j))
    image.save(OUT/'sp-compare.jpg',quality=95)

if __name__=='__main__':
    if 'game' in sys.argv:compare()
    else:
        for m in sys.argv[1:] or TARGETS:diffuse(m)
