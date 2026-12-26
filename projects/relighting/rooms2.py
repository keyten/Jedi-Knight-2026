"""Second interior pass on top of the complete rooms package."""
import json
import shutil
import sys
import numpy as np
from pathlib import Path

ROOT=Path('build/relighting/rooms2')
BASE=ROOT.parent/'rooms'
SOURCE=BASE/'review/maps'
VIEWS={
 'kor1':[(1,0),(2,-90),(3,90),(4,180),(5,0),(6,135),(12,0)],
 'vjun2':[(3,0),(5,180),(6,90),(9,-90),(10,-36),(12,180)],
 'vjun3':[(3,24),(6,112),(7,-90),(10,-100),(12,-90)],
 't2_rancor':[(1,170),(2,0),(3,20),(4,180),(6,123),(9,95)],
 't3_rift':[(1,65),(2,145),(7,-24),(13,90),(20,0),(35,180),(41,90)]
}

def series(m,views=VIEWS):
    a=np.load(BASE/(m+'.npz'))
    tour=[]
    points=[]
    for j,yaw in views[m]:
        i=a['clusters'][j-1]
        p=a['p'][i].tolist()
        tour.extend([[*p,yaw,-9],[*p,(yaw+144)%360,5,'actor']])
        points.extend([p]+a['p'][(a['group']==j)&(np.arange(len(a['p']))!=i)][:6].tolist())
    return tour,points

def inspect(m,w,route=series):
    from .room_scan import bg,attributes
    g=bg.Geometry(w,np.ones((32,3)))
    ids,_=attributes(w,g)
    f=json.loads((BASE/'atlas'/m/'faces.json').read_bytes())
    p=np.array(route(m)[0][::2])[:,:3]
    for z in [-1,1]:
        hit,t=g.trace(p,np.tile([0.,0.,z],(len(p),1)))
        print(m,z,*[f"{ids[h]}:{f[str(ids[h])][0].split('/')[-1]}@{round(q[2]+z*d)}"
              if h>=0 else '-' for q,h,d in zip(p,hit,t)],flush=True)

def run(root,source,views,route):
    from .room_scan import bg
    from .stage07_capture import capture
    label=sys.argv[1]
    assert label.isalnum()
    maps=sys.argv[2:] or list(views)
    tour,points={},{}
    bg.ROOT=source if label=='before' else root/label/'sources'
    files=bg.bsp.archive_view()
    dst=root/label/'maps'
    dst.mkdir(exist_ok=True,parents=True)
    for m in maps:
        tour[m],points[m]=route(m)
        if label=='before':inspect(m,bg.bsp.Bsp(m,files),route)
        if m=='kor1':
            shutil.copyfile(bg.ROOT/'kor1.lightscene.json',dst/'kor1.lightscene.json')
            continue
        bg.generate(m,files,True,pilot_points=points[m],output=dst)
    capture(label+'SP',label,maps,True,tour=tour,points=points,root=root)

if __name__=='__main__':
    run(ROOT,SOURCE,VIEWS,series)
