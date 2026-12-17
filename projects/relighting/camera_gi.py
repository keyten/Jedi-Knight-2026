"""Trace diffuse paths only from chosen cameras. No lightmaps, probes or edits."""
import argparse
import time
import numpy as np
from .pipeline import WORK, digest, load, save, validate
from .review import Bsp, Scene, camera, read_member, smooth, shade, pack_lights
from .albedo import Materials


def hemisphere(n, r2, phase):
    """Cosine-weighted hemisphere. The PDF cancels Lambert's cosine / pi."""
    axis = np.zeros_like(n)
    axis[np.arange(len(n)),np.argmin(abs(n),axis=1)] = 1
    tangent = np.cross(axis,n)
    tangent /= np.maximum(np.linalg.norm(tangent,axis=1,keepdims=True),1.e-7)
    bitangent = np.cross(n,tangent)
    return n*np.sqrt(1-r2)+(tangent*np.cos(phase)+bitangent*np.sin(phase))*np.sqrt(r2)


def paths(scene, doc, p, n, spp, depth, seed, colored=None, packed=None):
    """Reuse each path for neutral and RGB transport, with identical visibility."""
    result = np.zeros((depth,len(p),3),np.float32)
    if depth==0 or not len(p):
        return result
    rng = np.random.default_rng(seed)
    phase = rng.random((len(p),1))
    jitter = rng.random((len(p),1))
    local = pack_lights(doc,"indirect") if packed is None else packed
    for sample in range(spp):
        throughput = np.ones_like(p)
        live = np.arange(len(p))
        q,normal = p,n
        for order in range(depth):
            if order==0:
                r2,angle = (sample+jitter)/spp,phase+sample*.61803398875
            else:
                r2,angle = rng.random((2,len(live),1))
            d = hemisphere(normal,r2,2*np.pi*angle)
            if colored is None:
                q,normal,ok,_,_ = scene.surface(q+.4*normal,d)
            else:
                q,normal,ok,_,_,hit = scene.surface(q+.4*normal,d,with_hits=True)
            live,q,normal = live[ok],q[ok],normal[ok]
            if not len(live):
                break
            if scene.has_sky:
                incoming = sum(scene.lighting(doc,q,normal,4,"indirect",1,local).values())
            else:
                incoming = shade(scene.lib,local,scene.ids,q,normal,1).sum(1)
            result[order,live] += incoming/spp
            if colored is not None:
                throughput = throughput[ok]*scene.materials.sample(hit[ok],q)
                colored[order,live] += throughput*incoming/spp
    return result


def trace(scene,doc,pose,width,spp,depth,seed,packed=None,sky_samples=10):
    shape = (width*9//16,width)
    org,d,_ = camera(pose,width,shape[0])
    xyz,n,valid,ids,t,hit = scene.surface(org,d,with_hits=True)
    if not valid.any():
        raise ValueError("Camera sees no receiving geometry")
    p,normal = xyz[valid],n[valid]
    layers = np.zeros((depth+1,len(valid),3),np.float32)
    direct,indirect = (None,None) if packed is None else packed
    layers[0,valid] = sum(scene.lighting(doc,p,normal,limit=sky_samples,packed=direct).values())
    colored = None
    extra = {}
    if scene.materials is not None:
        colored = np.zeros((depth,len(p),3),np.float32)
        albedo = np.zeros_like(layers[0])
        footprint = t[valid]*(2*np.tan(np.radians(40))/width)
        albedo[valid] = scene.materials.sample(hit[valid],p,footprint)
        extra["reflectance"] = albedo.reshape(*shape,3)
    layers[1:,valid] = paths(scene,doc,p,normal,spp,depth,seed,colored,indirect)
    if colored is not None:
        rgb = np.zeros_like(layers)
        rgb[0] = layers[0]
        rgb[1:,valid] = colored
        extra["transport"] = rgb.reshape(depth+1,*shape,3)
    valid,ids = valid.reshape(shape),ids.reshape(shape)
    layers = layers.reshape(depth+1,*shape,3)
    for stack in [layers]+([extra["transport"]] if colored is not None else []):
        for layer in stack[1:]:
            layer[:] = smooth(layer,valid,xyz.reshape(*shape,3),n.reshape(*shape,3),ids)
        if not np.isfinite(stack).all() or np.min(stack)<0:
            raise ValueError("Invalid irradiance")
    return layers,valid,extra


def metrics(layers,valid,albedo=.36):
    total = np.zeros((int(valid.sum()),3))
    stats = []
    for order,layer in enumerate(layers):
        total += layer[valid]*albedo**order
        y = total@[.2126,.7152,.0722]
        stats.append(dict(bounces=order,dark=float((y<.002).mean()),median=float(np.median(y))))
    return stats


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("map")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--views",type=int,nargs="+")
    group.add_argument("--pose",type=float,nargs=5,metavar=("X","Y","Z","YAW","PITCH"))
    parser.add_argument("--width",type=int,default=160)
    parser.add_argument("--spp",type=int,default=8)
    parser.add_argument("--bounces",type=int,default=3)
    parser.add_argument("--seed",type=int,default=17)
    parser.add_argument("--neutral",action="store_true",help="Skip texture loading and RGB transport")
    args = parser.parse_args()
    if args.width<16 or args.width%16 or args.spp<1 or not 0<=args.bounces<=8:
        parser.error("Choose width divisible by 16, positive spp and 0 to 8 bounces")
    start = time.perf_counter()
    folder = WORK/args.map
    path = folder/f"{args.map}.lighting.json"
    doc = load(path)
    validate(doc)
    key = digest(path.read_bytes())
    if args.views:
        atlas = load(folder/"survey/index.json")
        if not atlas or atlas["bspHash"]!=doc["bspHash"]:
            parser.error("No matching survey. Use --pose instead.")
        poses = {int(v["id"]):v["pose"] for v in atlas["views"]}
        if not set(args.views)<=poses.keys():
            parser.error("Unknown camera number")
        cameras = {f"{i:03}":poses[i] for i in args.views}
    else:
        cameras = {"custom":args.pose}
    b = Bsp(args.map)
    if digest(read_member(b._files,f"maps/{args.map}.bsp"))!=doc["bspHash"]:
        raise ValueError("BSP mismatch")
    scene = Scene(b,None if args.neutral else Materials())
    output = folder/"camera-gi"
    output.mkdir(exist_ok=True)
    setup = round(time.perf_counter()-start,2)
    print("Scene",setup,flush=True)
    views = []
    for name,pose in cameras.items():
        start = time.perf_counter()
        layers,valid,extra = trace(scene,doc,pose,args.width,args.spp,args.bounces,args.seed)
        seconds = round(time.perf_counter()-start,2)
        info = dict(id=name,pose=pose,seconds=seconds,stats=metrics(layers,valid))
        if extra:
            info["materialStats"] = metrics(extra["transport"],valid,1)
            print("RGB",name,[round(v["dark"]*100,2) for v in info["materialStats"]],flush=True)
        views.append(info)
        np.savez_compressed(output/(name+".npz"),layers=layers,valid=valid,pose=pose,
                            lightingHash=key,spp=args.spp,seed=args.seed,**extra)
        print(name,seconds,[round(v["dark"]*100,2) for v in info["stats"]],flush=True)
    if scene.materials is not None:
        save(output/"materials.json",scene.materials.report())
    save(output/"index.json",dict(map=args.map,setup=setup,lightingHash=key,views=views,materials=not args.neutral,
         width=args.width,spp=args.spp,seed=args.seed,albedo=.36,bounces=args.bounces))


if __name__=="__main__":
    main()
