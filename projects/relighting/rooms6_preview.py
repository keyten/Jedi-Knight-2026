"""Compare static display spill and the shared hall from identical poses."""
from contextlib import ExitStack
from unittest.mock import patch
from zipfile import ZipFile
from . import rooms4_preview as preview
from .rooms6 import SOURCE, ROOT, bg

VIEWS={'yavin1':[([4000,90,-4],-70),(2,90)],'yavin1b':[([1296,1084,168],0)],
       't1_danger':[([-3704,-3500,1156],-35),(3,0)],
       'academy1':[(1,-88)],'academy2':[(2,-98)],'academy6':[(1,-75)]}

if __name__=='__main__':
    with ExitStack() as stack:
        files=bg.bsp.archive_view()
        archives={p:stack.enter_context(ZipFile(p)) for p in {p for p,_ in files.values()}}
        def read(index,key):
            path,name=index[key]
            return archives[path].read(name)
        with patch.object(bg.bsp,'read_member',read),patch.multiple(preview,BASE=SOURCE,ROOT=ROOT,VIEWS=VIEWS):
            preview.run(files)
