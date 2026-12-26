"""Rooms11 survey. Only use the fail-closed hidden SP harness."""
import sys
from unittest.mock import patch
from . import rooms9_views as sp
from .rooms9_views import bg

OUT=sp.OUT.parent/'rooms11'
BASE=OUT.parent/'rooms10/after'
SH=OUT.parent/'sh8'
TARGETS={
'vjun2':'panel-13535-0 rotunda0-6657 model-521-0 panel-13462-1 panel-13597-0 panel-13201-0 model-527-0 panel-13594-0',
't3_byss':'fixture-3241 fixture-5633 fixture-5705 fixture-4338 fixture-5531 fixture-5581 fixture-121 fixture-4369',
'vjun3':'arch-436 panel-8680-0 panel-8354-0 bench-7777 egg-rim-4-21 panel-8781-1 panel-8658-0 panel-8384-0',
'vjun1':'panel-11771-0 panel-12561-1 panel-12399-0 panel-12539-0 panel-11288-0 panel-12858-0 panel-11419-0 panel-11422-0',
'taspir2':'panel-8168-0 panel-8159-0 lava-8287-0 tank-906--1 panel-8372-0 deck-144 panel-8162-0 r8-face-2766'}

def main(label,variant,names):
    OUT.mkdir(exist_ok=True)
    with patch.multiple(sp,BASE=BASE,OUT=OUT,TARGETS=TARGETS):
        if variant!='sheet':sp.capture(label,variant,names)
        for m in names:sp.sheet(label,m)
if __name__=='__main__':main(sys.argv[1],sys.argv[2],sys.argv[3:] or list(TARGETS))
