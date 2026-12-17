"""Fixed-exposure direct-light comparison of stock proposals, grouped proposals and authored lists."""
import argparse
import numpy as np
from PIL import Image,ImageDraw

from .pipeline import WORK, Bsp, load, save, compose, validate, digest, read_member
from .review import Scene, shade, pack_lights, camera
from .art_review import tone


def detail(name,views):
    """Paired material checks with identical camera samples and exposure."""
    from .art_review import inspect,Appearance,Materials
    root = WORK/name
    out = root/"panels"
    atlas = load(root/"survey/index.json")
    b = Bsp(name)
    scene = Scene(b,Materials())
    docs = [compose(load(root/"inventory.json"),[]),
            load(out/(name+".lighting.json")),load(root/(name+".lighting.json"))]
    sheet = Image.new("RGB",(3*256,len(views)*164),"#122034")
    for col,doc in enumerate(docs):
        validate(doc)
        if digest(read_member(b._files,f"maps/{name}.bsp"))!=doc["bspHash"] or doc["bspHash"]!=atlas["bspHash"]:
            raise ValueError("Different BSP")
        fx = Appearance(b,scene,doc)
        dest = out/("check"+str(col))
        dest.mkdir(exist_ok=True)
        for i,j in enumerate(views):
            v = atlas["views"][j-1]
            row,rgb = inspect(scene,doc,fx,v,64,2,2,dest)
            x,y = col*256,i*164
            sheet.paste(Image.fromarray(rgb).resize((256,144)),(x,y+19))
            caption = ["Initial","Grouped","Authored"][col]
            ImageDraw.Draw(sheet).text((x+6,y),f"{j:03}   {caption}    {row['illumination'][-1]['dark']:.1%}")
    sheet.save(out/"check.png")


def isolate(name,width=48):
    """Swap only covered shader families in the authored list."""
    root = WORK/name
    out = root/"panels"
    report = load(out/"comparison.json")
    panel = load(out/"candidates.json")
    keys = {l["owner"]["shader"] for l in panel}
    doc = load(root/(name+".lighting.json"))
    kept = [l for l in doc["lights"] if l["owner"].get("shader") not in keys]
    combined = dict(doc,lights=kept+panel)
    validate(combined)
    b = Bsp(name)
    if digest(read_member(b._files,f"maps/{name}.bsp"))!=doc["bspHash"]:
        raise ValueError("Different BSP")
    scene = Scene(b)
    pack = pack_lights(combined,"direct")
    height = width*9//16
    for v in report["views"]:
        o,d,_ = camera(v["pose"],width,height)
        p,n,valid,_,_ = scene.surface(o,d)
        p,n = p[valid],n[valid]
        rgb = shade(scene.lib,pack,scene.ids,p,n,4).sum(1)+scene.skylight(doc["sky"],p+.35*n,n,8)
        y = rgb@[.2126,.7152,.0722]
        v["hybrid"] = dict(dark=float(np.mean(y<.002)),median=float(np.median(y)),p95=float(np.percentile(y,95)))
        image = np.zeros_like(d)
        image[valid] = rgb*.36
        Image.fromarray(tone(image.reshape(height,width,3))).save(out/(v["id"]+"-hybrid.png"))
    values = [v["hybrid"]["dark"] for v in report["views"]]
    report["summary"]["hybrid"] = dict(lights=len(combined["lights"]),dark=np.mean(values),
                                      overHalf=sum(v>.5 for v in values))
    save(out/"comparison.json",report)
    print(name,report["summary"]["hybrid"],flush=True)


def check(name,width=48):
    root = WORK/name
    out = root/"panels"
    atlas = load(root/"survey/index.json")
    docs = [compose(load(root/"inventory.json"),[]),
            load(out/(name+".lighting.json")),load(root/(name+".lighting.json"))]
    b = Bsp(name)
    raw = read_member(b._files,f"maps/{name}.bsp")
    for doc in docs:
        validate(doc)
        if doc["bspHash"]!=atlas["bspHash"] or digest(raw)!=doc["bspHash"]:
            raise ValueError("Different BSP")
    scene = Scene(b)
    packs = [pack_lights(doc,"direct") for doc in docs]
    rows = []
    height = width*9//16
    for v in atlas["views"]:
        o,d,_ = camera(v["pose"],width,height)
        p,n,valid,_,_ = scene.surface(o,d)
        p,n = p[valid],n[valid]
        if not len(p):
            raise ValueError(v["id"])
        sky = scene.skylight(docs[1]["sky"],p+.35*n,n,8)
        pixels,stats = [],[]
        for group in packs:
            rgb = shade(scene.lib,group,scene.ids,p,n,4).sum(1)+sky
            y = rgb@[.2126,.7152,.0722]
            stats.append(dict(dark=float(np.mean(y<.002)),median=float(np.median(y)),p95=float(np.percentile(y,95))))
            image = np.zeros_like(d)
            image[valid] = rgb*.36
            pixels.append(tone(image.reshape(height,width,3)))
        row = dict(id=v["id"],pose=v["pose"],initial=stats[0],grouped=stats[1],authored=stats[2])
        row["difference"] = stats[1]["dark"]-stats[2]["dark"]
        rows.append(row)
        Image.fromarray(np.concatenate(pixels,axis=1)).save(out/(v["id"]+".png"))
    summary = {k:dict(lights=len(doc["lights"]),dark=np.mean([r[k]["dark"] for r in rows]),
                      overHalf=sum(r[k]["dark"]>.5 for r in rows))
               for k,doc in zip(("initial","grouped","authored"),docs)}
    save(out/"comparison.json",dict(map=name,summary=summary,views=rows))
    print(name,summary,flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("maps",nargs="+")
    parser.add_argument("--views",type=int,nargs="+")
    parser.add_argument("--isolate",action="store_true")
    args = parser.parse_args()
    for name in args.maps:
        if args.isolate:
            isolate(name)
        elif args.views:
            detail(name,args.views)
        else:
            check(name)
