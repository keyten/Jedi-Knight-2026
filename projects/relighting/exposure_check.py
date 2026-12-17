"""Compare settled SP exposures at fixed cameras without the stock bake."""
import shutil
import sys
from PIL import Image, ImageDraw
from . import capture
from .pipeline import WORK, load

VIEWS = {"t3_rift":[26,73,119,133,149,165],"t1_rail":[1,9,17,32,49,76,100]}
MODES = ("fixed","auto","extended","physical")


def run(prefix,extra=False):
    if not prefix.isalnum():
        raise ValueError(prefix)
    capture.WORK = WORK/"meter"/prefix
    for name,indices in VIEWS.items():
        dst = capture.WORK/name
        dst.mkdir(parents=True,exist_ok=True)
        survey = load(WORK/name/"survey/index.json")["views"]
        capture.PILOT[name] = [list(map(int,survey[j-1]["pose"])) for j in indices]
        for ext in ("lighting","arealights"):
            file = name+"."+ext+".json"
            shutil.copy2(WORK/name/"route"/file,dst/file)
    for mode in (("extended",) if extra else MODES):
        capture.capture(list(VIEWS),mode,True,["lightmap","grid","vertex"],exposure=mode,settle=260)
    for name,indices in VIEWS.items():
        out = Image.new("RGB",(384*len(MODES),len(indices)*240),"#111923")
        draw = ImageDraw.Draw(out)
        for row,j in enumerate(indices):
            for col,mode in enumerate(MODES):
                file = capture.WORK/name/f"{mode}-{row}.tga"
                assert load(file.with_suffix(".json"))["camera"]==capture.PILOT[name][row]
                draw.text((384*col+5,row*240+4),f"{name}   {j:03}    {mode}",fill="#cce9ff")
                with Image.open(file) as img:
                    out.paste(img.convert("RGB").resize((384,216)),(384*col,row*240+24))
        out.save(capture.WORK/(name+".jpg"),quality=95)


if __name__=="__main__":
    run(sys.argv[1],"--extra" in sys.argv)
