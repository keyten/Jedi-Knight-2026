"""Stock diffuse textures sampled in linear RGB, using the exact traced triangles."""
import io
import re
from contextlib import ExitStack
from zipfile import ZipFile
import numpy as np
from PIL import Image


def linear(rgb):
    x = np.asarray(rgb,np.float32)/255
    return np.where(x<=.04045,x/12.92,((x+.055)/1.055)**2.4)


def resolve(name,defs,files):
    def find(path):
        path = path.replace("\\","/").lower()
        root = re.sub(r"\.(png|jpg|tga|jpeg)$","",path)
        return next((p for p in (path,root+".tga",root+".jpg",root+".png",root+".jpeg") if p in files),None)
    for rec in defs.get(name,[])[:1]:
        text = re.sub(r"//[^\n]*|/\*.*?\*/","",rec["text"].lower(),flags=re.S)
        for stage in re.findall(r"\{([^{}]*)\}",text):
            m = re.search(r"\b(clampmap|map|animmap\s+[\d.]+)\s+([^\s}]+)",stage)
            if m and m[2]=="$whiteimage" and re.search(r"rgbgen\s+const\s*\(\s*1(?:\.0+)?\s+1(?:\.0+)?\s+1(?:\.0+)?\s*\)",stage):
                return "$whiteimage",False,(1,1)
            if not m or m[2].startswith("$"):
                continue
            if re.search(r"\bglow\b|tcgen\s+(environment|lightmap)|blendfunc\s+(gl_one\s+gl_one\b|add\b)|\bdetail\b",stage):
                continue
            path = find(m[2])
            if path:
                scale = re.search(r"tcmod\s+scale\s+([-\d.]+)\s+([-\d.]+)",stage)
                return path,m[1]=="clampmap",tuple(map(float,scale.groups())) if scale else (1,1)
    return find(name),False,(1,1)


def gradients(tri,uv):
    # Dual basis maps the hit's world-space offset back to the surface's ST.
    a,b = (tri[:,i].astype(float)-tri[:,0] for i in (1,2))
    n = np.cross(a,b)
    dual = np.stack([np.cross(b,n),np.cross(n,a)],axis=1)
    dual /= np.maximum((n*n).sum(1),1.e-20)[:,None,None]
    return ((uv[:,1:]-uv[:,:1]).transpose(0,2,1)@dual).astype("f")


def bilinear(texels,offset,size,uv,clamp):
    st = uv*size-.5
    lo = np.floor(st).astype(np.int64)
    f = st-lo
    def address(x):
        return np.where(clamp[:,None],np.clip(x,0,size-1),x%size)
    a,b = address(lo),address(lo+1)
    def row(y):
        start = offset+y*size[:,0]
        return texels[start+a[:,0]]*(1-f[:,:1])+texels[start+b[:,0]]*f[:,:1]
    return row(a[:,1])*(1-f[:,1:])+row(b[:,1])*f[:,1:]


class Materials:
    def __init__(self):
        self.names = {}
        self.ids,self.coords = [],[]

    def add(self,name,uv):
        index = self.names.setdefault(name,len(self.names))
        self.ids.append(np.full(len(uv),index,np.int32))
        self.coords.append(uv)

    def finish(self,tri,b):
        self.ids = np.concatenate(self.ids)
        uv = np.concatenate(self.coords)
        del self.coords
        assert len(uv)==len(tri)==len(self.ids)
        planes,cache,entries,clamps,scales = [],{},[],[],[]
        self.paths = {}
        end = 0
        with ExitStack() as stack:
            archives = {}
            for name in self.names:
                path,clamp,scale = resolve(name,b._defs,b._files)
                self.paths[name] = path
                if path not in cache:
                    if path=="$whiteimage":
                        rgb = np.ones((1,1,3),np.float32)
                    elif path:
                        archive,member = b._files[path]
                        if archive not in archives:
                            archives[archive] = stack.enter_context(ZipFile(archive))
                        with Image.open(io.BytesIO(archives[archive].read(member))) as im:
                            rgb = linear(im.convert("RGB"))
                    else:
                        rgb = np.full((1,1,3),.36,np.float32)
                    levels = []
                    while True:
                        h,w = rgb.shape[:2]
                        levels.append((end,w,h))
                        planes.append(rgb.reshape(-1,3))
                        end += w*h
                        if min(w,h)<2 or w%2 or h%2:
                            break
                        rgb = rgb.reshape(h//2,2,w//2,2,3).mean((1,3))
                    cache[path] = levels
                entries.append(cache[path])
                clamps.append(clamp)
                scales.append(scale)
        self.texels = np.concatenate(planes)
        count = max(map(len,entries))
        self.table = np.array([levels+[levels[-1]]*(count-len(levels)) for levels in entries])
        self.clamp = np.asarray(clamps)
        self.origin = tri[:,0].copy()
        uv = uv*np.asarray(scales,np.float32)[self.ids,None,:]
        self.grad = gradients(tri,uv)
        self.uv = uv[:,0].copy()
        self.samples = np.zeros(len(entries),np.int64)

    def sample(self,hit,p,footprint=None):
        ids = self.ids[hit]
        self.samples += np.bincount(ids,minlength=len(self.samples))
        g = self.grad[hit]
        uv = self.uv[hit]+np.einsum("nij,nj->ni",g,p-self.origin[hit])
        level = 0
        if footprint is not None:
            rate = np.linalg.norm(g,axis=2)*self.table[ids,0,1:]
            lod = np.log2(np.maximum(1,rate.max(1)*footprint))
            level = np.minimum(np.rint(lod).astype(int),self.table.shape[1]-1)
        meta = self.table[ids,level]
        return bilinear(self.texels,meta[:,0],meta[:,1:],uv,self.clamp[ids])

    def report(self):
        return {name:dict(texture=self.paths[name],samples=int(self.samples[i]))
                for name,i in self.names.items()}
