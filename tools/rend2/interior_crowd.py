"""Profile 24 frozen SP actors with alternating recovery modes and fixed positions."""
import argparse
from functools import partial
from pathlib import Path
import re
from collections import defaultdict

import numpy as np

from . import grid_runtime as rt, rect_crowd
from .occlusion_campaign import install,settings,read
from .rect_crowd_report import require
from projects.relighting.campaign_points import bg

# A narrow edge with sparse visible corners, and a supported rectangle control.
EDGE = [(-2406.59+.01*(i%6),3613.47+.01*(i//6),1560.125) for i in range(24)]


def prepare(maps,home,names,case,*,archives):
    if len(archives)==4 and archives[0].is_dir():
        from .interior_replay import install as install_layers
        layers,split,rect,oc=archives
        install_layers(maps,home,names,case,layers=layers,split=split,rect=rect,oc=oc)
    elif len(archives)==1 and archives[0].is_dir():
        from os import link
        name,=names
        scene=Path("maps")/(name+".lightscene.json")
        folder=Path("maps")/name/"lighting"
        (home/folder).mkdir(parents=True)
        link(archives[0]/scene,home/scene)
        for f in (archives[0]/folder).glob("grid.*"):
            link(f,home/folder/f.name)
    else:
        install(maps,home,names,case,archives=archives)
    files = bg.bsp.archive_view()
    src = bg.bsp.read_member(files,"ext_data/npcs/stormtrooper.npc").decode("latin1")
    spec = "gridactor\n{\n width 0\n"+src.split("{",1)[1].split("}",1)[0]+"}\n"
    folder = home/"ext_data/npcs"
    folder.mkdir(parents=True)
    (folder/"gridactor.npc").write_text(spec.replace("\r","").replace("CLASS_STORMTROOPER","CLASS_REMOTE"))


def commands(name,case,records):
    edge = name!="t3_rift"
    setup = rt.commands(name,"routes",{name:[]})
    lines = setup[:setup.index("r_lightSceneGridTrace 1")]
    lines += ["wait 100","noclip","cg_thirdPerson 0","cg_drawGun 0","cg_fov 100","d_npcfreeze 1","set g_npcProfileNonSolid "+str(int(edge)),"wait 10"]
    for x,y,z in (EDGE if edge else rect_crowd.POINTS):
        spawn = f"{x+64} {y} {z+24} 180 0" if edge else f"{x} {y-64} {z+24} 90 0"
        lines += ["setviewpos "+spawn,"wait 14","npc spawn gridactor","wait 8"]
    camera = "-2440 3647 1574 -45 15" if edge else "142 -1730 -2755 135 0"
    trace = ["echo TRACE_BEGIN","r_lightSceneGridTrace 1","wait 6","r_lightSceneGridTrace 0","echo TRACE_END"]
    lines += ["setviewpos "+camera,"wait 180"]+trace+["wait 32"]
    lines += ["echo PERF_BEGIN","r_speeds 100","r_lightSceneGridProfile 2","wait 256",
              "r_speeds 0","r_lightSceneInfo","r_lightSceneGridProfile 0","echo PERF_END"]
    return lines+trace+["echo END_"+name]


def run(assets,binaries,output,name,case,archives,visibility=False,cache=False,rays=False,steady=False):
    require(Path("build").resolve() in output.resolve().parents and case.isalnum(),"isolated build")
    cfg=settings("od2")
    cfg.update(r_lightSceneGridRecovery=1,r_lightSceneGridRecoveryAudit=6 if steady else 5 if rays else 4 if cache else 3 if visibility else 2,
               r_lightSceneGridSearchCache=int(cache or rays),r_lightSceneGridRayCache=int(rays),
               r_lightSceneGridVisibilityFirst=int(visibility or cache or rays),
               r_lightSceneGridRect=1,r_lightSceneGridOcclusion=1,
               r_lightSceneGridHalf=1,r_lightSceneGridDetail=1,r_lightSceneObjectDirectCampaign=1,
               r_lightSceneGridGuard=0)
    rt.run(None,output.resolve(),case,map_names=[name],executable_dir=binaries,
           basepath=assets.resolve(),install=partial(prepare,archives=archives),overrides=cfg,
           make_commands=commands)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("assets","binaries","output"):
        parser.add_argument(key,type=Path)
    parser.add_argument("name",choices=("t3_rift","t2_rancor"))
    parser.add_argument("case")
    parser.add_argument("archives",nargs="+",type=Path)
    parser.add_argument("--visibility",action="store_true")
    parser.add_argument("--cache",action="store_true",help="ABBA search cache, recovery and visibility-first always on")
    parser.add_argument("--rays",action="store_true",help="compare ray cache in alternating frames with work counters")
    parser.add_argument("--steady",action="store_true",help="keep the configured policy throughout the capture")
    run(**vars(parser.parse_args()))
