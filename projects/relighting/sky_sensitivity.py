"""Sensitivity test. Hold local lights fixed and change only open-sky illuminance."""
import math
import numpy as np
from .campaign_audit import OUT
from .pipeline import WORK, Bsp, load, save
from .rift import floor_check


def apply_study(doc,sky):
    p=sky["studyOnly"]
    scale=1e-4/math.pi
    original=doc["sky"]
    dome=np.array(sky["domeColorY1"])*scale*p["diffuseHorizontalLux"]
    sun=original["sun"]
    if sun:
        sun=dict(sun,color=np.array(sky["directColorY1"])*scale*p["directNormalLux"])
    return dict(doc,sky=dict(original,dome=dome,sun=sun))


def run():
    report={}
    for m,row in load(OUT/"campaign.json")["maps"].items():
        if row["sky"]["period"] not in ("night","space","twilight"):
            continue
        f=WORK/"sky-sensitivity"/m
        name=m+".lighting.json"
        doc=load(OUT/name)
        save(f/"coverage.json",load(WORK/m/"coverage.json"))
        save(f/"baseline"/name,doc)
        save(f/"study"/name,apply_study(doc,row["sky"]))
        floor_check(Bsp(m),["baseline","study"],f,256)
        a,b=[load(f/v/"floor.json")["tested"] for v in ("baseline","study")]
        assert [t["entity"] for t in a]==[t["entity"] for t in b]
        report[m]=dict(tested=len(a),before=sum(t["total"]<.002 for t in a),
                       after=sum(t["total"]<.002 for t in b),
                       newlyDark=[x["entity"] for x,y in zip(a,b) if y["total"]<.002<=x["total"]],
                       medians=[np.median([t["total"] for t in group]) for group in (a,b)])
        print(m,report[m]["after"],flush=True)
    save(OUT/"sensitivity.json",report)


if __name__=="__main__":
    run()
