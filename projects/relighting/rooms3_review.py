"""Prepare runtime and editable versions of the campaign."""
import json
from . import rooms2_review
from .rooms3 import ROOT,SOURCE,VIEWS,series
from .proxy_roles import tag_package

def version(m):
    return 'fine' if m in ('vjun1','taspir1','taspir2') else 'after'

if __name__=='__main__':
    rooms2_review.main(ROOT=ROOT,SOURCE=SOURCE,VIEWS=VIEWS,series=series,
                       variant=version,edition='III',docs='ROOMS3.md')
    extra={m:json.loads((ROOT/version(m)/(m+'.roles.json')).read_bytes()) for m in VIEWS}
    tag_package(ROOT/'review',extra)
