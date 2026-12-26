"""Validate probe pairs and render a same-exposure contact sheet for the cap fix."""
import csv
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .tube_caps import CAPS, OFFSET, OUT, probes


def read(phase):
    home = OUT/("caps"+phase)/"home/TubeReview"
    log = (home/"qconsole.log").read_text(errors="replace")
    if "STAGE07_DONE" not in log:
        raise ValueError("incomplete run")
    found = re.findall(r"Grid probe \((.*?)\) legacy=\S+ L2=(\S+) .*?support=(\S+) .*?status=(\S+)",log)
    track = probes()
    expected = [[x,y,z+h] for x,y,z in CAPS for h in (1,1+OFFSET if phase=="fixed" else -16)]+track
    if len(found) != len(expected)+6:
        raise ValueError(len(found))
    for point,item in zip(expected,found):
        np.testing.assert_allclose(np.fromstring(item[0],sep=" "),point,atol=.005)
    if any(p[3]!="accepted" for p in found[16:16+len(track)+2]):
        raise ValueError("lost recess support")
    return home/"screenshots", found


def report():
    a,old = read("before")
    b,new = read("fixed")
    if old[:16:2] != new[:16:2] or old[16:] != new[16:]:
        raise ValueError("probe values changed at fixed locations")
    with (OUT/"caps.csv").open("w",newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["originX","originY","originZ","beforeL2","beforeSupport","beforeStatus",
                         "afterL2","afterSupport","afterStatus"])
        for j,p in enumerate(CAPS):
            if new[j*2+1][3]!="accepted":
                raise ValueError(p)
            writer.writerow([*p,*old[j*2][1:],*new[j*2+1][1:]])
    font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf",22)
    detail = Image.new("RGB",(1440,784),"#14181e")
    for page,order in enumerate(([0,1],[2,4],[3,5])):
        sheet = Image.new("RGB",(1920,1168),"#14181e")
        draw = ImageDraw.Draw(sheet)
        for row,i in enumerate(order):
            imgs = [Image.open(root/f"t1_fatal-{i}.tga").convert("RGB") for root in (a,b)]
            delta = np.asarray(imgs[1],float)-np.asarray(imgs[0],float)
            dy = delta@np.array([.2126,.7152,.0722])
            print(i, "mean absolute RGB",abs(delta).mean(),"brighter/darker >5",int((dy>5).sum()),int((dy< -5).sum()))
            for j,img in enumerate(imgs):
                x,y = j*960,row*584
                label = ("До" if not j else "После")+"   /   Ниша "+str((124,189)[row])
                draw.text((x+18,y+6),label,font=font,fill="white")
                sheet.paste(img,(x,y+44))
                if page==0:
                    # Original cameras. Use the same crop and scale for each pair.
                    tile = img.crop((55,285,415,459)).resize((720,348),Image.Resampling.LANCZOS)
                    ImageDraw.Draw(detail).text((j*720+14,row*392+6),label,font=font,fill="white")
                    detail.paste(tile,(j*720,row*392+44))
        sheet.save(OUT/f"caps-{page}.png")
    detail.save(OUT/"caps-detail.png")


if __name__ == "__main__":
    report()
