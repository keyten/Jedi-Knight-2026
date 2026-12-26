"""Read-only comparison of the hidden SP screenshots and engine probe output."""
import csv
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .tube_sp import OUT, NAME, CAMERAS, WALK


def shots(label):
    return OUT/label/"home/TubeReview"


def read(label, i):
    return Image.open(shots(label)/"screenshots"/f"{NAME}-{i}.tga").convert("RGB")


def probes(label, count):
    log = (shots(label)/"qconsole.log").read_text(errors="replace")
    found = re.findall(r"Grid probe \((.*?)\) legacy=\S+ L2=(\S+) .*?support=(\S+) .*?status=(\S+)", log)
    assert len(found) >= count
    return found[-count:]


def compare(prefix="sp", cameras=CAMERAS):
    labels = (prefix+"rooms8", prefix+"surface")
    data = [probes(label, len(cameras)) for label in labels]
    rows = []
    font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 19)
    for i, (name, camera) in enumerate(cameras.items()):
        a, b = [read(label, i) for label in labels]
        assert a.size == b.size == (960, 540)
        x, y = np.asarray(a, float), np.asarray(b, float)
        error = abs(x-y)
        luma = np.array([.2126, .7152, .0722])
        p, q = [v[i] for v in data]
        assert p[0] == q[0]
        np.testing.assert_allclose(np.fromstring(p[0], sep=" "), camera[:3], atol=.01)
        rows.append(dict(view=name, xyz=p[0], statusA=p[3], statusB=q[3],
                         supportA=p[2], supportB=q[2], L2_A=p[1], L2_B=q[1],
                         meanA=(x@luma).mean(), meanB=(y@luma).mean(),
                         meanAbs=error.mean(), p99=np.percentile(error,99), peak=error.max(),
                         changed8=np.mean(error.max(2)>8), clipA=np.mean(x.min(2)>=250),
                         clipB=np.mean(y.min(2)>=250)))
        if i%3 == 0:
            sheet = Image.new("RGB", (1440, 3*438), "#13171d")
        draw = ImageDraw.Draw(sheet)
        top = i%3*438
        for j, img in enumerate((a,b)):
            left = j*720
            caption = ("Rooms8" if j==0 else "Surface") + "   /   " + name
            draw.text((left+12, top+3), caption, font=font, fill="#e5ebf2")
            sheet.paste(img.resize((720,405), Image.Resampling.LANCZOS), (left,top+33))
        if i%3 == 2 or i == len(cameras)-1:
            sheet.save(OUT/f"{prefix}-comparison-{i//3+1}.png")
    with (OUT/f"{prefix}-comparison.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f,fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    compare()
    compare("walk", WALK)
