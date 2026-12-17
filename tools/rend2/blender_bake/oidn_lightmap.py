"""Small ctypes binding to Blender's bundled Open Image Denoise C API."""
import ctypes as c
import os
from pathlib import Path
import numpy as np


class LightmapDenoiser:
    def __init__(self, directory):
        # OIDN's plugin loader uses PATH, independently of Python's DLL search.
        os.environ['PATH']=str(Path(directory).resolve())+os.pathsep+os.environ['PATH']
        self._search=os.add_dll_directory(str(Path(directory).resolve()))
        self._root_search=os.add_dll_directory(str(Path(directory).resolve().parent))
        self.lib=c.CDLL(str(Path(directory).resolve()/'OpenImageDenoise.dll'))
        signatures={
            'oidnNewDevice':([c.c_int],c.c_void_p),
            'oidnCommitDevice':([c.c_void_p],None),
            'oidnGetDeviceError':([c.c_void_p,c.POINTER(c.c_char_p)],c.c_int),
            'oidnNewFilter':([c.c_void_p,c.c_char_p],c.c_void_p),
            'oidnSetSharedFilterImage':([c.c_void_p,c.c_char_p,c.c_void_p,c.c_int]+[c.c_size_t]*5,None),
            'oidnSetFilterBool':([c.c_void_p,c.c_char_p,c.c_bool],None),
            'oidnSetFilterInt':([c.c_void_p,c.c_char_p,c.c_int],None),
            'oidnCommitFilter':([c.c_void_p],None),
            'oidnExecuteFilter':([c.c_void_p],None),
            'oidnReleaseFilter':([c.c_void_p],None),
            'oidnReleaseDevice':([c.c_void_p],None)}
        for name,(args,restype) in signatures.items():
            fn=getattr(self.lib,name);fn.argtypes=args;fn.restype=restype
        self.device=self.lib.oidnNewDevice(1) # CPU: do not compete with Cycles VRAM.
        self.lib.oidnCommitDevice(self.device);self.check()
        self.filter=self.lib.oidnNewFilter(self.device,b'RTLightmap')
        try:self.check();self.kind='RTLightmap'
        except RuntimeError:
            self.filter=self.lib.oidnNewFilter(self.device,b'RT');self.check();self.kind='RT HDR'
            self.lib.oidnSetFilterBool(self.filter,b'hdr',True)

    def check(self):
        message=c.c_char_p()
        error=self.lib.oidnGetDeviceError(self.device,c.byref(message))
        if error:raise RuntimeError('OIDN %d: %s'%(error,message.value.decode() if message.value else 'unknown'))

    def __call__(self, rgb):
        source=np.ascontiguousarray(rgb,dtype=np.float32)
        result=np.empty_like(source);height,width=source.shape[:2]
        for key,array in ((b'color',source),(b'output',result)):
            self.lib.oidnSetSharedFilterImage(self.filter,key,c.c_void_p(array.ctypes.data),3,width,height,0,0,0)
        self.lib.oidnCommitFilter(self.filter)
        try:self.check()
        except RuntimeError as error:
            # Blender ships the RT weights; RTLightmap's registered filter may
            # still have no trained weights. Fall back explicitly, never silently.
            if self.kind!='RTLightmap' or 'unsupported' not in str(error):raise
            self.lib.oidnReleaseFilter(self.filter)
            self.filter=self.lib.oidnNewFilter(self.device,b'RT');self.check();self.kind='RT HDR'
            self.lib.oidnSetFilterBool(self.filter,b'hdr',True)
            return self(source)
        self.lib.oidnExecuteFilter(self.filter);self.check()
        if not np.isfinite(result).all():raise RuntimeError('Nonfinite denoiser output')
        return np.maximum(result,0)

    def close(self):
        self.lib.oidnReleaseFilter(self.filter);self.lib.oidnReleaseDevice(self.device)
        self._search.close();self._root_search.close()
