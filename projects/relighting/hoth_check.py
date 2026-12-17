"""Direct-light scan of frozen review cameras, with readable paired contact sheets."""
from PIL import Image, ImageDraw
import numpy as np
from .review import Bsp, Scene, camera
from .hoth3 import F, BASE
from .pipeline import load, save, digest


def scan():
    path = F/"hoth3.lighting.json"
    doc = load(path)
    scene = Scene(Bsp("hoth3"))
    views = load(BASE/"survey/index.json")["views"]
    w,h = 112,63
    for j,v in enumerate(views):
        if j%36==0:
            page = Image.new("RGB",(4*w*2,9*(h+15)),"#15202b")
        o,d,_ = camera(v["pose"],w,h)
        p,n,ok,_,_ = scene.surface(o,d)
        rgb = np.zeros_like(n)
        rgb[ok] = sum(scene.lighting(doc,p[ok],n[ok]).values())
        y = rgb[ok]@[.2126,.7152,.0722]
        v.update(after=float((y<.002).mean()),hot=float((y>1).mean()),median=float(np.median(y)))
        x,r = j%4*w*2,j%36//4*(h+15)
        ImageDraw.Draw(page).text((x,r),f'{j+1:03}    {v["dark"]:.0%}  >  {v["after"]:.0%}',fill="white")
        with Image.open(BASE/"survey"/f"{j//24+1:02}.png") as im:
            a,b=j%3*328+160,j%24//3*112+18
            page.paste(im.crop((a,b,a+160,b+90)).resize((w,h)),(x,r+15))
        im = (255*(8*rgb/(1+8*rgb))**(1/2.2)).reshape(h,w,3)
        page.paste(Image.fromarray(im.astype("uint8")),(x+w,r+15))
        if j%36==35 or j==len(views)-1:
            page.save(F/"art"/f"pass-{j//36}.png")
    save(F/"art/scan.json",dict(hash=digest(path.read_bytes()),views=views))
    print(sum(v["after"]>.9 for v in views),[v["id"] for v in views if v["after"]>.9])


if __name__=="__main__":
    scan()
