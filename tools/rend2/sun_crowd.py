"""Hidden SP penumbra load test on a separate t3_hevil fixture."""
import argparse
from inspect import signature
from pathlib import Path
import shutil
from unittest.mock import patch

from . import grid_runtime as rt

NAME = "t3_hevil"
POINTS = [(x,2832,1560) for x in range(-688,248,40)]


def prepare(root, maps, output):
    ag = rt.ag
    files = ag.bg.bsp.archive_view()
    scene = ag.Scene(NAME, root, maps, files, None, ag.verify(root,files))
    folder = output/NAME/"lighting"
    folder.mkdir(parents=True)
    shutil.copyfile(maps/(NAME+".lightscene.json"), output/(NAME+".lightscene.json"))
    for ext in ("json","bin","rho","pos"):
        shutil.copyfile(maps/NAME/"lighting"/("grid."+ext), folder/("grid."+ext))
    cfg = dict(targets=POINTS,radius=0,sunEdges=True,error=.025,disk=.25,
               depth=4,nodes=8000,memory=12582912,generator="rooms4-adaptive-1", forcedFootprint=True)

    def footprint(scene,reader,candidates,h,cfg):
        return sorted(candidates), {"forced":len(candidates)}

    with patch.object(ag, "select", footprint):
        _, stats = ag.build(scene,folder/"grid.sh1",cfg)
    if not stats[-1]["sunCells"] or any(v["accepted"]!=v["selected"] for v in stats):
        raise ValueError("incomplete fixture")


def commands(name, case, records):
    base = rt.commands(name,case,records)
    c = base[:base.index("noclip")]+["wait 300","noclip","cg_thirdPerson 0","cg_drawGun 0","cg_fov 100","d_npcfreeze 1"]
    for x,y,z in POINTS:
        c += [f"setviewpos {x} {y-64} {z+24} 90 0","wait 14","npc spawn stormtrooper","wait 8"]
    trace = ["echo TRACE_BEGIN","r_lightSceneGridTrace 1","wait 6","r_lightSceneGridTrace 0","echo TRACE_END"]
    c += ["setviewpos -228 2400 1630 90 5","wait 200","screenshot_tga crowd","wait 8"]+trace+["wait 32"]
    c += base[base.index("echo PERF_BEGIN"):base.index("echo PERF_END")+1]
    c[c.index("wait 480")] = "wait 256"
    return c+trace+["echo END_"+name]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("maps",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--prepare",type=Path)
    parser.add_argument("cases",nargs="*")
    args = parser.parse_args()
    if args.prepare:
        prepare(args.prepare,args.maps,args.output)
    for case in args.cases:
        if case not in ("fine","edge","area"):
            parser.error(case)
        if "make_commands" in signature(rt.run).parameters:
            rt.run(args.maps, args.output.resolve(), case, make_commands=commands)
        else:
            # Older grid_runtime resolves the module function at call time.
            script = commands(NAME, case, {})
            with patch.object(rt, "commands", return_value=script):
                rt.run(args.maps, args.output.resolve(), case)
        log = (args.output/case/"home/base/qconsole.log").read_text(errors="replace")
        if "GridRefine ready" not in log or "RefineSelected 8" not in log:
            raise ValueError("fixture unavailable")
