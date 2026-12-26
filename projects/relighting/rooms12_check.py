"""Reuse the frozen SH8 receivers only where the starting scenes are identical."""
import sys,json,hashlib
from unittest.mock import patch
from .rooms12_views import BASE,OUT,TARGETS,SH
from . import rooms9_check as check,rooms9_compare as sheets

SELECT={'taspir1':[0,2,5],'t3_bounty':[0,2,4],'hoth3':[1,2,3],'kor1':[0,3,4],'hoth2':[0,1,2]}

if __name__=='__main__':
    if 'verify' in sys.argv:
        from .rooms9_receivers import verify
        verify(OUT,SH/'input',TARGETS,['model-770-0','model-1366-0','pin-9476','aisle480-7142','panel-5907-0'],12)
    elif 'dense' in sys.argv:
        from .rooms9_dense import run
        run(OUT,BASE,list(TARGETS),gains=True)
    elif 'game' in sys.argv:
        for m in TARGETS:
            for label,folder in [('survey',BASE),('final',OUT/'after')]:
                data=(folder/'maps'/(m+'.lightscene.json')).read_bytes()
                log=(OUT/label/'home/RoomsNine/qconsole.log').read_text(errors='replace')
                if m=='kor1':assert 'bsp='+json.loads(data)['bspSha256'] in log
                assert 'scene='+hashlib.sha256(data).hexdigest() in log and 'STAGE07_DONE' in log
        with patch.multiple(sheets,OUT=OUT,TARGETS=TARGETS,SELECT=SELECT):
            sheets.compare(11)
    else:
        with patch.multiple(check,BASE=SH/'input',OUT=OUT,TARGETS=TARGETS):
            for m in sys.argv[1:] or TARGETS:
                name='maps/'+m+'.lightscene.json'
                assert (BASE/name).read_bytes()==(SH/'input'/name).read_bytes()
                check.measure(m)
