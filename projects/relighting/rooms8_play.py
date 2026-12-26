"""Run verified layers in hidden SP with native A/B/A probe sequences."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from unittest.mock import patch
import csv
import json
import subprocess
import time
import numpy as np
from tools.rend2.interior_replay import install
from tools.rend2.occlusion_campaign import commands,points,read,rt,settings,summarize,cpu,extract
from .rooms8_interiors import WORK,FINAL,LAYERS,SPLIT
from .rooms8_sp import poses
from .support_audit import CASES
from .campaign_points import digest,bg

RUN=subprocess.run
def hidden(cmd,**kwargs):
    cpu.require(Path(cmd[0]).name=="openjk_sp.x86_64.exe")
    for k,v in (("r_hiddenWindow","1"),("r_offscreenPresent","1"),("r_fullscreen","0")):
        cpu.require(cmd[cmd.index(k)+1]==v)
    si=kwargs["startupinfo"]
    cpu.require(si.dwFlags & subprocess.STARTF_USESHOWWINDOW and si.wShowWindow==subprocess.SW_HIDE)
    return RUN(cmd,creationflags=subprocess.CREATE_NO_WINDOW,**kwargs)

def main():
    binaries=Path.home()/".codex/worktrees/sh-interiors/OpenJK-rend2/build/msvc/Release"
    cpu.require(b"r_hiddenWindow" in (binaries/"openjk_sp.x86_64.exe").read_bytes())
    out=WORK/"play"
    out.mkdir(exist_ok=True)
    oc=WORK/"oc01.zip"
    with ZipFile(oc) as z:meta=json.loads(z.read("receipts/occlusion.json"))["maps"]
    cpu.require(len(meta)==34)
    cfg=settings("od2")
    cfg.update(r_lightSceneGridVisibilityFirst=1,r_lightSceneGridGuard=0,r_lightSceneGridRecovery=1,
               r_lightSceneGridOcclusion=1,r_lightSceneGridDetail=1,r_lightSceneGridHalf=1,
               r_lightSceneGridRect=1,r_lightSceneObjectDirectCampaign=1)
    pending={n for n in meta if not (out/(n+".json")).exists()}
    while pending:
        group=sorted(n for n in pending if (SPLIT/n/"verified.json").exists())[:4]
        if not group:
            time.sleep(30)
            continue
        case="oc"+group[0]
        queries,records,targets={},{},{}
        for n in group:
            layer=LAYERS/"maps"/n/"lighting/grid.sh1"
            record=json.loads((SPLIT/n/"od.json").read_bytes())
            cpu.require(record["layer"]==digest(layer) and record["sha256"]==digest(SPLIT/n/"grid.od2"))
            cpu.require(digest(LAYERS/"maps"/(n+".lightscene.json"))==meta[n]["scene"])
            data=json.loads(layer.read_bytes())
            cpu.require(data["settings"]["interiors"]==2 and data["inputs"]["bsp"]==meta[n]["bsp"])
            p=list(dict.fromkeys(tuple(v[:3]) for v in poses(n)))
            targets[n]=p+[tuple(v) for v in CASES.get(n,[])]
            a,b,_=np.split(points(data),3)
            queries[n]=np.vstack((a,targets[n],b,targets[n],a,targets[n])).astype("f")
            records[n]=record
            del data
        with TemporaryDirectory(dir=out.resolve()) as tmp:
            root=Path(tmp)
            with patch.object(rt.subprocess,"run",hidden):
                rt.run(None,root,case,map_names=group,executable_dir=binaries,basepath=bg.bsp.BASE.parent,
                       install=partial(install,layers=LAYERS,split=SPLIT,rect=FINAL/"rect",oc=oc),overrides=cfg,
                       make_commands=partial(commands,queries=queries))
            log=read(root,case)
            (out/(case+".log")).write_text(log,encoding="utf8")
        for n in group:
            rec=records[n]
            start=log.split("BEGIN_"+n+"\n")[0].rsplit("Server Initialization",1)[-1]
            cpu.require(f'GridRefine ready nodes={rec["extra"]} ' in start and
                        f'{rec["base"]+rec["extra"]} nodes, OD02' in start)
            row=summarize(log,n,queries[n],meta[n])
            dc,step=extract(log,n,dict(p=queries[n]),np.arange(len(queries[n])))
            row["targets"]=[dict(xyz=list(x),dc=float(v) if np.isfinite(v) else None,
                            step=float(h) if np.isfinite(h) else None)
                            for x,v,h in zip(targets[n],dc[-len(targets[n]):],step[-len(targets[n]):])]
            (out/(n+".json")).write_text(json.dumps(row,allow_nan=False))
            print(n,row["queries"],row["accepted"],row["refined"],flush=True)
            pending.remove(n)
    rows=[json.loads((out/(n+".json")).read_bytes()) for n in sorted(meta)]
    with (out/"campaign.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=[k for k in rows[0] if k!="targets"],extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
if __name__=="__main__":
    main()
