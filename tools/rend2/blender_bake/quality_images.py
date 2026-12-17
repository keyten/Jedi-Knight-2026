"""Save diagnostic lighting images without depending on an interactive viewer."""
import struct
import zlib
import numpy as np


def png(path,linear):
    # Diagnostic display transform only; never used for exported HDR transport.
    rgb=np.maximum(linear,0);rgb=rgb/(1+rgb)
    rgb=np.where(rgb<=.0031308,12.92*rgb,1.055*rgb**(1/2.4)-.055)
    data=np.uint8(np.clip(np.round(rgb*255),0,255))
    h,w=data.shape[:2]
    def chunk(kind,payload):
        return struct.pack('>I',len(payload))+kind+payload+struct.pack('>I',zlib.crc32(kind+payload)&0xffffffff)
    raw=b''.join(b'\0'+row.tobytes() for row in data)
    path.write_bytes(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,2,0,0,0))+
        chunk(b'IDAT',zlib.compress(raw,6))+chunk(b'IEND',b''))


def control_images(folder,page):
    raw=np.load(folder/('direct_raw_%04d.npy'%page))[:,:,:3]+np.load(folder/('indirect_raw_%04d.npy'%page))[:,:,:3]
    clean=np.load(folder/('direct_%04d.npy'%page))[:,:,:3]+np.load(folder/('indirect_%04d.npy'%page))[:,:,:3]
    png(folder/('raw_%04d.png'%page),raw)
    png(folder/('clean_%04d.png'%page),clean)
    png(folder/('comparison_%04d.png'%page),np.concatenate((raw,clean),axis=1))
