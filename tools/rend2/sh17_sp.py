"""Hidden SP only. Private home and copies, no PK3 installation."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
from unittest.mock import patch

from . import grid_runtime
from projects.relighting.sh17 import cpu, verify


def run(args):
    out = args.out.resolve()
    cpu.require(Path("build").resolve() in out.parents)
    binaries = out/"bin"
    binaries.mkdir(parents=True,exist_ok=True)
    for f in ("jagamex86_64.dll","openjk_sp.x86_64.exe"):
        shutil.copy2(args.engine/f,binaries/f)
    for f in ("rend2_glslc.exe","rdsp-rend2_x86_64.dll"):
        shutil.copy2(Path("build/msvc/Release")/f,binaries/f)
    original = subprocess.run
    def hidden(cmd, **kw):
        cpu.require(Path(cmd[0]).name == "openjk_sp.x86_64.exe")
        for key, value in dict(r_hiddenWindow=1,r_offscreenPresent=1,r_fullscreen=0,
                               fs_homepath=Path(kw["cwd"])/"home").items():
            cpu.require(cmd.count(key)==1 and cmd[cmd.index(key)+1]==str(value))
        si = kw["startupinfo"]
        cpu.require(si.dwFlags & subprocess.STARTF_USESHOWWINDOW and si.wShowWindow==subprocess.SW_HIDE)
        kw["timeout"] = 1200
        return original(cmd,creationflags=subprocess.CREATE_NO_WINDOW,**kw)

    expected = {}
    queries = {}
    resources = {}
    for f in args.measure.glob("*/point/maps/*/lighting/grid.alpha.json"):
        for row in json.loads(f.read_bytes())["inputs"]["materials"].values():
            for key in ("shader","image"):
                resources[row[key]] = row[key+"Pack"]

    def mount(source,home,names,case):
        for n in names:
            stage = source/n
            receipt = json.loads((stage/"receipt.json").read_bytes())
            verify(stage,n,receipt["inputs"])
            queries[n] = receipt["queries"]
            expected[n] = receipt["scene"]
            shutil.copytree(stage/"maps",home/"maps",dirs_exist_ok=True)
            if case in ("missingrx","pairfault"):
                folder = home/"maps"/n/"lighting"
                pilot = folder/"support"
                pilot.mkdir(exist_ok=True)
                for suffix in ("sh1","od2"):
                    shutil.copyfile(folder/("grid."+suffix),pilot/("grid."+suffix))
                if case == "pairfault" and n == "t1_inter":
                    (pilot/"grid.od3").write_bytes(b"bad")
            if case == "fault":
                folder = home/"maps"/n/"lighting"
                pilot = folder/"support"
                pilot.mkdir(exist_ok=True)
                if n == "t2_dpred":
                    # Wrong OD02 of valid size/header for the main SH1.
                    shutil.copyfile(folder/"grid.od2",pilot/"grid.od2")
                elif n != "kor1":
                    shutil.copyfile(folder/"grid.sh1",pilot/"grid.sh1")
                    if n == "kor2":
                        (pilot/"grid.sh1").write_bytes(b"bad")
                    elif n != "t1_fatal":
                        shutil.copyfile(folder/"grid.od2",pilot/"grid.od2")
                        if n == "hoth3":
                            (pilot/"grid.lb1").write_bytes(b"bad")
                        if n == "t3_rift":
                            (pilot/"grid.rx1").write_bytes(b"bad")

    def commands(n,case,records):
        prefix = ["which "+key for key in sorted(resources)] if n == args.maps[0] else []
        return prefix+["which maps/"+n+".lightscene.json","which maps/"+n+"/lighting/grid.sh1",
                       "devmap "+n,"wait 25","echo BEGIN_"+n,"r_lightSceneInfo","r_lightSceneGridTrace 1",
                       *["r_lightSceneInfo "+" ".join(map(str,p)) for p in queries[n]],
                       "r_lightSceneGridTrace 0","echo END_"+n]

    for case in args.cases:
        active = case in ("enabled","nood","fault","missingrx")
        cfg = dict(r_lightSceneGridOcclusion=1,r_lightSceneGridDetail=1,r_lightSceneGridHalf=1,
                   r_lightSceneGridSparseLevels=1,r_lightSceneObjectDirect=int(case!="nood"),
                   r_lightSceneObjectDirectAdaptive=1,r_lightSceneObjectDirectCampaign=1,
                   r_lightSceneGridLowerBoundary=int(active),r_lightSceneGridEmptyStyles=int(active),
                   r_lightSceneGridSupportField=int(case in ("support","both","fault","pairfault","missingrx")),
                   r_lightSceneGridField=int(case in ("field","both")),
                   r_lightSceneGridRect=int(active),r_lightSceneGridGuard=0,r_lightSceneGridRecovery=0,
                   r_lightSceneObjectSpotPair=int(case in ("pairfault","pair")),r_lightSceneCookies=1,r_picmip=4,r_normalMapping=0,r_specularMapping=0)
        with patch.object(subprocess,"run",hidden):
            grid_runtime.run(args.source,out,case,map_names=args.maps,executable_dir=binaries,
                             make_commands=commands,install=mount,overrides=cfg,basepath=args.base.resolve().parent)
        home = out/case/"home/base"
        log = (home/"qconsole.log").read_text(errors="replace")
        for key, pack in resources.items():
            cpu.require(any(key in line and pack in line for line in log.splitlines()))
        if case in ("fault","pairfault","missingrx"):
            cpu.require(log.count("Grid pilot rejected") >= len(args.maps))
        if case == "both":
            cpu.require("both enabled" in log and "GridRefine ready" in log)
        if case == "pair":
            cpu.require("ObjectSpotPair loaded" in log)
        if case == "field":
            cpu.require(log.count("GridField loaded, sparse spot pair disabled") >= len(args.maps))
        for name in args.maps:
            cpu.require("scene="+expected[name] in log)
            cpu.require('File "maps/'+name+'.lightscene.json" found at' in log and
                        'File "maps/'+name+'/lighting/grid.sh1" found at' in log)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("source","measure","engine","base","out"):
        parser.add_argument(k,type=Path)
    parser.add_argument("--maps",nargs="+",required=True)
    parser.add_argument("--cases",nargs="+",choices=("pair","pairfault","missingrx","fault","legacy","enabled","nood","field","support","both"),required=True)
    run(parser.parse_args())
