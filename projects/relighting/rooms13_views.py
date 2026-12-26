"""Rooms13 survey via the hidden SP harness and an isolated home."""
import sys
from unittest.mock import patch
from . import rooms9_views as sp
from .rooms9_views import bg

OUT=sp.OUT.parent/'rooms13'
BASE=OUT.parent/'rooms12/after'
SH=OUT.parent/'sh8'
TARGETS={
't2_rancor':'fixture-10088 fixture-11336 fixture-11499 fixture-11527 model-1198-0 model-1125-0 model-475-0 fixture-17835',
't2_rogue':'model-41-0 model-39-0 fixture-5202 fixture-5192 fixture-4846 fixture-5707 fixture-5635 model-28-0',
'yavin2':'model-507-0 model-165-0 fixture-5083 fixture-5077 fixture-5076 fixture-5080 return-entrance model-113-0',
'academy6':'return-dais return-high-south model-59-0 model-61-0 return-high-north model-53-0 fixture-299 model-51-0',
'yavin1':'model-54-0 model-48-0 fixture-520 fixture-1718 readout-514 readout-525 readout-531 return-flight-deck'}

def main(label,variant,names):
    OUT.mkdir(exist_ok=True)
    with patch.multiple(sp,BASE=BASE,OUT=OUT,TARGETS=TARGETS):
        if variant!='sheet':sp.capture(label,variant,names)
        for m in names:sp.sheet(label,m)
if __name__=='__main__':main(sys.argv[1],sys.argv[2],sys.argv[3:] or list(TARGETS))
