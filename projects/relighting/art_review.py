"""Fixed-camera material and effects pass over a survey, separate from the direct atlas."""
import argparse
import time
import numpy as np
from PIL import Image, ImageDraw
from .pipeline import WORK, load, save, digest, validate, read_member
from .camera_gi import Bsp, Scene, Materials, trace, metrics
from .appearance import Appearance, composite, blur
from .review import pack_lights, camera, sky_radiance


def tone(x):
    return (255*(8*x/(1+8*x))**(1/2.2)).clip(0,255).astype("uint8")


def inspect(scene,doc,fx,v,width,spp,bounces,output,packed=None,sky_samples=10):
    _,ok,extra = trace(scene,doc,v["pose"],width,spp,bounces,17,packed,sky_samples)
    layers = extra["transport"]
    if spp<=4:
        o,d,_ = camera(v["pose"],width,width*9//16)
        _,n,_,_,z = scene.surface(o,d)
        for layer in layers[1:]:
            for _ in range(3):
                layer[:] = blur(layer,z.reshape(ok.shape),n.reshape(*ok.shape,3))
    base = layers.sum(0)*extra["reflectance"]
    if scene.has_sky and not ok.all():
        # A black placeholder for sky would bias the exposure meter on rooftops.
        o,d,_ = camera(v["pose"],width,width*9//16)
        hits,_ = scene.cast(o,d[~ok.ravel()])
        base[~ok] = ((hits>=0)&scene.sky[hits])[:,None]*sky_radiance(doc["sky"],d[~ok.ravel()])
    effects = fx.render(v["pose"],width,2,5,extra["reflectance"])
    final = composite(base,effects)
    if not np.isfinite(final).all() or np.min(final)<0:
        raise ValueError(v["id"])
    def y(a):
        return a[ok]@[.2126,.7152,.0722]
    report = dict(id=v["id"],pose=v["pose"],illumination=metrics(layers,ok,1),
                  median=float(np.median(y(base))),bright=float((y(base)>1).mean()),
                  p95=float(np.percentile(y(base),95)),emissive=float((y(effects["glow"])>.01).mean()),
                  gloss=float(y(effects["gloss"]+effects["mirror"]).mean()),
                  scatter=float(y(effects["scatter"]).mean()),finalMedian=float(np.median(y(final))))
    np.savez_compressed(output/(v["id"]+".npz"),base=base.astype("f"),valid=ok,
                        **{k:a.astype("f") for k,a in effects.items()})
    return report,tone(final)


def scan(name,width=96,spp=3,bounces=2,label="art3",source=None,views=None,pose=None,sky_samples=10,prepared=None):
    if width<16 or width%16 or spp<1 or not 0<=bounces<=8:
        raise ValueError("Positive spp, width divisible by 16, 0-8 bounces required")
    f = WORK/name
    folder = f/label
    folder.mkdir(exist_ok=True)
    path = source or f/(name+".lighting.json")
    doc = load(path)
    validate(doc)
    atlas = load(f/"survey/index.json") if pose is None else dict(
        bspHash=doc["bspHash"],views=[dict(id="custom",pose=pose)])
    if views:
        by_id = {int(v["id"]):v for v in atlas["views"]}
        atlas["views"] = [by_id[i] for i in views]
    b = prepared[0] if prepared else Bsp(name)
    assert digest(read_member(b._files,"maps/"+name+".bsp"))==atlas["bspHash"]==doc["bspHash"]
    scene = prepared[1] if prepared else Scene(b,Materials())
    fx = Appearance(b,scene,doc)
    if name=="hoth3":
        from .hoth_sources import control_lamps
        owned = {l["owner"].get("surface") for l in doc["lights"]}
        residual = [l for l in control_lamps(b,fx) if l["owner"]["surface"] not in owned]
        fx.spill = pack_lights(dict(lights=residual),"direct")
        save(folder/"optional.json",residual)
    print("Glow",len(fx.maps),"fog",fx.distance,flush=True)
    start = time.perf_counter()
    reports = []
    packed = pack_lights(doc,"direct"),pack_lights(doc,"indirect")
    h = width*9//16
    for i,v in enumerate(atlas["views"]):
        if i%24==0:
            rows = min(6,(len(atlas["views"])-i+3)//4)
            sheet = Image.new("RGB",(4*(2*width+4),rows*(2*h+17)),"#101820")
        row,rgb = inspect(scene,doc,fx,v,width,spp,bounces,folder,packed,sky_samples)
        reports.append(row)
        x,y = i%4*(2*width+4),i%24//4*(2*h+17)
        ImageDraw.Draw(sheet).text((x,y),v["id"]+"    "+str(round(row["illumination"][-1]["dark"]*100))+"%",fill="white")
        sheet.paste(Image.fromarray(rgb).resize((2*width,2*h)),(x,y+16))
        if i%24==23 or i==len(atlas["views"])-1:
            sheet.save(folder/f"sheet-{i//24}.png")
            print(i+1,round(time.perf_counter()-start),flush=True)
    save(folder/"index.json",dict(map=name,lightingHash=digest(path.read_bytes()),views=reports,
         width=width,spp=spp,bounces=bounces,skySamples=sky_samples,fogDistance=fx.distance if np.isfinite(fx.distance) else None))


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("map")
    p.add_argument("--width",type=int,default=96)
    p.add_argument("--spp",type=int,default=3)
    p.add_argument("--bounces",type=int,default=2)
    selection = p.add_mutually_exclusive_group()
    selection.add_argument("--views",nargs="+",type=int)
    selection.add_argument("--pose",nargs=5,type=float)
    args = p.parse_args()
    scan(args.map,args.width,args.spp,args.bounces,label="selected" if args.views or args.pose else "art3",
         views=args.views,pose=args.pose)
