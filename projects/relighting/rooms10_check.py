"""Reuse the frozen SH8 receivers only where the starting scenes are identical."""
import sys,json,hashlib
from unittest.mock import patch
from .rooms10_views import BASE,OUT,TARGETS,SH
from . import rooms9_check as check,rooms9_compare as sheets

SELECT={'t1_sour':[0,2,4],'t1_danger':[0,2,5],'t2_wedge':[1,3,6],
        't1_fatal':[1,2,6],'t3_rift':[1,2,3]}

if __name__=='__main__':
    if 'verify' in sys.argv:
        from .rooms9_receivers import verify
        verify(OUT,SH/'input',TARGETS,['model-1190-0','fixture-2689','fixture-9381','fixture-11651','model-608-0'],10)
    elif 'dense' in sys.argv:
        from .rooms9_dense import run
        run(OUT,BASE,list(TARGETS)[:4])
    elif 'game' in sys.argv:
        for m in TARGETS:
            for label,folder in [('survey',BASE),('bevel' if m=='t1_fatal' else 'final',OUT/'after')]:
                data=(folder/'maps'/(m+'.lightscene.json')).read_bytes()
                log=(OUT/label/'home/RoomsNine/qconsole.log').read_text(errors='replace')
                assert 'scene='+hashlib.sha256(data).hexdigest() in log and 'STAGE07_DONE' in log
        with patch.multiple(sheets,OUT=OUT,TARGETS=TARGETS,SELECT=SELECT):
            sheets.compare(9,{'t1_fatal':'bevel'})
    else:
        with patch.multiple(check,BASE=SH/'input',OUT=OUT,TARGETS=TARGETS):
            for m in sys.argv[1:] or TARGETS:
                name='maps/'+m+'.lightscene.json'
                assert (BASE/name).read_bytes()==(SH/'input'/name).read_bytes()
                check.measure(m)
