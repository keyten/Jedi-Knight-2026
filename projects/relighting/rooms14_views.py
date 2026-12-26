"""Shared hall cameras and the two unique sets, in isolated hidden SP only."""
import json,sys
from unittest.mock import patch
from . import rooms9_views as sp
from .rooms9_views import bg
OUT=sp.OUT.parent/'rooms14'
BASE=OUT.parent/'rooms13/after'
SH=OUT.parent/'sh8'
MAPS=['academy'+str(i) for i in range(1,7)]
COMMON=[[-1408,48,710,-90,-6],[-1408,-1430,786,90,5],[-1890,-555,704,-31,-7],
        [-920,-540,704,-150,-6],[-1408,-540,715,-90,-62],[-1408,-555,710,75,-32]]
EXTRA={'academy1':[[-350,-216,700,-90,-12],[-344,-604,705,90,-6]],
       'academy6':[[2200,-550,-450,160,-7],[1090,-1250,-145,-110,-9]]}
TARGETS={m:'entry dais west east vault windows '+{'academy1':'cockpit reverse','academy6':'hangar bay'}.get(m,'steps side') for m in MAPS}
def main(label,variant,names):
    OUT.mkdir(exist_ok=True)
    tour={m:COMMON+EXTRA.get(m,[[-1540,-1060,705,-60,-10],[-1300,-680,715,0,-15]]) for m in MAPS}
    if variant=='after' or label=='final':
        for m in MAPS:
            tour[m][2:4]=[[-1408,-850,720,-88,-6],[-1590,-815,715,60,-11]]
            TARGETS[m]=TARGETS[m].replace('west east','stairs aisle')
            if m=='academy1':tour[m][6:]=[[-390,-442,802,20,6],[-350,-399,801,-90,0]]
            elif m!='academy6':tour[m][7]=[-1408,-1210,810,90,10]
    if variant!='sheet':
        for name in ('tour.json',label+'-tour.json'):
            (OUT/name).write_text(json.dumps(tour,indent=2))
    with patch.multiple(sp,BASE=BASE,OUT=OUT,TARGETS=TARGETS):
        if variant!='sheet':sp.capture(label,variant,names)
        for m in names:sp.sheet(label,m)
if __name__=='__main__':main(sys.argv[1],sys.argv[2],sys.argv[3:] or MAPS)
