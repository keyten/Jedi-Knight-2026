"""Stock model contact sheets. Run as a module from repository root."""
import ctypes
import io
import json
import re
import struct
import zipfile
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from tools.rend2.relight_probe.bspdata import archive_view, shaders

out = Path("build/lamp-audit")
files = archive_view()
models = sorted((p for p in files if p.endswith((".md3", ".glm"))),
                key=lambda p: (not p.startswith("models/map_objects/"),p))
zips = {}
defs = shaders(files)
draw = ctypes.CDLL(str((out/"draw.dll").resolve())).draw
ptr = np.ctypeslib.ndpointer(flags="C_CONTIGUOUS")
draw.argtypes = [ctypes.c_int,ptr,ctypes.c_int,ptr,ctypes.c_int,ctypes.c_int,ptr]
draw.restype = None


def read(key):
    p, member = files[key]
    if p not in zips:
        zips[p] = zipfile.ZipFile(p)
    return zips[p].read(member)


def mesh(key):
    data = read(key)
    def ints(pos, n=1):
        return struct.unpack_from("<%di" % n, data, pos)
    def name(pos):
        return data[pos:pos+64].split(b"\0")[0].decode("latin1").replace("\\","/").lower()
    def array(pos, n, dtype):
        return np.frombuffer(data, dtype, n, pos)
    if data[:4] == b"IDP3":
        pos, = ints(100)
        for i in range(ints(84)[0]):
            ns,nv,nt,it,ish,ist,ix,end = ints(pos+76,8)
            if nt:
                xyz = array(pos+ix,nv*4,"<i2").reshape(-1,4)[:,:3]/64.
                uv = array(pos+ist,nv*2,"<f4").reshape(-1,2)
                yield name(pos+ish) if ns else "",xyz,uv,array(pos+it,nt*3,"<i4").reshape(-1,3)
            pos += end
    else:
        lod, ns = ints(148,2)
        skin = {}
        sk = key.rsplit("/",1)[0]+"/model_default.skin"
        if sk in files:
            for line in read(sk).decode("latin1").lower().splitlines():
                if "," in line:
                    k,v = line.split(",",1)
                    skin[k.strip()] = v.strip()
        for i in range(ns):
            hierarchy = 164+ints(164+i*4)[0]
            pos = lod+4+ints(lod+4+i*4)[0]
            nv,ix,nt,it = ints(pos+12,4)
            if not nt or name(hierarchy).startswith("*"):
                continue
            shader = skin.get(name(hierarchy),name(hierarchy+68))
            xyz = array(pos+ix,nv*8,"<f4").reshape(-1,8)[:,3:6]
            uv = array(pos+ix+nv*32,nv*2,"<f4").reshape(-1,2)
            yield shader,xyz,uv,array(pos+it,nt*3,"<i4").reshape(-1,3)


def stem(s):
    return re.sub(r"\.(tga|png|jpg)$","",s.lower().replace("\\","/"))


def find(s):
    return next((stem(s)+e for e in (".tga",".png",".jpg") if stem(s)+e in files),None)


@lru_cache(128)
def texture(shader):
    entries = defs.get(stem(shader),[])
    maps, glows = [], []
    for d in entries[:1]:
        for stage in re.findall(r"\{([^{}]+)\}",d["text"].lower()):
            m = re.search(r"\b(?:clampmap|map|animmap\s+[\d.]+)\s+([^\s}]+)",stage)
            if m and find(m[1]):
                maps.append(find(m[1]))
                if re.search(r"\bglow\b",stage):
                    glows.append(maps[-1])
    base = find(shader) or next(iter(maps),None)
    def load(p):
        im = Image.open(io.BytesIO(read(p))).convert("RGBA")
        im.thumbnail((512,512))
        return im
    im = load(base) if base else Image.new("RGBA",(16,16),(145,140,130,255))
    tex = np.zeros((im.height,im.width,7),np.uint8)
    tex[:,:,:3] = np.asarray(im)[:,:,:3]
    tex[:,:,6] = np.asarray(im)[:,:,3] if entries and "alphafunc" in entries[0]["text"].lower() else 255
    for g in glows:
        tex[:,:,3:6] = np.maximum(tex[:,:,3:6],np.asarray(load(g).resize(im.size))[:,:,:3])
    return tex,base,glows


def basis(view):
    z = view/np.linalg.norm(view)
    x = np.cross([0,0,1],z) if abs(z[2])<.99 else np.array([1.,0,0])
    x /= np.linalg.norm(x)
    return np.stack([x,np.cross(x,z),z],axis=1)


def projection(parts,view,n,anchors=(),padding=4):
    rot = basis(view)
    xyz = np.vstack([p[1] for p in parts]+list(anchors))@rot
    center = (xyz.max(0)+xyz.min(0))*.5
    scale = (n-2*padding)/max(.001,np.ptp(xyz,axis=0)[:2].max())
    return rot,center,scale


def render(parts,view,n,frame=None):
    rot,center,scale = frame or projection(parts,view,n)
    pixels = np.zeros((n,n,7),np.float32)
    pixels[:,:,0] = -1e10
    for shader,v,uv,tris in parts:
        tex = texture(shader)[0]
        xyz = (v@rot-center)*scale
        xyz[:,:2] += n/2
        tri = np.ascontiguousarray(np.column_stack([xyz,uv])[tris],np.float32)
        draw(n,pixels,len(tri),tri,tex.shape[1],tex.shape[0],tex)
    pic = pixels[:,:,1:4]
    pic[pixels[:,:,0]<-1e9] = [38,43,52]
    yy,xx = np.where(pixels[:,:,4:].max(2)>48)
    pts = (np.column_stack([xx-n/2,yy-n/2,pixels[yy,xx,0]])/scale+center)@rot.T
    return Image.fromarray(np.clip(pic,0,255).astype("uint8")),np.column_stack([pts,pixels[yy,xx,4:]])


def main():
    rows = []
    for i,key in enumerate(models):
        if i%80==0:
            sheet = Image.new("RGB",(1200,1120))
        parts = list(mesh(key))
        row = dict(path=key,materials={})
        rows.append(row)
        x,y = i%10*120,i%80//10*140
        if parts:
            xyz = np.vstack([p[1] for p in parts])
            row["bounds"] = np.round([xyz.min(0),xyz.max(0)],3).tolist()
            for shader,*_ in parts:
                _,base,g = texture(shader)
                row["materials"][shader] = [base,g]
            pic,_ = render(parts,[.73,-1,.48],120)
            sheet.paste(pic,(x,y))
        ImageDraw.Draw(sheet).text((x,y+120),str(i)+" "+Path(key).stem[:14],fill="white")
        if i%80==79 or i==len(models)-1:
            sheet.save(out/f"sheet{i//80}.jpg",quality=91)
            print(i,flush=True)
    (out/"inventory.json").write_text(json.dumps(rows,indent=1))


if __name__ == "__main__":
    main()
