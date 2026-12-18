"""Validate the isolated Stage 07 runs and summarize the first publication per view."""
import re
import csv
import hashlib

import numpy as np
from PIL import Image

from grid_walk import ROOT
from grid_joint import FLAGS, MAPS
from grid_walk_report import write, parse


def first(pattern,text,default=""):
    m = re.search(pattern,text)
    return m[1] if m else default


def joint():
    result = []
    for path in sorted((ROOT/"joint").glob("*.log")):
        case = path.stem
        log = path.read_text(errors="replace")
        assert "JOINT_DONE" in log
        for s in log.split("MEASURE_")[1:]:
            m = s.splitlines()[0].strip()
            shot = path.parent/"home/base/screenshots"/(case+"-"+m+".tga")
            pic = np.asarray(Image.open(shot)).astype(int)
            ref = "reference" if m=="t3_stamp" else "lit"
            other = shot.with_name(ref+"-"+m+".tga")
            changed = int(np.any(pic!=np.asarray(Image.open(other)),axis=2).sum()) if other.exists() else None
            if case in FLAGS+["off","zero","read","legacy"]:
                assert not changed,(case,changed)
            data = s.split("r_lightSceneReload")[0]
            local = re.findall(r"Local (?:rect|tube|point|spot) total=(\d+) eligible=(\d+) submitted=(\d+)",data)[:4]
            meters = list(map(float,re.findall(r"SceneMeter \d+ \d+ (\S+)",s.split("LightScene mode=")[0])))
            gpu = list(map(float,re.findall(r"Main View \d+: ([\d.]+)ms",s)))
            gen = re.findall(r"generation=(\d+) bsp=",s)
            status = first(r"LightScene mode=\d map=\S* status=(\S+)",s)
            if case=="empty":
                assert status=="empty"
            if case=="bad":
                assert "dependency hash mismatch" in s
            if case=="missing":
                assert "active=no" in s
            if case=="all":
                assert status=="ready" and len(set(gen[:2]))==2
            result.append(dict(case=case,map=m,status=status,gen="/".join(gen[:2]),
                               scene=first(r"generation=\d+ bsp=\w+ scene=(\w+)",s),
                               total=first(r"sources=(\d+) rect=",s,0),
                               submitted=sum(int(t[2]) for t in local),
                               dropped=sum(int(t[1])-int(t[2]) for t in local),
                               local=first(r"Local owner=(\S+)",s,"legacy"),
                               grid=first(r"grid world=legacy object.static\S+?=(\S+)",s,"legacy"),
                               fog=first(r"LightScene fog local=(.*?) directional=",s,"legacy"),
                               shadow=first(r"directional=legacy shadows=(\d)",s,0),
                               y=np.mean(meters) if meters else None,changed=changed,
                               gpu=np.median(gpu) if gpu else None,gpu95=np.percentile(gpu,95) if gpu else None,
                               selectMs=first(r"selection=(\S+) ms",s),gridUs=first(r"meanUs=(\S+)",s),
                               gridBytes=first(r"grid world=.*?bytes=(\d+)",s,0),
                               sha=hashlib.sha256(shot.read_bytes()).hexdigest()))
    write("joint.csv",result)
    with (ROOT/"joint/pairs.csv").open() as f:
        pairs = {r["map"]:r for r in csv.DictReader(f)}
    for r in result:
        if r["case"]=="all":
            pair = pairs[r["map"]]
            assert r["scene"]==pair["scene"] and r["total"]==pair["sources"]
            assert (r["grid"]=="L2-or-legacy")==bool(pair["manifest"])
    return result


def perf():
    rows = []
    for path in sorted(ROOT.glob("perf??.log")):
        for s in path.read_text(errors="replace").split("WALK_")[1:]:
            part,tail = s.split("STOP_",1)
            gpu = np.array(re.findall(r"Main View \d+: ([\d.]+)ms",part),float)
            rows.append(dict(case=path.stem,zone=s.splitlines()[0].strip(),n=len(gpu),
                             gpu=np.median(gpu),gpu95=np.percentile(gpu,95),peak=max(gpu),
                             cpuUs=first(r"meanUs=(\S+)",tail)))
    if rows:
        write("perf.csv",rows)


if __name__=="__main__":
    perf()
    results = joint()
    for case in ("shadowoff20","check20"):
        a = list(parse((ROOT/"walk20.log").read_text(errors="replace")))
        b = list(parse((ROOT/(case+".log")).read_text(errors="replace")))
        assert len(a)==len(b)==4
        for (before,_),(after,_) in zip(a,b):
            keys = ("x","y","z","Y","choice")
            assert [[r[k] for k in keys] for r in before]==[[r[k] for k in keys] for r in after]
    shots = ROOT/"joint/home/base/screenshots"
    assert (shots/"bad-t3_stamp.tga").read_bytes()==(shots/"nogrid-t3_stamp.tga").read_bytes()
    direct = (ROOT/"fixture/direct.log").read_text(errors="replace")
    assert "localDirect=unbaked" in direct and "required spot disabled" in direct
    assert {r["map"] for r in results if r["case"]=="all"}==set(MAPS)
    assert set(FLAGS)<={r["case"] for r in results}
