"""Paired hidden SP visibility replay and dense RX01 actor benchmark."""
import argparse
from functools import partial
from pathlib import Path
import shutil

from . import campaign_profile as profile, grid_runtime, grid_peaks_sp

NAME = "t3_rift"
POINTS = [(34.25+1.75*i,34.25+1.75*i-1669-1.75*j,-2755)
          for i in range(8) for j in range(3)]


def install(maps,home,names,case,*,half,rect,oc):
    profile.install(maps,home,names,case,od=half/"odQ",rect=rect/"rect")
    shutil.copyfile(oc/"grid.oc1",home/"maps"/NAME/"lighting/grid.oc1")
    # Loose test-only definition. Keep the model, animation and weapons.
    files = profile.bg.bsp.archive_view()
    src = profile.bg.bsp.read_member(files,"ext_data/npcs/stormtrooper.npc").decode("latin1")
    spec = "gridactor\n{\n width 0\n"+src.split("{",1)[1].split("}",1)[0]+"}\n"
    folder = home/"ext_data/npcs"
    folder.mkdir(parents=True)
    (folder/"gridactor.npc").write_text(spec.replace("\r","").replace("CLASS_STORMTROOPER","CLASS_REMOTE"))


def commands(name,case,records,*,rect):
    setup = grid_peaks_sp.commands(name,case,records,records_root=rect/"check")
    lines = setup[:setup.index("echo END_"+name)]
    lines += ["wait 100","noclip","cg_thirdPerson 0","cg_drawGun 0","cg_fov 100","d_npcfreeze 1","wait 10"]
    for x,y,z in POINTS:
        lines += [f"setviewpos {x} {y-64} {z+24} 90 0","wait 14","npc spawn gridactor","wait 8"]
    trace = ["echo TRACE_BEGIN","r_lightSceneGridTrace 1","wait 6","r_lightSceneGridTrace 0","echo TRACE_END"]
    lines += ["setviewpos 142 -1730 -2755 135 0","wait 180"]+trace+["wait 32"]
    lines += ["echo PERF_BEGIN","r_speeds 100","r_lightSceneGridProfile 2","wait 256",
              "r_speeds 0","r_lightSceneInfo","r_lightSceneGridProfile 0","echo PERF_END"]
    return lines+trace+["echo END_"+name]


def run(half,rect,oc,binaries,output,cases):
    if Path("build").resolve() not in output.resolve().parents:
        raise ValueError("use isolated build directory")
    for case in cases:
        if not case.isalnum() or case[0] not in "abcd":
            raise ValueError(case)
        cfg = profile.settings("od2")
        # d repeats c with the unsupported-cell search enabled.
        cfg.update(r_lightSceneGridRecovery=int(case[0]=="d"),
                   r_lightSceneGridRect=int(case[0]!="a"),r_lightSceneGridOcclusion=int(case[0]!="b"),
                   r_lightSceneGridHalf=1,r_lightSceneGridDetail=1,r_lightSceneObjectDirectCampaign=1,
                   r_lightSceneGridGuard=0)
        grid_runtime.run(half/"quarter/maps",output.resolve(),case,map_names=[NAME],
                         executable_dir=binaries,install=partial(install,half=half,rect=rect,oc=oc),
                         make_commands=partial(commands,rect=rect),basepath=half/"sp/assets",overrides=cfg)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("half","rect","oc","binaries","output"):
        parser.add_argument(k,type=Path)
    parser.add_argument("cases",nargs="+")
    run(**vars(parser.parse_args()))
