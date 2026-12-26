"""Reuse the frozen SH8 receivers only where the starting scenes are identical."""
import sys,json,hashlib
from unittest.mock import patch
from .rooms11_views import BASE,OUT,TARGETS,SH
from . import rooms9_check as check,rooms9_compare as sheets

SELECT={'vjun2':[2,4,7],'t3_byss':[1,2,5],'vjun3':[0,1,2],'vjun1':[0,5,7],'taspir2':[0,4,6]}

if __name__=='__main__':
    if 'verify' in sys.argv:
        from .rooms9_receivers import verify
        verify(OUT,SH/'input',TARGETS,['model-527-0','fixture-5581','arch-436','panel-11776-0','panel-8168-0'],11)
    elif 'dense' in sys.argv:
        from .rooms9_dense import run
        run(OUT,BASE,list(TARGETS),gains=True)
    elif 'game' in sys.argv:
        for m in TARGETS:
            for label,folder in [('survey',BASE),('final',OUT/'after')]:
                data=(folder/'maps'/(m+'.lightscene.json')).read_bytes()
                log=(OUT/label/'home/RoomsNine/qconsole.log').read_text(errors='replace')
                assert 'scene='+hashlib.sha256(data).hexdigest() in log and 'STAGE07_DONE' in log
        with patch.multiple(sheets,OUT=OUT,TARGETS=TARGETS,SELECT=SELECT):
            sheets.compare(10)
    else:
        with patch.multiple(check,BASE=SH/'input',OUT=OUT,TARGETS=TARGETS):
            for m in sys.argv[1:] or TARGETS:
                name='maps/'+m+'.lightscene.json'
                assert (BASE/name).read_bytes()==(SH/'input'/name).read_bytes()
                check.measure(m)
