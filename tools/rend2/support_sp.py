"""Isolated hidden SP capture of fixed SH queries and a moving receiver."""
import argparse
from pathlib import Path

import numpy as np

from projects.relighting.support_audit import CASES, paths
from . import campaign_profile as profile, grid_runtime


def commands(name, case, records):
    setup = grid_runtime.commands(name,"routes",{name:[]})
    setup = setup[:setup.index("r_lightSceneGridTrace 1")]
    xyz = np.array(CASES[name],float)
    route = paths(xyz)[:33]
    queries = ["r_lightSceneInfo "+" ".join(map(str,p)) for p in np.vstack((xyz,route,route[::-1]))]
    x,y,z = xyz[0]
    frames = ["noclip",f"setviewpos {x-16} {y} {z} 0 0","g_speed 32","wait 16"]
    for i,move in enumerate(("forward","back")):
        frames.append("+"+move)
        for j in range(16):
            frames.extend(["wait 4",f"screenshot_tga {name}_{16*i+j:02d}"])
        frames.extend(["-"+move,"wait 6"])
    return setup+["r_lightSceneGridTrace 1"]+queries+["r_lightSceneGridTrace 0",
        "echo PERF_BEGIN","r_speeds 100","r_lightSceneGridProfile 1"]+frames+[
        "r_speeds 0","r_lightSceneInfo","r_lightSceneGridProfile 0","echo PERF_END","fx_freeze 0"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("physical","detail","contrast","binaries","assets","output"):
        parser.add_argument(k,type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    if Path("build").resolve() not in out.parents:
        parser.error("use a new build directory")
    for case in ("original","refined","split"):
        def install(maps,home,names,label):
            for name in names:
                root,od = args.physical/"physical",args.physical/"split"
                if label!="original":
                    if name=="t1_fatal":
                        root,od = args.contrast/"contrast",args.contrast/"od"
                    elif name!="t1_inter":
                        root,od = args.detail/"expanded",args.detail/"split2"
                profile.install(root/"maps",home,[name],label,od=od if label=="split" else None)
        cfg = profile.settings("od2" if case=="split" else "refine")
        cfg.update(r_lightSceneGridDetail=int(case!="original"),r_lightSceneObjectDirectCampaign=1)
        grid_runtime.run(args.physical/"physical/maps",out,case,map_names=list(CASES),
                         executable_dir=args.binaries,install=install,make_commands=commands,
                         basepath=args.assets.resolve(),overrides=cfg)


if __name__=="__main__":
    main()
