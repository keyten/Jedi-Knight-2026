"""Re-trace selected atlas cameras at higher resolution and look up individual hits."""
import argparse
import numpy as np
from PIL import Image
from .pipeline import WORK, PILOT, load, digest, save, center
from .review import Scene, Bsp, read_member, camera, diffuse_bounce, smooth
from .survey import material


def detail(name,number,width,spp,pixel):
    folder = WORK/name
    path = folder/f"{name}.lighting.json"
    doc = load(path)
    output = folder/"survey"
    data = load(output/"index.json")
    if not data:
        raise ValueError("Finish survey for "+name+" before rendering details")
    if not 1<=number<=len(data["views"]) or width<16 or width%16 or spp<1:
        raise ValueError("Choose a valid view, a positive multiple of 16 for width and positive spp")
    view = data["views"][number-1]
    b = Bsp(name)
    if data["lightingHash"]!=digest(path.read_bytes()) or data["bspHash"]!=digest(read_member(b._files,f"maps/{name}.bsp")):
        raise ValueError("Stale survey")
    scene = Scene(b)
    height = width*9//16
    org,d,_ = camera(view["pose"],width,height)
    xyz,n,valid,ids,depth = scene.surface(org,d)
    ids[~valid] = -1
    if pixel:
        for x,y in pixel:
            if not (0<=x<width and 0<=y<height):
                raise ValueError("Pixel outside view")
            j = y*width+x
            if not valid[j]:
                print(x,y,"sky or miss")
                continue
            nearest = sorted((float(np.linalg.norm(xyz[j]-center(l["geometry"]))),l["id"]) for l in doc["lights"])
            print(x,y,ids[j],material(b,ids[j]),"XYZ",xyz[j].round(2),"N",n[j].round(3),"near",nearest[:3])
        return
    shape = (height,width)
    rgb = scene.lighting(doc,xyz[valid],n[valid])
    indirect = diffuse_bounce(scene,doc,xyz[valid],n[valid],spp)
    def expand(a):
        image = np.zeros((len(valid),3),np.float32)
        image[valid] = a
        return image.reshape(*shape,3)
    direct = expand(sum(rgb.values()))
    pos,normal = xyz.reshape(*shape,3),n.reshape(*shape,3)
    bounce = smooth(expand(sum(indirect.values())),valid.reshape(shape),pos,normal,ids.reshape(shape))
    total = direct+bounce
    layers = np.hstack([direct,bounce,total])*8
    stem = output/view["id"]
    Image.fromarray((255*(layers/(1+layers))**(1/2.2)).astype("uint8")).save(stem.with_suffix(".png"))
    np.savez_compressed(stem.with_suffix(".npz"),xyz=pos,normal=normal,ids=ids.reshape(shape),direct=direct,
                        bounce=bounce,camera=view["pose"],lightingHash=data["lightingHash"],spp=spp)
    report = dict(view=view,spp=spp,width=width,lightingHash=data["lightingHash"],
                  objects={str(i):material(b,i) for i in np.unique(ids) if i!=-1})
    for k,a in [("direct",direct),("total",total)]:
        values = a.reshape(-1,3)[valid]@[.2126,.7152,.0722]
        report[k] = float((values<.002).mean()) if len(values) else None
    save(stem.with_suffix(".json"),report)
    print(name,number,report["direct"],report["total"])


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("map",choices=PILOT)
    p.add_argument("number",type=int)
    p.add_argument("--width",type=int,default=320)
    p.add_argument("--spp",type=int,default=12)
    p.add_argument("--pixel",type=int,nargs=2,action="append")
    a = p.parse_args()
    detail(a.map,a.number,a.width,a.spp,a.pixel)
