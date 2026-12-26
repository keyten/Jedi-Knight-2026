"""Join SP replies to the original 117 targets and account for synthetic control rejections."""
import csv
import json
from pathlib import Path
import numpy as np
from tools.rend2.occlusion_report import probes,check
from .rooms8_interiors import WORK,FINAL,cpu

def main():
    play=WORK/"play"
    result=[]
    counts=np.zeros(5,int)
    logs=[f.read_text(encoding="utf8") for f in play.glob("oc*.log")]
    for f in sorted(play.glob("*.json")):
        row=json.loads(f.read_bytes())
        m=row["map"]
        text,=[s for s in logs if "BEGIN_"+m+"\n" in s]
        samples=probes(text,m)
        missed,solid=check(samples)
        cpu.require(len(samples)==row["queries"]==row["accepted"]+missed)
        counts+=np.array([len(samples),row["accepted"],row["refined"],missed,solid])
        with (FINAL/"audit"/(m+".csv")).open() as src:
            controls=[r for r in csv.DictReader(src) if r["group"] in ("10A","rooms8")]
        cpu.require(len(controls)==len(row["targets"]))
        for c,t in zip(controls,row["targets"]):
            np.testing.assert_allclose([float(c[k]) for k in "xyz"],t["xyz"])
            c.update(game=t["dc"],step=t["step"],error=None if t["dc"] is None else abs(t["dc"]-float(c["trace"])))
            result.append(c)
    print("queries, accepted, refined, rejected, rays start/all solid",counts)
    for group in ("rooms8","10A"):
        rows=[r for r in result if r["group"]==group]
        passed=[r for r in rows if r["game"] is not None]
        print(group,len(rows),len(passed),"missing",[(r["map"],r["x"]) for r in rows if r["game"] is None])
        print("abs errors p50/95/max",np.percentile([r["error"] for r in passed],[50,95,100]))
        print("largest",[(r["map"],r["x"],round(float(r["trace"]),5),round(r["game"],5)) for r in sorted(passed,key=lambda r:-r["error"])[:5]])
    cpu.require(len([r for r in result if r["group"]=="rooms8"])==117)
    with (play/"controls.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=result[0].keys())
        w.writeheader()
        w.writerows(result)

if __name__=="__main__":
    main()
