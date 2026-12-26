"""Survey and replay eight views per scene through the isolated hidden SP harness."""
from pathlib import Path
import json,sys
from unittest.mock import patch
from . import rooms9_views as sp
from .rooms9_views import bg

OUT=Path('build/relighting/rooms10')
BASE=OUT.parent/'rooms9/after'
SH=OUT.parent/'sh8'
TARGETS={
't1_sour':'model-1190-0 model-1188-0 model-493-0 model-1109-0 fixture-7687 r8-face-1297 model-1181-0 model-1107-0',
't1_danger':'fixture-2689 fixture-677 fixture-139 readout-136 readout-147 readout-149 fixture-673 fixture-2689',
't2_wedge':'fixture-9381 fixture-8762 model-824-0 fixture-8572 fixture-8814 tank-neck-60 r8-face-8824 model-349-0',
't1_fatal':'fixture-8398 fixture-11659 fixture-11991 model-1218-0 fixture-8405 fixture-8215 coolant-32 fixture-8411',
't3_rift':'rune-ltc-4db3a0c0db19aabb model-608-0 model-545-0 model-56-0 model-677-0 model-151-0 outcrop-9295 rune-ltc-0360590bece38c60'}
# Camera at an actual high-error receiver, looking along the open route.
SUN={'t1_sour':[5075.25,-1964.75,40,145,4],'t1_danger':[-3628.75,-2732.75,1096.91,-40,7],
     't2_wedge':[275.25,2323.25,-112,-90,3]}
def main(label,variant,names):
    OUT.mkdir(exist_ok=True)
    with patch.multiple(sp,BASE=BASE,OUT=OUT,TARGETS=TARGETS):
        if not (OUT/'tour.json').exists():
            tour={m:sp.views(m) for m in TARGETS}
            for m,v in SUN.items():tour[m][-1]=v
            (OUT/'tour.json').write_text(json.dumps(tour,indent=2))
        if variant!='sheet':sp.capture(label,variant,names)
        for m in SUN:TARGETS[m]=TARGETS[m].rsplit(' ',1)[0]+' sun'
        for m in names:sp.sheet(label,m)
if __name__=='__main__':main(sys.argv[1],sys.argv[2],sys.argv[3:] or list(TARGETS))
