"""Isolated SP comparison, preserving existing survey and pilot captures."""
import sys
import shutil
from . import capture as cap
from .pipeline import WORK, load, save, to_ltc, validate

VIEWS = [7,13,17,33,45,59,75,69,83,89,93,99,109,117,125,135,25,15]
CHECK = [28,48,67,68,69,93,135,136]


def run(label,check=False):
    folder = WORK/"hoth3"
    views = load(folder/"art/before/survey/index.json")["views"]
    cap.PILOT = dict(hoth3=[list(map(int,views[i-1]["pose"])) for i in (CHECK if check else VIEWS)])
    cap.WORK = folder/("art3" if check else "art")
    dest = cap.WORK/"hoth3"
    dest.mkdir(exist_ok=True)
    src = cap.WORK/"before" if label=="initial" else folder
    if check:
        doc = load(folder/"appearance"/(label+".lighting.json"))
        validate(doc)
        save(dest/"hoth3.lighting.json",doc)
        save(dest/"hoth3.arealights.json",dict(lights=[x for l in doc["lights"] if (x:=to_ltc(l))]))
    else:
        for ext in ("lighting","arealights"):
            shutil.copy2(src/f"hoth3.{ext}.json",dest)
    cap.capture(["hoth3"],label,True,["lightmap","vertex","grid"])


if __name__=="__main__":
    run(sys.argv[1],"--check" in sys.argv)
