"""Rooms15 matched cameras. Use the strictly hidden SP harness."""
import sys,json
from unittest.mock import patch
from . import rooms9_views as sp
from .rooms9_views import bg
OUT=sp.OUT.parent/'rooms15'
BASE=OUT.parent/'rooms14/after'
SH=OUT.parent/'sh8'
TARGETS={
'yavin1b':'starboard port aisle door ceiling floor forest river',
't2_trip':'return-mountain return-passage return-vault mountain passage vault ridge crossing',
't1_inter':'window stone east west floor gallery ceiling steps',
'kor2':'panel-4643 panel-4890 panel-4906 panel-4892 model-194-0 fire-143 bounce-landing lava-4652-6'}
def tour():
    views={'yavin1b':[[1240,1080,168,0,0],[1350,1080,168,180,0],[1296,990,169,90,0],[1296,1190,169,-90,0],
                       [1296,1084,153,0,-34],[1296,1084,186,180,33],[1747,-4013,152,60,5],[1747,-4013,152,240,-5]],
           't1_inter':[[-64,-325,180,-90,-10],[-64,-640,180,90,-10],[-235,-480,175,0,0],[104,-480,175,180,0],
                       [-64,-410,245,-90,29],[100,-560,180,136,-20],[-64,-450,160,-90,-55],[-109,-749,133,90,0]]}
    with patch.dict(TARGETS,{'t2_trip':'return-mountain return-passage return-vault'}):
        t=sp.views('t2_trip')
    views['t2_trip']=t+[[*v[:3],v[3]+90,0] for v in t]+[[-13997,83,1756,0,4],[-13997,83,1756,180,4]]
    views['kor2']=sp.views('kor2')
    return views
def main(label,variant,names):
    OUT.mkdir(exist_ok=True)
    with patch.multiple(sp,BASE=BASE,OUT=OUT,TARGETS=TARGETS):
        if variant=='before':(OUT/'tour.json').write_text(json.dumps(tour(),indent=2))
        if variant!='sheet':sp.capture(label,variant,names)
        for m in names:sp.sheet(label,m)
if __name__=='__main__':main(sys.argv[1],sys.argv[2],sys.argv[3:] or list(TARGETS))
