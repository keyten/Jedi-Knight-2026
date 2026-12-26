"""Additional surface-led inspection cameras and receiver probes."""
import json
import sys

from .deep_scan import ROOT, SOURCE, STAGE
from .stage07_capture import capture

TARGETS={
    't3_stamp':[6679,2956,2963,2895,2902,2928,2931,2939,2944,2950,2960,2967,2904],
    't2_wedge':[60,64,70,78,82,88],
    't3_hevil':[919,924,929,954,974,477],
    'vjun3':[567,569,570,571,572,375],
    'hoth3':[10480,11142,11176,11178,11179,11190],
    't2_rancor':[11429,11455,11517,11562,11609],
    'taspir2':[171,8312],
    'yavin1b':[889],
}


def plan(m, files):
    import numpy as np
    from . import bake_grid as bg
    rows={r['i']:r for r in json.loads((ROOT/(m+'.json')).read_bytes())}
    g=bg.Geometry(bg.bsp.Bsp(m,files),np.full((32,3),.25))
    views=json.loads((STAGE.parent/m/'survey/index.json').read_bytes())['views']
    eyes=np.unique([v['pose'][:3] for v in views],axis=0).astype(float)
    result=[]
    for i in TARGETS[m]:
        r=rows[i]
        c,n=np.array(r['c']),np.array(r['n'])
        d=eyes-c
        length=np.linalg.norm(d,axis=1)
        _,t=g.trace(eyes,bg.unit(-d))
        score=np.abs(length-230)+np.maximum(0,abs(d[:,2])-150)
        score+=np.where(t<length-20,1200+length-np.minimum(length,t),0)
        score+=np.where((d@n<0)&(np.linalg.norm(n)>.8),600,0)
        j=score.argmin()
        eye=eyes[j]
        if score[j]>600 and np.linalg.norm(n)>.8:
            # Try unobstructed space on the emitting side.
            direction=bg.unit(n)
            _,dist=g.trace((c+direction*3)[None],direction[None])
            eye=c+direction*min(210,.65*dist[0]+3)
        x,y,z=c-eye
        yaw=np.degrees(np.arctan2(y,x))
        pitch=-np.degrees(np.arctan2(z,np.hypot(x,y)))
        result.append([*eye,round(yaw,2),round(np.clip(pitch+8,-80,80),2)])
    return result


def setup(maps):
    from . import bake_grid as bg
    files=bg.bsp.archive_view()
    for m in maps:
        views=plan(m,files)
        (ROOT/(m+'.views')).write_text(json.dumps(views))
        print(m,len(views),flush=True)


def series(maps):
    tour={m:json.loads((ROOT/(m+'.views')).read_bytes()) for m in maps}
    points={m:[v[:3] for v in tour[m]] for m in maps}
    if 'yavin1b' in maps:
        from .stage07_grid import poses
        points['yavin1b'] += [v[:3] for v in poses('yavin1b')]
    if 't2_wedge' in maps:
        points['t2_wedge'] += [[-736,360,z] for z in (40,128,192,256)]
    if 't3_stamp' in maps:
        points['t3_stamp'] += [[-7780,416,140],[-7480,416,140],[-7632,320,140],
                               [-7152,248,490],[1712,-3000,115],[-3384,1060,680],
                               [-4836,1088,560],[-7628,-48,136]]
    return tour,points


def expand(tour,points):
    import numpy as np
    extra={
        't3_stamp':[[-7632,220,160,90,0],[-7152,240,524,270,6],
                    [-7226,-16,600,90,10],[1786,144,600,180,14],
                    [-3120,-1576,652,270,32],[-5360,616,588,270,25],
                    [-8076,-3632,344,0,12],[-3384,900,760,90,-8]],
        't3_hevil':[[512,576,-576,180,15],[2688,-1024,-192,180,12]],
        'vjun3':[[-9527,1160,1464,270,6],[-9540,-1652,1464,270,6],[-8544,1816,3801,180,12]],
        'hoth3':[[3952,-992,56,57,8],[846,846,60,162,8]],
        't2_wedge':[[-576,512,176,225,-12],[512,-576,176,120,-12]]}
    for m in tour:
        tour[m]+=extra[m]
        points[m]+=[v[:3] for v in extra[m]]
        for s in json.loads((ROOT/'fine/sources'/(m+'.lightscene.json')).read_bytes())['sources']:
            if not s['id'].startswith(('lintel-','lift-','recess-','shaft-slot-','tank-neck-')):continue
            e=s['emitter']
            p=np.array(e['center'])
            d=np.array(e['direction'])
            for length in (96,180):
                points[m].append(np.round(p+d*length,1).tolist())
        points[m]=[list(p) for p in dict.fromkeys(tuple(p) for p in points[m])]


ACTORS={
    't3_stamp':[[-7152,248,490,90,0],[-7226,-16,600,180,5],[1786,144,600,0,5],
                [1712,-3000,115,90,0],[-7632,320,140,90,0],[-8076,-3632,344,0,5]],
    't3_hevil':[[512,576,-576,0,6],[2688,-1024,-192,0,6]],
    'hoth3':[[3952,-992,56,57,5],[846,846,60,162,5]],
    'vjun3':[[-9527,1160,1464,270,6],[-9540,-1652,1464,270,6]],
}


if __name__=='__main__':
    mode,label=sys.argv[1:3]
    maps=sys.argv[3:] or list(TARGETS)
    assert set(maps)<=TARGETS.keys() and label.isalnum()
    if mode=='setup':
        setup(maps)
    tour,points=series(maps)
    if mode in ('base','fine','actors'):
        expand(tour,points)
    if mode=='actors':
        tour={m:[p+['actor'] for p in ACTORS[m]] for m in maps}
        capture(label+'Actors',label,maps,True,tour=tour,points=points,root=ROOT)
    if mode in ('setup','grid','resume','base','fine'):
        from . import bake_grid as bg
        bg.ROOT=SOURCE if mode not in ('grid','fine') else ROOT/label/'sources'
        files=bg.bsp.archive_view()
        for m in maps:
            if mode=='resume' and m not in ('t2_wedge','yavin1b'):continue
            bg.generate(m,files,True,pilot_points=points[m],output=ROOT/label/'maps')
    if mode in ('shot','setup','grid','resume','base','fine'):
        capture(label+'SP',label,maps,True,tour=tour,points=points,root=ROOT)
