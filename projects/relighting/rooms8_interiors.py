"""Final campaign pass. Use only the sh8 inputs and SH layers from rooms8_campaign."""
import argparse
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,wait,FIRST_COMPLETED
import json
import os
import shutil
import time
import traceback
from types import SimpleNamespace
from unittest.mock import patch

from . import interior_campaign,rect_grid,rooms8_sh_check as audit
from .rooms8_campaign import BASE,ROOT,WORK,ag,bg,cpu,digest,object_package,write,stages

FINAL=WORK/"interiors"
LAYERS=FINAL/"layers"
SPLIT=FINAL/"split"

def link(source,target):
    os.link(source,target)
    if source.name=="grid.json" and (source.parent/"grid.transport.json").exists():
        os.link(source.parent/"grid.transport.json",target.parent/"grid.transport.json")


def run(name,manifest,fixture):
    parents=[key for key,_,_ in stages(name) if key!="interior"]
    parent=BASE/parents[-1]
    record=json.loads((parent/name/"full.json").read_bytes())
    args=SimpleNamespace(root=ROOT,sources=[parent],layers={name:record["layer"]},
                         output=LAYERS,split=SPLIT,fixture=fixture)
    print(time.ctime(),"start",name,flush=True)
    if not (SPLIT/name/"od.json").exists():
        with patch.object(shutil,"copyfile",link):
            print(interior_campaign.build((name,args,manifest)),flush=True)
    row=object_package.verify(name,ROOT,LAYERS,SPLIT,manifest)
    if name=="t3_rift" and not (FINAL/"rect"/name/"rect.json").exists():
        rect_grid.build(SimpleNamespace(root=ROOT,source=LAYERS,output=FINAL/"rect",map=name))
    write(SPLIT/name/"verified.json",cpu.encode(dict(row,stage="layers")))
    print(time.ctime(),"VERIFIED",name,flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture",type=Path,required=True)
    parser.add_argument("--workers",type=int,default=3)
    args=parser.parse_args()
    files=bg.bsp.archive_view()
    manifest=ag.verify(ROOT,files)
    cpu.require(len(manifest)==34 and args.fixture.is_file())
    for d in (LAYERS,SPLIT): d.mkdir(exist_ok=True,parents=True)
    pending=set(manifest)
    failed=[]
    running={}
    with ProcessPoolExecutor(args.workers) as pool:
        while pending or running:
            ready=sorted((n for n in pending if (BASE/"split"/n/"verified.json").exists()),
                         key=lambda n:(n!="t1_fatal",n))
            for n in ready:
                if len(running)>=args.workers:break
                if not (SPLIT/n/"verified.json").is_file():
                    if shutil.disk_usage(WORK).free < 1<<30:break
                    running[pool.submit(run,n,manifest,args.fixture)]=n
                pending.remove(n)
            if not running and pending:time.sleep(25)
            if running:
                for job in wait(running,timeout=20,return_when=FIRST_COMPLETED).done:
                    n=running.pop(job)
                    try:job.result()
                    except Exception:
                        failed.append(n)
                        traceback.print_exc()
                        print("FAILED",n,flush=True)
    if failed:raise ValueError(failed)


if __name__=="__main__":
    main()
