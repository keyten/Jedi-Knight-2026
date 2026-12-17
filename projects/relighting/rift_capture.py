"""Compare the same locked cameras in separate SP profiles."""
import sys
import shutil
from . import capture as cap
from .rift import F
from .pipeline import load

CHECK = [1,9,26,39,59,69,73,83,93,98,101,107,119,133,149,156,165,169]


def run(label,source=None):
    path = F/(source or label)
    views = load(F/"before/index.json")["views"]
    cap.PILOT = dict(t3_rift=[list(map(int,views[i-1]["pose"])) for i in CHECK])
    cap.WORK = F/"captures"
    dest = cap.WORK/"t3_rift"
    dest.mkdir(exist_ok=True,parents=True)
    for ext in ("lighting","arealights"):
        shutil.copy2(path/f"t3_rift.{ext}.json",dest)
    cap.capture(["t3_rift"],label,True,["lightmap","vertex","grid"])


def comparison(before,after,output):
    from PIL import Image,ImageDraw
    views = load(F/"before/index.json")["views"]
    sheet = Image.new("RGB",(1296,200*((len(CHECK)+1)//2)),"#121c26")
    draw = ImageDraw.Draw(sheet)
    for i,j in enumerate(CHECK):
        x,y = i%2*648,i//2*200
        for side,label in enumerate((before,after)):
            file = F/f"captures/t3_rift/{label}-{i}.tga"
            info = load(file.with_suffix(".json"))
            assert info["camera"]==views[j-1]["pose"] and info["remove"]==["lightmap","vertex","grid"]
            left = x+side*320
            draw.text((left+4,y+1),f"{j:03}    "+("BEFORE","AFTER")[side],fill=("#aec0cc","#88ecd7")[side])
            with Image.open(file) as img:
                sheet.paste(img.convert("RGB").resize((320,180)),(left,y+18))
    sheet.save(output,quality=95)


if __name__=="__main__":
    run(*sys.argv[1:])
