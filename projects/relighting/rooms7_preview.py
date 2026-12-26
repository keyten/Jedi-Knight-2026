"""Rooms 7. Matched direct diffuse views without world lightmaps or post-processing."""
from contextlib import ExitStack
from unittest.mock import patch
from zipfile import ZipFile
from . import rooms4_preview as preview
from .rooms7_materials import BASE,ROOT,bg

VIEWS={'vjun1':[([-6944,-1440,728],23),([-6656,-1576,812],130)],
       't1_fatal':[([-768,128,4848],22)],
       't2_rogue':[([2271,2015,760],37),([2500,2260,859],0)],
       't3_stamp':[([-3104,-1568,216],-30)],
       'taspir2':[([-3808,800,-328],90),([418,-181,252],0)]}

if __name__=='__main__':
    with ExitStack() as stack:
        files=bg.bsp.archive_view()
        archives={p:stack.enter_context(ZipFile(p)) for p in {p for p,_ in files.values()}}
        def read(index,key):
            path,name=index[key]
            return archives[path].read(name)
        with patch.object(bg.bsp,'read_member',read),patch.multiple(preview,BASE=BASE,ROOT=ROOT,VIEWS=VIEWS):
            preview.run(files)
