"""Check the engine's actual decisions, separately from the appearance of the BSP."""
import csv
import json
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .tube_recess import DEST, OUT, VIEWS, TRACK, probes


def collect(key):
    folder = OUT/("bay"+key)/"home/TubeReview"
    log = (folder/"qconsole.log").read_text(errors="replace")
    if "STAGE07_DONE" not in log:
        raise ValueError("unfinished capture")
    matches = re.findall(r"Grid probe \((.*?)\) legacy=\S+ L2=(\S+) .*?support=(\S+) .*?status=(\S+)",log)
    points = probes()+[p[:3] for p in VIEWS]
    if len(matches) != len(points):
        raise ValueError((key,len(matches)))
    result = []
    for expected,(xyz,light,support,status) in zip(points,matches):
        np.testing.assert_allclose(np.fromstring(xyz,sep=" "),expected,atol=.01)
        result.append((float(light),float(support),status))
    return result,folder/"screenshots"


def report():
    before,a = collect("before")
    after,b = collect("after")
    rows = []
    for j,(p,x,y) in enumerate(zip(probes()+[v[:3] for v in VIEWS],before,after)):
        camera = j >= 2*len(TRACK)
        module = j-2*len(TRACK) if camera else j//len(TRACK)
        rows.append(dict(bay=(124,189)[module],group="camera" if camera else "path",
                         x=p[0],y=p[1],z=p[2],oldL2=x[0],oldSupport=x[1],oldStatus=x[2],
                         newL2=y[0],newSupport=y[1],newStatus=y[2]))
    with (DEST/"game.csv").open("w",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    sheet = Image.new("RGB",(1920,1232),"#10151b")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf",25)
    for i,number in enumerate([124,189]):
        path = rows[i*len(TRACK):(i+1)*len(TRACK)]
        print(number,"accepted",*[sum(r[k]=="accepted" for r in path) for k in ("oldStatus","newStatus")],
              "min support",min(r["newSupport"] for r in path), rows[i-2])
        imgs = [Image.open(f/f"t1_fatal-{i}.tga").convert("RGB") for f in (a,b)]
        for j,(image,sample) in enumerate(zip(imgs,[before[i-2],after[i-2]])):
            x,y = j*960,i*616
            sheet.paste(image,(x,y+76))
            draw.text((x+16,y+3),f"Ниша {number}    /    "+("До" if not j else "После"),font=font,fill="white")
            draw.text((x+16,y+36),f"Опора {sample[1]:.4f}     L2 {sample[0]:.6f}     {sample[2]}",
                      font=font,fill="#9de5bd" if sample[2]=="accepted" else "#ffc78c")
        error = abs(np.asarray(imgs[0],float)-np.asarray(imgs[1],float))
        print("pixel error",error.max(),error.mean())
    sheet.save(DEST/"comparison.png")
    with (DEST/"cpu.csv").open() as f:
        cpu = list(csv.DictReader(f))
    for key in ("camera","path","volume"):
        sample = [r for r in cpu if r["group"]==key]
        print(key,len(sample),"lost",sum(bool(r["before"]) and not r["after"] for r in sample))
        for label in ("before","after"):
            errors = [abs(float(r[label])-float(r["truth"])) for r in sample if r[label]]
            print(label,len(errors),np.percentile(errors,[50,95,100]) if errors else None)
    if any(r["newStatus"]!="accepted" for r in rows[-2:]):
        raise ValueError("missing receiver")


if __name__ == "__main__":
    report()
