"""View-dependent layers for the offline BSP review. No feedback into diffuse GI."""
import io
import re
import numpy as np
from PIL import Image
from tools.rend2.relight_probe.bspdata import bsp_lumps, read_member
from .review import camera, pack_lights, shade, sky_radiance
from .albedo import linear,bilinear


def glow_maps(text,files):
    """First animation frame and time-averaged waves, without a second bloom pass."""
    found = {}
    text = re.sub(r"//[^\n]*|/\*.*?\*/","",text.lower(),flags=re.S)
    for stage in re.findall(r"\{([^{}]*)\}",text):
        if not re.search(r"\bglow\b|blendfunc\s+(gl_one\s+(?:gl_one|gl_src_alpha)\b|add\b)",stage):
            continue
        match = re.search(r"\b(?:clampmap|map|(?:oneshot)?animmap\s+[\d.]+)\s+([^\s}]+)",stage)
        if not match or "tcgen environment" in stage:
            continue
        stem = re.sub(r"\.(png|jpg|tga)$","",match[1])
        path = next((stem+x for x in (".tga",".jpg",".png") if stem+x in files),None)
        if not path:
            continue
        wave = re.search(r"rgbgen\s+wave\s+(\w+)\s+([-\d.]+)\s+([-\d.]+)",stage)
        gain = 1.
        if wave:
            gain = float(wave[2])+(.5 if "sawtooth" in wave[1] else 0)*float(wave[3])
        found[path] = found.get(path,0)+max(0,gain)
    return found


def global_fog(b):
    data = bsp_lumps(read_member(b._files,"maps/"+b.name+".bsp"))[12]
    for i in range(0,len(data),72):
        if int.from_bytes(data[i+64:i+68],"little",signed=True)!=-1:
            continue
        key = bytes(data[i:i+64]).split(b"\0")[0].decode("latin1").lower()
        for rec in b._defs.get(key,[]):
            m = re.search(r"fogparms\s*\(\s*([\d.\s]+)\)\s*([\d.]+)",rec["text"].lower())
            if m and float(m[2])>0:
                return np.array(m[1].split(),float),float(m[2])
    return np.ones(3),np.inf


def blur(im,depth,normal=None):
    total = im*2
    weights = np.full(depth.shape,2.)
    for axis in [0,1]:
        for step in [-1,1]:
            move = lambda a: np.roll(a,step,axis)
            mask = np.abs(move(depth)-depth)<.08*depth+2
            if normal is not None:
                mask &= (move(normal)*normal).sum(-1)>.96
            mask.swapaxes(0,axis)[0 if step==1 else -1] = False
            total += move(im)*mask[...,None]
            weights += mask
    return total/weights[...,None]


def unit(v):
    return v/np.maximum(1.e-7,np.linalg.norm(v,axis=-1,keepdims=True))


class Appearance:
    def __init__(self,b,scene,doc):
        self.scene,self.mat = scene,scene.materials
        self.sky = doc["sky"]
        self.fog_color,self.distance = global_fog(b)
        self.fog = pack_lights(doc,"fog")
        self.spec = pack_lights(doc,"specular")
        self.spill = None
        self.textures,self.maps = {},{}
        self.environment = set()
        self.white = set()
        self.roughness = np.zeros(len(self.mat.names))
        for l in doc["lights"]:
            if l["id"].startswith(("pin-","store-")):
                self.white.add(l["owner"]["surface"])
        for name,index in self.mat.names.items():
            text = b._defs.get(name,[{}])[0].get("text","").lower()
            # Art-directed proxies for legacy materials without roughness maps.
            self.roughness[index] = (.19 if re.search("ice|phong|hothhall|monitor|polish",name+" "+text)
                                     else .55 if re.search("snow|rock|crate",name+" "+text) else .34)
            maps = glow_maps(text,b._files)
            if name=="textures/rift/env_crystal" and "textures/rift/env_crystal_2.jpg" in b._files:
                maps["textures/rift/env_crystal_2.jpg"] = 1.
                self.environment.add(index)
            if "q3map_surfacelight" in text and not maps and self.mat.paths[name] not in (None,"$whiteimage"):
                maps[self.mat.paths[name]] = 1.
            if maps:
                self.maps[index] = maps
            for path in maps:
                if path not in self.textures:
                    with Image.open(io.BytesIO(read_member(b._files,path))) as im:
                        self.textures[path] = linear(im.convert("RGB"))

    def glow(self,hits,points,directions):
        m = self.mat
        ids = m.ids[hits]
        out = np.zeros_like(points)
        for idx,maps in self.maps.items():
            use = ids==idx
            if not use.any():
                continue
            t = hits[use]
            uv = m.uv[t]+np.einsum("nij,nj->ni",m.grad[t],points[use]-m.origin[t])
            if idx in self.environment:
                d,n = directions[use],self.scene.normal[t]
                reflected = d-2*(n*d).sum(1,keepdims=True)*n
                uv = .5+reflected[:,1:]*[.5,-.5]
            for path,gain in maps.items():
                im = self.textures[path]
                size = np.broadcast_to([im.shape[1],im.shape[0]],uv.shape)
                out[use] += gain*bilinear(im.reshape(-1,3),np.zeros(len(t),int),size,uv,m.clamp[ids[use]])
        out[np.isin(self.scene.ids[hits],list(self.white))] = [1,.92,.8]
        return out

    def gloss(self,p,n,d,hits,rng,spp):
        # Rough reflection cone around the mirror ray with Schlick Fresnel.
        cos = np.clip(-(n*d).sum(1,keepdims=True),0,1)
        mirror = d+2*cos*n
        rough = self.roughness[self.mat.ids[hits],None]
        weight = (.04+.96*(1-cos)**5)*(1-rough)**2
        surface,emission = np.zeros_like(p),np.zeros_like(p)
        for j in range(spp):
            r = unit(mirror+rough**2*rng.normal(size=p.shape))
            q,qn,ok,_,_,h = self.scene.surface(p+.35*n,r,with_hits=True)
            front = (r*n).sum(1)>0
            if self.scene.has_sky:
                sky = front & (h>=0) & self.scene.sky[h]
                surface[sky] += sky_radiance(self.sky,r[sky])
            ok &= front
            if not ok.any():
                continue
            x = q[ok]
            light = shade(self.scene.lib,self.spec,self.scene.ids,x,qn[ok],1).sum(1)
            if self.scene.has_sky:
                light += self.scene.skylight(self.sky,x+.35*qn[ok],qn[ok],4)
            surface[ok] += light*self.mat.sample(h[ok],x)
            emission[ok] += self.glow(h[ok],x,r[ok])
        return surface*weight/spp,emission*weight/spp

    def volume(self,o,d,t,rng,steps):
        # Isotropic single scattering. Sample equal segments of optical depth.
        tau = np.minimum(t/self.distance,6)
        if not np.any(tau):
            return tau,np.zeros_like(d)
        tr = np.exp(-tau/steps)
        result = np.zeros_like(d)
        jitter = rng.random(len(t))
        for i in range(steps):
            distance = (i+jitter)*np.minimum(t,6*self.distance)/steps
            p = o+d*distance[:,None]
            light = shade(self.scene.lib,self.fog,self.scene.ids,p,np.zeros_like(p),-1).sum(1)
            result += (tr**i*(1-tr))[:,None]*light
        # Projected irradiance / 4 approximates isotropic scattering.
        return tau,result*self.fog_color*.25

    def render(self,pose,width,spp=3,steps=6,albedo=None):
        shape = (width*9//16,width)
        o,d,_ = camera(pose,width,shape[0])
        p,n,ok,ids,t,h = self.scene.surface(o,d,with_hits=True)
        rng = np.random.default_rng(37)
        def expand(a):
            v = np.zeros_like(p)
            v[ok] = a
            return v.reshape(*shape,3)
        glow = expand(self.glow(h[ok],p[ok],d[ok]))
        spill = np.zeros_like(glow)
        if self.spill is not None and albedo is not None:
            spill = expand(shade(self.scene.lib,self.spill,self.scene.ids,p[ok],n[ok],4).sum(1))*albedo
        gloss,mirror = self.gloss(p[ok],n[ok],d[ok],h[ok],rng,spp)
        z = t.reshape(shape)
        def denoise(a):
            return blur(expand(a),z,n.reshape(*shape,3))
        tau,scatter = self.volume(o,d,np.where(ok,t,0),rng,steps)
        scatter = blur(blur(scatter.reshape(*shape,3),z),z)
        return dict(glow=glow,spill=spill,gloss=denoise(gloss),mirror=denoise(mirror),
                    scatter=scatter,tau=tau.reshape(shape))


def composite(base,fx,glow=True,gloss=True,fog=True):
    rgb = base.copy()
    if glow:
        rgb += fx["glow"]+fx.get("spill",0)
    if gloss:
        rgb += fx["gloss"]
        if glow:
            rgb += fx["mirror"]
    if fog:
        rgb = rgb*np.exp(-fx["tau"][...,None])+fx["scatter"]
    return rgb
