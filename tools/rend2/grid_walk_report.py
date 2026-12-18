"""Read the actor (model handle zero in these SP captures) and join HDR by frame."""
from pathlib import Path
import csv
import json
import re
import numpy as np

ROOT = Path("build/relighting/motion")


def metrics(rows):
    p = np.array([[r[k] for k in "xyz"] for r in rows])
    axis = 0 if "hevil" in rows[0]["zone"] else 1
    step = 256 if axis==0 else 64
    cross = np.diff(np.floor(p[:,axis]/step))
    choices = np.array([r["choice"] for r in rows])
    changes = np.flatnonzero(np.diff(choices))+1
    jumps = abs(np.diff(np.log2(np.maximum([r["Y"] for r in rows],1e-8))))
    return dict(n=len(rows),keys=len(set(r["key"] for r in rows)),lo=p[:,axis].min(),hi=p[:,axis].max(),
                forward=int(sum(cross>0)),reverse=int(sum(cross<0)),stop=np.ptp(p[-8:],axis=0).max(),
                l2=int(choices.sum()),switch=len(changes),aba=int(sum(np.diff(changes)==1)),
                short=int(sum(np.diff(changes)<=3)),p95=np.percentile(jumps,95),peak=max(jumps),
                switchPeak=max(jumps[changes-1],default=0),steadyPeak=max(np.delete(jumps,changes-1),default=0))


def parse(log):
    for s in log.split("WALK_")[1:]:
        zone = s.splitlines()[0].strip()
        body,tail = s.split("STOP_",1)
        meters = {int(f):float(y) for f,y in re.findall(r"SceneMeter (\d+) \d+ (\S+)",body)}
        rows = []
        for match in re.finditer(r"Grid(Start|Legacy) (\d+) (\w+) 0 ([^\n]+)\n(.*?)(?=GridStart|GridLegacy|SceneMeter|$)",body,re.S):
            kind,frame,key,pos,details = match.groups()
            f = int(frame)
            if f not in meters:
                continue
            x,y,z = map(float,pos.split())
            row = dict(zone=zone,frame=f,key=key,x=x,y=y,z=z,Y=meters[f],choice=0,style=None,
                       insufficient=None,blocked=None,legacy=None,L2=None,confidence=None,support=None,rays=None)
            if kind=="Start":
                end = re.search(r"GridEnd \d+ (.*)",details)
                style,ins,blocked,legacy,l2,conf,choice = map(float,end[1].split())
                total = re.search(r"GridSum (\S+) (\S+)",details)
                rays = []
                for ray in re.findall(r"GridRay (.*)",details):
                    mask,a,b,c,w,t,solid,allsolid,hit,dc = map(float,ray.split())
                    ok = t==1 and not (solid or allsolid)
                    rays.append([int(mask),a,b,c,w,t,int(hit),dc,w/float(total[1]) if ok and total and float(total[1]) else 0])
                row.update(style=int(style),insufficient=int(ins),blocked=int(blocked),
                           legacy=legacy if legacy>=0 else None,L2=float(total[2]) if total else None,
                           confidence=conf if conf>=0 else None,choice=int(choice),
                           support=float(total[1]) if total else None,rays=json.dumps(rays))
            rows.append(row)
        assert len(rows)==len(meters) and len(rows)>10, (zone,len(rows),len(meters))
        gpu = list(map(float,re.findall(r"Main View \d+: ([\d.]+)ms",body)))
        stats = re.search(r"grid world=.*?bytes=(\d+).*?meanUs=(\S+)",tail)
        yield rows,dict(metrics(rows),gpu50=np.median(gpu),gpu95=np.percentile(gpu,95),
                        bytes=int(stats[1]) if stats else 0,cpuUs=float(stats[2]) if stats else None)


def write(name,rows):
    with (ROOT/name).open("w",newline="") as f:
        out = csv.DictWriter(f,fieldnames=rows[0])
        out.writeheader()
        out.writerows(rows)


if __name__=="__main__":
    summary = []
    for path in sorted(ROOT.glob("walk??.log")):
        frames = []
        for rows,stats in parse(path.read_text(errors="replace")):
            frames.extend(rows)
            summary.append(dict(case=path.stem,zone=rows[0]["zone"],**stats))
        write(path.stem+".csv",frames)
    write("summary.csv",summary)
