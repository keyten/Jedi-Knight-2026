from pathlib import Path
from PIL import Image
import numpy as np
import re,sys,statistics

root = Path("build/direct23")/sys.argv[1]/"home/base"
log = (root/"qconsole.log").read_text(errors="replace")
for name in ("t3_hevil", "t3_stamp", "t3_rift", "hoth3"):
    for mode in (4,1):
        chunks = re.findall(f"START_{name}_0_._{mode}(.*?)END23",log,re.S)
        if not chunks:
            continue
        def med(pattern):
            values=[float(v) for c in chunks for v in re.findall(pattern,c)]
            return round(statistics.median(values),4) if values else "-"
        print(name,mode, "all/rf/main",med(r"all: *(\d+)"),med(r"rf: *(\d+)"),med(r"Main View \d+: ([.\d]+)ms"))
        rows = [frame for c in chunks for frame in c.split("fr:") if "Main View" in frame]
        for pattern in (r"Pointlight Shadow \d+", r"Sunshadow Cascade \d+"):
            timings = [sum(map(float, re.findall(pattern+r": ([.\d]+)ms", frame))) for frame in rows]
            if timings and max(timings):
                print(pattern, len(rows), "median", round(statistics.median(timings), 4))
for shot in (root/"screenshots").glob("*_5.tga"):
    tag=shot.stem[:-2]
    frames=[Image.open(shot.with_name(f"{tag}_{i}.tga")).convert("RGB") for i in (4,3,2,1,5)]
    crops=[frame.crop((220,35,420,345)) for frame in frames]
    a=np.array([np.asarray(im) for im in crops],int)
    print(tag, "mean RGB diff vs full", np.abs(a[1:]-a[0]).mean(axis=(1,2,3)))
    r,g,b=a[-1].transpose(2,0,1)
    for region in (slice(75,145),slice(145,210),slice(210,300)):
        print(region, "red green", np.sum(((r>g+45)&(r>b+45))[region]), np.sum(((g>r+45)&(g>b+45))[region]))
    sheet=Image.new("RGB",(1000,310))
    for j,im in enumerate(crops):
        sheet.paste(im,(200*j,0))
    sheet.save(root.parents[1]/(tag+".png"))

for tag in ("edge_420", "edge_455", "edge_465", "edge_475", "edge_485", "edge_500", "noslot", "restored"):
    path = root/"screenshots"/(tag+".tga")
    if path.exists():
        rgb = np.array(Image.open(path).convert("RGB"), int)
        r, g, b = rgb[70:340, 245:395].transpose(2,0,1)
        contrast = np.maximum(np.abs(r-g) - b, 0)
        print(tag, "red/green contrast sum", contrast.sum(), "p99", np.percentile(contrast,99))
