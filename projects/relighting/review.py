"""Low-resolution, neutral, ray-traced BSP review. No baked lighting in the forward pass."""
import argparse
import ctypes
import os

os.environ.setdefault("OMP_NUM_THREADS","4")
import numpy as np
from PIL import Image, ImageDraw

from tools.rend2.relight_probe.bspdata import (Bsp, SURF_SKY, CONTENTS_TRANSLUCENT,
                                              md3_surfaces, entity_transform, read_member)
from tools.rend2.relight_probe.fixtures import surface_samples
from .pipeline import WORK, PILOT, load, save, center, validate, digest, area, to_ltc

SOURCES = ("model","shader","manual")
LAYERS = ("sky",)+SOURCES


def sky_radiance(sky,d):
    """Linear diffuse environment. Dome is horizontal irradiance divided by pi.

    Normalize the upper hemisphere by 2 integral_0^1 profile(z) z dz.
    Below the horizon continue the horizon colour for the visible backdrop only.
    Direct sunlight is a separate emitter.
    """
    z = np.clip(np.asarray(d)[...,2],0.,1.)
    if sky["state"]=="overcast":
        factor = (1+2*z)*(3/7)
    elif sky["state"]=="sunny":
        factor = 1.4-.6*z
    else:
        factor = np.ones_like(z)
    return np.asarray(factor)[...,None]*np.asarray(sky["dome"])


def native():
    lib = ctypes.CDLL(str(WORK/"trace.dll"))
    f = np.ctypeslib.ndpointer(np.float32,flags="C_CONTIGUOUS")
    idx = np.ctypeslib.ndpointer(np.int32,flags="C_CONTIGUOUS")
    lib.scene.argtypes = [ctypes.c_int,f]
    lib.cast.argtypes = [ctypes.c_int,f,f,idx,f]
    lib.shade.argtypes = [ctypes.c_int,f,f,ctypes.c_int,f,idx,ctypes.c_int,f]
    lib.scene.restype = lib.cast.restype = lib.shade.restype = None
    return lib


def pack_lights(doc,channel):
    rows = []
    for l in doc["lights"]:
        if not l["channels"][channel] or l["mode"]!="static":
            continue
        g = l["geometry"]
        kind = ("rect","line","point","spot").index(g["type"])
        direction = g.get("direction",[0,0,0])
        right = up = [0,0,0]
        if kind<2:
            x = to_ltc(l)
            color = x["intensity"]*np.asarray(l["color"])
            if kind==0:
                right,up = x["right"],x["up"]
                w,h = x["halfWidth"],x["halfHeight"]
            else:
                edge = np.subtract(g["end"],g["start"])
                length = np.linalg.norm(edge)
                right,w,h = edge/length,length/2,g["radius"]
            radius = x.get("range",0)
            if radius<=0:
                radius = max(2*max(w,h)+16,np.sqrt(area(g)*max(.05,max(color))/.01))
            radius = np.clip(radius,16,8192)
        else:
            # Point and spot are not in the legacy area-light adapter.
            color = np.asarray(l["color"])*(l["flux"]*512/np.pi)
            w,h = 0,max(8,g["radius"])
            radius = 650*min(3,np.sqrt(l["flux"]))
        source = l["source"] if l["source"] in SOURCES else "manual"
        rows.append([*center(g),*right,*up,*direction,*color,radius,w,h,kind,
                     -2-l["owner"].get("entity",-1),SOURCES.index(source),
                     np.cos(np.radians(g.get("coneDegrees",90)/2)),radius+np.hypot(w,h) if kind<2 else radius])
    return np.asarray(rows,np.float32).reshape(-1,23)


def shade(lib,lights,ids,p,n,shadows):
    result = np.zeros((len(p),3,3),np.float32)
    lib.shade(len(p),np.ascontiguousarray(p,np.float32),np.ascontiguousarray(n,np.float32),
              len(lights),lights,ids,shadows,result)
    return result


class Scene:
    def __init__(self,b,materials=None):
        self.materials = materials
        self.lib = native()
        mesh,ids,sky = [],[],[]
        def add(t,id_,is_sky=False):
            mesh.append(t)
            ids.extend([id_]*len(t))
            sky.extend([is_sky]*len(t))
        for i in range(b.world_first,b.world_first+b.world_surface_count):
            si = b.surfs[i]["shader"]
            if b.shader_sflags[si]&0x02000000:  # SURF_FORCESIGHT, normal play
                continue
            is_sky = bool(b.shader_sflags[si]&SURF_SKY)
            # Vjun's security glass is alpha blended and nonopaque but lacks CONTENTS_TRANSLUCENT.
            if b.shader_names[si]=="textures/common/glass_security_thex":
                continue
            # The first pass draws solid lava even though the liquid brush is translucent.
            lava = b.shader_names[si] in ("textures/taspir/ore_lightemitting",
                                         "textures/taspir/ore_lightemitting_lavapool")
            if not is_sky and (b.shader_nodraw(si) or (b.shader_cflags[si]&CONTENTS_TRANSLUCENT and not lava)):
                continue
            geo = surface_samples(b,i)
            if geo:
                add(geo[0],i,is_sky)
                if materials is not None:
                    uv = (b.patch_triangles(i,field="st") if b.surfs[i]["type"]==2
                          else b.verts["st"][b.surface_triangles(i)])
                    materials.add(b.shader_names[si],uv)
        cache = {}
        for i,e in enumerate(b.entities):
            k = e["keys"]
            path = k.get("model","").lower().replace("\\","/")
            if k.get("classname")!="misc_model_static" or not path.endswith(".md3") or path not in b._files:
                continue
            if path not in cache:
                cache[path] = md3_surfaces(read_member(b._files,path),with_uv=True)
            m,o = entity_transform(k)
            for shader,t,uv in cache[path]:
                if "minelamp" not in shader and "glass" not in shader:
                    add(t@m.T+o,-i-2)
                    if materials is not None:
                        materials.add(shader,uv)
        tri = np.ascontiguousarray(np.concatenate(mesh),np.float32)
        self.lib.scene(len(tri),tri)
        n = np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
        self.normal = n/np.maximum(np.linalg.norm(n,axis=1,keepdims=True),1.e-7)
        self.ids = np.array(ids,np.int32)
        self.sky = np.array(sky)
        self.has_sky = any(sky)
        if self.has_sky:
            verts = tri[self.sky].reshape(-1,3).astype(float)
            self.sky_center = (verts.min(0)+verts.max(0))/2
            self.sky_radius = np.linalg.norm(verts-self.sky_center,axis=1).max()+1
        self.origins = tri[:,0]
        if materials is not None:
            materials.finish(tri,b)

    def cast(self,p,d,limit=65536.):
        p,d = np.broadcast_arrays(p,d)
        t = np.broadcast_to(limit,len(p)).astype(np.float32,copy=True)
        hit = np.empty(len(t),np.int32)
        self.lib.cast(len(t),np.ascontiguousarray(p,np.float32),np.ascontiguousarray(d,np.float32),hit,t)
        return hit,t

    def surface(self,p,d,with_hits=False):
        hit,t = self.cast(p,d)
        n = self.normal[hit]
        n[np.sum(n*d,axis=1)>0] *= -1
        good = (hit>=0)&~self.sky[hit]
        surface = p+t[:,None]*d,n,good,np.where(hit>=0,self.ids[hit],-1),t
        return (*surface,hit) if with_hits else surface

    def sky_visible(self,p,d):
        # Cull only rays that cannot intersect the bounding sphere of all sky triangles.
        offset = self.sky_center-p
        delta = offset-np.maximum(offset@d,0)[:,None]*d/np.dot(d,d)
        possible = (delta*delta).sum(1)<=self.sky_radius**2
        if possible.any():
            hit,_ = self.cast(p[possible],d)
            possible[possible] = (hit>=0)&self.sky[hit]
        return possible

    def lighting(self,doc,p,n,limit=10,channel="direct",shadows=4,packed=None):
        groups = {s:np.zeros_like(p,dtype=float) for s in ("sky","model","shader","manual")}
        if not len(p):
            return groups
        local = shade(self.lib,pack_lights(doc,channel) if packed is None else packed,self.ids,p,n,shadows)
        for k,src in enumerate(SOURCES):
            groups[src] = local[:,k]
        p = p+.35*n
        groups["sky"] = self.skylight(doc["sky"],p,n,limit)
        return groups

    def skylight(self,sky,p,n,limit):
        result = np.zeros_like(p,dtype=float)
        if not self.has_sky or not len(p):
            return result
        if any(sky["dome"]):
            for i in range(limit):
                z = (i+.5)/limit
                a = i*2.399963
                d = np.array([np.cos(a)*np.sqrt(1-z*z),np.sin(a)*np.sqrt(1-z*z),z])
                weight = self.sky_visible(p,d)*np.maximum(n@d,0)*2/limit
                result += weight[:,None]*sky_radiance(sky,d)
        if sky["sun"]:
            d = np.array(sky["sun"]["direction"])
            result += (self.sky_visible(p,d)*np.maximum(n@d,0))[:,None]*sky["sun"]["color"]
        return result


def diffuse_bounce(scene,doc,p,n,spp=12):
    """Cosine-weighted stratified first bounce; keep source components independent."""
    rng = np.random.default_rng(17)
    result = {key:np.zeros_like(p,dtype=np.float32) for key in LAYERS}
    if not len(p):
        return result
    axis = np.zeros_like(n)
    axis[np.arange(len(n)),np.argmin(abs(n),axis=1)] = 1
    tangent = np.cross(axis,n)
    tangent /= np.maximum(np.linalg.norm(tangent,axis=1,keepdims=True),1.e-7)
    bitangent = np.cross(n,tangent)
    phase = rng.random((len(p),1))
    jitter = rng.random((len(p),1))
    for i in range(spp):
        r2 = (i+jitter)/spp
        angle = 2*np.pi*(phase+i*.61803398875)
        d = n*np.sqrt(1-r2)+(tangent*np.cos(angle)+bitangent*np.sin(angle))*np.sqrt(r2)
        q,qn,ok,_,_ = scene.surface(p+.4*n,d)
        incoming = scene.lighting(doc,q[ok],qn[ok],4,"indirect",1)
        for key in LAYERS:
            result[key][ok] += (.36/spp)*incoming[key]
    return result


def smooth(image,valid,xyz,normals,ids):
    """Separable edge-aware filtering confined to the same receiving surface."""
    for step in (1,2,4):
        for axis in (0,1):
            total = image*2
            weights = np.full(valid.shape,2.,np.float32)
            for sign in (-1,1):
                shift = sign*step
                def move(a):
                    return np.roll(a,shift,axis=axis)
                keep = valid & move(valid) & (ids==move(ids))
                keep &= (normals*move(normals)).sum(-1)>.96
                keep &= np.linalg.norm(xyz-move(xyz),axis=-1)<12*step
                boundary = slice(0,step) if sign>0 else slice(-step,None)
                keep.swapaxes(0,axis)[boundary] = False
                total += move(image)*keep[...,None]
                weights += keep
            image = total/weights[...,None]
    return image


def camera(pose,w,h):
    x,y,z,yaw,pitch = pose
    a,b = np.radians([yaw,pitch])
    f = np.array([np.cos(a)*np.cos(b),np.sin(a)*np.cos(b),-np.sin(b)])
    r = np.array([np.sin(a),-np.cos(a),0])
    up = np.cross(r,f)
    row,col = np.indices((h,w))
    scale = np.tan(np.radians(40))/w
    d = f+scale*((2*col+1-w)[...,None]*r+(h-2*row-1)[...,None]*up)
    d = d.reshape(-1,3)
    return np.array([x,y,z]),d/np.linalg.norm(d,axis=1,keepdims=True),np.stack([r,up,f])


def review(name,width=256,spp=12):
    folder = WORK/name
    path = folder/f"{name}.lighting.json"
    doc = load(path)
    lighting_hash = digest(path.read_bytes())
    validate(doc)
    b = Bsp(name)
    assert digest(read_member(b._files,f"maps/{name}.bsp"))==doc["bspHash"]
    scene = Scene(b)
    # Six directional samples per waypoint cell, for inspecting light around moving receivers.
    zones = load(folder/"coverage.json",{})
    if zones:
        axes6 = np.vstack([np.eye(3),-np.eye(3)])
        samples = np.array([z["camera"] for z in zones.values()])+[0,0,32]
        points = np.repeat(samples,6,axis=0)
        faces = np.tile(axes6,(len(samples),1))
        rgb = scene.lighting(doc,points,faces,channel="objects")
        rgb["bounce"] = sum(diffuse_bounce(scene,doc,points,faces,max(spp,32)).values())
        save(folder/"probes.json",dict(positions=samples,zones=list(zones),directions=axes6,
             lightingHash=lighting_hash,**{k:v.reshape(-1,6,3) for k,v in rgb.items()}))
    poses = load(folder/"cameras.json",PILOT[name])
    w,h = width,width*9//16
    sheet = Image.new("RGB",(w*6,(h+20)*len(poses)))
    stats = []
    for i,pose in enumerate(poses):
        org,d,axes = camera(pose,w,h)
        pos,n,valid,ids,depth = scene.surface(org,d)
        p = pos[valid]
        normal = n[valid]
        groups = scene.lighting(doc,p,normal)
        bounce = diffuse_bounce(scene,doc,p,normal,spp)
        arrays = {}
        for key in LAYERS:
            for prefix,values in [("",groups[key]),("bounce_",bounce[key])]:
                color = np.zeros((h*w,3),np.float32)
                color[valid] = values
                arrays[prefix+key] = color.reshape(h,w,3)
        packed = smooth(np.concatenate([arrays["bounce_"+k] for k in LAYERS],axis=-1),
                        valid.reshape(h,w),pos.reshape(h,w,3),n.reshape(h,w,3),ids.reshape(h,w))
        for key,layer in zip(LAYERS,np.split(packed,len(LAYERS),axis=-1)):
            arrays["bounce_"+key] = layer
        arrays["bounce"] = sum(arrays["bounce_"+k] for k in LAYERS)
        arrays["total"] = sum(arrays[k] for k in LAYERS)+arrays["bounce"]
        groups.update(bounce=arrays["bounce"].reshape(-1,3)[valid],total=arrays["total"].reshape(-1,3)[valid])
        np.savez_compressed(folder/f"view-{i}.npz",**arrays,spp=spp,xyz=pos.reshape(h,w,3).astype("f"),
            normal=n.reshape(h,w,3),ids=ids.reshape(h,w),distance=depth.reshape(h,w),
            valid=valid.reshape(h,w),camera=pose,axes=axes,fov_x=80,bspHash=doc["bspHash"],lightingHash=lighting_hash)
        for col,layer in enumerate(("sky","model","shader","manual","bounce","total")):
            x,y = col*w,i*(h+20)
            im = arrays[layer]
            sheet.paste(Image.fromarray((255*(im/(1+im))**(1/2.2)).astype("uint8")),(x,y+20))
            ImageDraw.Draw(sheet).text((x+4,y+3),f"{i}  {layer}",fill="white")
        stats.append(dict(camera=pose,hitPixels=int(valid.sum()),visibleIds=np.unique(ids[valid]),
                          means={k:float(g.mean()) if len(g) else 0 for k,g in groups.items()}))
        print(name,i,stats[-1]["means"],flush=True)
    sheet.save(folder/"review.png")
    save(folder/"views.json",stats)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("map",choices=list(PILOT))
    parser.add_argument("--width",type=int,default=256)
    parser.add_argument("--spp",type=int,default=12)
    args = parser.parse_args()
    if args.spp<1 or args.width<16:
        parser.error("need at least one sample and 16 pixels")
    review(args.map,args.width,args.spp)
