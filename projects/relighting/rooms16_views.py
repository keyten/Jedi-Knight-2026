"""Matched hidden SP captures with cameras on clear field points."""
from .rooms15_views import sp,bg,SH
from unittest.mock import patch
import numpy as np,json,sys,math
OUT=SH.parent/'rooms16'
BASE=SH.parent/'rooms15/after'
TARGETS={
 't2_rancor':'east-9590 east-9590 east-9590 east-9590 east-9590 east-9590 fixture-11440 fixture-11445',
 'vjun2':'panel-12857-0 panel-12858-0 panel-12869-0 panel-12870-0 panel-13069-0 panel-13069-1 panel-13069-2 panel-12419-0',
 't3_rift':'shaft-6864 shaft-6864 rift--1930 rift--700 rift--550 rift-3300 rift-6000 rift--550',
 't3_bounty':' '.join(['fixture-14476','fixture-14477']*4),
 'vjun3':' '.join('panel-'+str(i)+'-0' for i in (7788,7794,7796,7802,7834,7840,7842,7848))}
def tour():
    files=bg.bsp.archive_view()
    views={}
    for m,names in TARGETS.items():
        g=bg.Geometry(bg.bsp.Bsp(m,files),np.ones((32,3)))
        ss={s['id']:s['emitter'] for s in json.loads((BASE/'maps'/(m+'.lightscene.json')).read_bytes())['sources']}
        p=np.load(SH/'field'/(m+'.npz'))['p'][np.load(SH/'field/near'/(m+'.npz'))['clear']].astype(float)
        views[m]=[]
        for j,k in enumerate(names.split()):
            e=ss[k]; c=np.array(e['center']);n=np.array(e['direction'])
            fill=k.startswith('rift-')
            target=900 if fill else (170,90,135,220,260,110,125,195)[j]
            dist=np.linalg.norm(p-c,axis=1)
            v=bg.unit(p-c)
            score=abs(dist-target)+target*.45*(1-v@n)
            if j:
                score+=target*3*(np.linalg.norm(p[:,None]-np.array(views[m])[:,:3],axis=2).min(1)<70)
            idx=np.argsort(score)[:300]
            _,t=g.trace(p[idx],-v[idx])
            score[idx]+=np.minimum(1,np.maximum(0,dist[idx]-t-4)/40)*target*.75
            i=idx[np.argmin(score[idx])]
            f=-v[i]
            yaw=math.degrees(math.atan2(f[1],f[0]))
            pitch=-math.degrees(math.asin(f[2]))
            if fill:pitch=np.clip(-pitch,-5,26)
            views[m].append([*p[i].round(2),round(yaw,2),round(pitch,2)])
    return views

def main(label,variant,names):
    OUT.mkdir(exist_ok=True)
    with patch.multiple(sp,BASE=BASE,OUT=OUT,TARGETS=TARGETS):
        if variant=='before':(OUT/'tour.json').write_text(json.dumps(tour(),indent=2))
        if variant!='sheet':sp.capture(label,variant,names)
        for m in names:sp.sheet(label,m)
if __name__=='__main__':main(sys.argv[1],sys.argv[2],sys.argv[3:] or list(TARGETS))
