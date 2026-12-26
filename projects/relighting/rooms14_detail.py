"""Extra inside views of the separate academy1 cockpit and the hall."""
import sys,json
from unittest.mock import patch
from .rooms14_views import BASE,OUT,sp
POSES=[[-350,-448,804,90,0],[-350,-399,801,-90,0],[-390,-442,802,20,6],[-315,-438,800,155,4],
       [-1408,-850,720,-88,-6],[-1590,-815,715,60,-11],[-1408,-1210,810,90,10],[-1408,-990,706,90,-32]]
if __name__=='__main__':
    label,variant=sys.argv[1:]
    target=OUT/'details'
    target.mkdir(exist_ok=True)
    (target/'tour.json').write_text(json.dumps({'academy1':POSES}))
    with patch.multiple(sp,BASE=BASE,OUT=target,TARGETS={'academy1':'front rear left right stairs aisle floor sun'}):
        if variant=='after':
            import shutil
            (target/'after/maps').mkdir(parents=True,exist_ok=True)
            shutil.copyfile(OUT/'after/maps/academy1.lightscene.json',target/'after/maps/academy1.lightscene.json')
        sp.capture(label,variant,['academy1'])
        sp.sheet(label,'academy1')
