"""Reuse the frozen SH8 receivers only where the starting scenes are identical."""
import sys,json,hashlib
from unittest.mock import patch
from .rooms13_views import BASE,OUT,TARGETS,SH
from . import rooms9_check as check,rooms9_compare as sheets

SELECT={'t2_rancor':[0,1,6],'t2_rogue':[2,4,5],'yavin2':[0,2,3],'academy6':[2,5,6],'yavin1':[0,2,3]}

if __name__=='__main__':
    if 'verify' in sys.argv:
        from .rooms9_receivers import verify
        verify(OUT,SH/'input',TARGETS,['fixture-11336','model-41-0','model-507-0','return-high-south','model-54-0'],13)
    elif 'dense' in sys.argv:
        from .rooms9_dense import run
        run(OUT,BASE,list(TARGETS),gains=True)
    elif 'game' in sys.argv:
        for m in TARGETS:
            for label,folder in [('survey',BASE),('final',OUT/'after')]:
                data=(folder/'maps'/(m+'.lightscene.json')).read_bytes()
                log=(OUT/label/'home/RoomsNine/qconsole.log').read_text(errors='replace')
                assert 'bsp='+json.loads(data)['bspSha256'] in log
                assert 'scene='+hashlib.sha256(data).hexdigest() in log and 'STAGE07_DONE' in log
        with patch.multiple(sheets,OUT=OUT,TARGETS=TARGETS,SELECT=SELECT):
            sheets.compare(12)
    else:
        with patch.multiple(check,BASE=SH/'input',OUT=OUT,TARGETS=TARGETS):
            for m in sys.argv[1:] or TARGETS:
                name='maps/'+m+'.lightscene.json'
                assert (BASE/name).read_bytes()==(SH/'input'/name).read_bytes()
                check.measure(m)
