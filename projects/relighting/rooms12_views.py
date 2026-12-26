"""Rooms12 survey. Only use the fail-closed hidden SP harness."""
import sys
from pathlib import Path
from unittest.mock import patch
from . import rooms9_views as sp
from .rooms9_views import bg

OUT=sp.OUT.parent/'rooms12'
BASE=OUT.parent/'rooms11/after'
SH=OUT.parent/'sh8'
TARGETS={
'taspir1':'model-765-0 model-770-0 model-662-0 panel-9719-2 model-783-0 panel-9602-0 panel-9690-0 ore-28-31',
't3_bounty':'model-1363-0 model-1366-0 fixture-17702 model-1418-0 fixture-17769 fixture-14037 fixture-14545 model-1503-0',
'hoth3':'model-520-0 pin-9476 bay-ltc-473ba509f0a749b4 ltc-2590c0b6fe8a7b91 ltc-089a596d3fcb0542 pin-9446 recess-ltc-cb80cf8d8d0e670e pin-9836',
'kor1':'aisle256-7142 aisle704-7142 stone-return-6852 stone-return-6763 stone-return-883 stone-return-6475 fire-100 lava-8188-0',
'hoth2':'panel-5921-0 panel-5907-0 panel-5860-0 panel-5917-0 panel-5906-0 panel-5896-0 panel-5894-0 r8-face-365'}

def main(label,variant,names):
    if 'kor1' in names and variant!='sheet':
        import zipfile
        game=Path('../OpenJK/build-rend2/base')
        expected='6f70c0e44ed63ab8f73a4739e2697d4ed500b1d75bc46697a2e797a05e918223'
        assert not (game/'maps/kor1.bsp').exists()
        with zipfile.ZipFile(game/'assets0.pk3') as z:
            assert bg.sha(z.read('maps/kor1.bsp'))==expected
        for path in game.glob('*.pk3'):
            if path.name.lower()!='assets0.pk3':
                with zipfile.ZipFile(path) as z:
                    assert not any(n.lower()=='maps/kor1.bsp' for n in z.namelist()),path
    OUT.mkdir(exist_ok=True)
    with patch.multiple(sp,BASE=BASE,OUT=OUT,TARGETS=TARGETS):
        if variant!='sheet':sp.capture(label,variant,names)
        for m in names:sp.sheet(label,m)
if __name__=='__main__':main(sys.argv[1],sys.argv[2],sys.argv[3:] or list(TARGETS))
