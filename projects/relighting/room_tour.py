"""Receiver probes in groups selected from the BSP panorama index."""
import sys
import numpy as np
from pathlib import Path

ROOT=Path('build/relighting/rooms')

# (group, yaw, pitch). Pair the fixture view with a player at the receiver.
VIEWS={
    't3_stamp':[(1,0,-35),(3,90,-8)],
    't3_byss':[(1,160,-30),(2,0,-30),(3,145,-27),(4,-148,-26)],
    't1_fatal':[(1,-40,-30),(2,45,-25),(3,-40,-21),(4,38,-25),(5,110,-12)],
    't1_inter':[(1,90,-24)],
    'hoth3':[(1,95,-28),(2,-25,-25),(5,75,-20),(6,80,-19),(10,85,-12)],
    'vjun1':[(1,90,-35),(2,-65,-25),(3,40,-26)],
    'vjun2':[(1,-85,-37),(2,40,-16),(3,180,-25),(4,-100,-24)],
    'vjun3':[(1,0,-35),(2,-90,10),(4,90,-15)],
    't2_dpred':[(1,180,-32),(2,0,-32),(3,75,-21)],
    'taspir2':[(1,0,-32),(2,90,-15)]
}

def series(m):
    a=np.load(ROOT/(m+'.npz'))
    tour=[]
    points=[]
    for j,yaw,pitch in VIEWS[m]:
        i=a['clusters'][j-1]
        p=a['p'][i].tolist()
        tour.extend([[*p,yaw,pitch],[*p,yaw,6,'actor']])
        points.extend([p]+a['p'][(a['group']==j)&(np.arange(len(a['p']))!=i)][:5].tolist())
    return tour,points


if __name__=='__main__':
    from .room_scan import SOURCE,bg
    from .stage07_capture import capture
    label=sys.argv[1]
    assert label.isalnum()
    maps=sys.argv[2:] or list(VIEWS)
    tour,points={},{}
    bg.ROOT=SOURCE if label=='before' else ROOT/label/'sources'
    files=bg.bsp.archive_view()
    for m in maps:
        tour[m],points[m]=series(m)
        bg.generate(m,files,True,pilot_points=points[m],output=ROOT/label/'maps')
    capture(label+'SP',label,maps,True,tour=tour,points=points,root=ROOT)
