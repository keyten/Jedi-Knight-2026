"""Extra sight lines along passages and at ground level."""
import json
from unittest.mock import patch
from .rooms15_views import BASE,OUT,sp
POSES={'t2_trip':[[-3192,-2212,1510,0,-30],[-3192,-2212,1510,135,-24],[16280,13720,1550,90,-35],[16280,13720,1550,-90,-25],
                   [-18240,-5632,1720,90,-15],[-18240,-5632,1720,-90,-20],[16339,14291,1531,-95,-5],[-3053,-1901,1513,-110,-9]],
       'kor2':[[13203,-1005,-2968,160,-60],[14900,-1000,-2968,18,-60],[13248,3632,-2940,0,-15],[13248,3632,-2940,180,-15],
               [13248,3632,-2940,90,0],[13248,3632,-2940,-90,0],[14035,1875,-3128,90,45],[13971,1811,-3128,-90,48]]}
if __name__=='__main__':
    target=OUT/'details'
    target.mkdir(exist_ok=True)
    (target/'tour.json').write_text(json.dumps(POSES))
    with patch.multiple(sp,BASE=BASE,OUT=target,TARGETS={m:'0 1 2 3 4 5 6 7' for m in POSES}):
        sp.capture('survey','before',list(POSES))
        for m in POSES:sp.sheet('survey',m)
