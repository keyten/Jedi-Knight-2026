"""Hidden SP only. Every run gets a fresh home and an immutable input pair."""
import argparse
import json
from functools import partial
from pathlib import Path
import re
import shutil
import subprocess
from unittest.mock import patch

import numpy as np

from projects.relighting.field_grid import BASE, ROOT, bg, cpu, TIERS, prepare
from . import grid_runtime as rt, grid_09b_sp, interior_crowd, rect_crowd_report
from .grid_runtime_check import read

RUN = subprocess.run


def hidden(cmd, **kwargs):
    cpu.require(Path(cmd[0]).name == "openjk_sp.x86_64.exe")
    for k, v in (("r_hiddenWindow", "1"), ("r_offscreenPresent", "1"), ("r_fullscreen", "0")):
        cpu.require(cmd[cmd.index(k)+1] == v)
    home = Path(cmd[cmd.index("fs_homepath")+1]).resolve()
    cpu.require(ROOT.resolve() in home.parents and home == Path(cmd[0]).parent/"home")
    info = kwargs["startupinfo"]
    cpu.require(info.dwFlags & subprocess.STARTF_USESHOWWINDOW and info.wShowWindow == subprocess.SW_HIDE)
    return RUN(cmd, creationflags=subprocess.CREATE_NO_WINDOW, **kwargs)


def install(maps, home, names, case, *, tier):
    n, = names
    interior_crowd.prepare(maps, home, names, case, archives=[BASE])
    sub = Path("maps")/n/"lighting"
    folder = home/sub/"field"
    folder.mkdir()
    for suffix in ("sh1", "od2", "rx1"):
        f = ROOT/str(tier)/sub/("grid."+suffix)
        if f.exists():
            shutil.copyfile(f, folder/f.name)


def receivers(n, case, records, *, tier):
    if n == "t3_stamp":
        return grid_09b_sp.rollout(n, "od2", records, receivers_only=True)
    lines = grid_09b_sp.initial(n)
    cells = json.loads((ROOT/str(tier)/n/"full.json").read_bytes())["added"]
    from projects.relighting.field_audit import CONTROLS
    for x, y, z in [*CONTROLS[n], *(np.array(cells[:2])+8)]:
        lines += [f"setviewpos {x} {y} {z+24} 90 0", "wait 80", "r_lightSceneInfo",
                  "r_lightSceneGridTrace 1", "wait 8", "r_lightSceneGridTrace 0",
                  "r_lightSceneGridProfile 2", "wait 120", "r_lightSceneInfo", "r_lightSceneGridProfile 0"]
    return lines+["echo END_"+n]


def run(n, field, direct, label, fallback, tier):
    case = f"{label}{field}{direct}"
    cfg = grid_09b_sp.settings("od2" if direct else "refine")
    cfg.update(r_lightSceneGridField=field, r_lightSceneGridVisibilityFirst=1, r_lightSceneGridGuard=0,
               r_lightSceneGridRecovery=1, r_lightSceneGridOcclusion=1, r_lightSceneGridDetail=1,
               r_lightSceneGridHalf=1, r_lightSceneGridRect=1, r_lightSceneObjectDirectCampaign=1)
    if fallback:
        cfg["r_sunShadowMode"] = 0
    out = (ROOT/"play"/n).resolve()
    crowd = n == "t3_rift"
    if field and n != "t3_stamp":
        cpu.require((ROOT/str(tier)/"maps"/n/"lighting/grid.od2").is_file())
    with patch.object(rt.subprocess, "run", hidden):
        rt.run(None, out, case, map_names=[n], executable_dir=Path("build/sp/Release"),
               basepath=bg.bsp.BASE.parent, install=partial(install, tier=tier), overrides=cfg,
               make_commands=interior_crowd.commands if crowd else partial(receivers, tier=tier))
    log = read(out, case)
    cpu.require(("ObjectDirect split loaded" in log) == bool(direct) and "GridOcclusion ready" in log)
    if n == "t3_stamp":
        section = log.split("SLOT_BEGIN")[1].split("SLOT_END")[0]
        slots = set(map(int,re.findall(r"ObjectDirect receiver \d+ source 150 slot (-?\d+)", section)))
        cpu.require(-1 in slots and max(slots) >= 0 and "GridField receiver" not in log)
        print("Missing field layer, stock OD02 slots", sorted(slots))
    elif field:
        expected = json.loads((ROOT/str(tier)/n/"full.json").read_bytes())["nodes"]
        cpu.require(f"GridRefine ready nodes={expected} " in log and "GridField receiver" in log)
    if crowd:
        result = rect_crowd_report.measure(log, case)
        print(case, {k: np.percentile(v, [50, 95]).tolist() for k, v in result.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=("t3_rift", "t1_surprise", "academy1", "t2_dpred", "t2_wedge", "t3_stamp"))
    parser.add_argument("label", type=str)
    parser.add_argument("cases", nargs="+", choices=("00", "01", "10", "11"))
    parser.add_argument("--fallback", action="store_true")
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--tier", type=int, choices=TIERS, default=TIERS[-1])
    args = parser.parse_args()
    if args.name == "t3_stamp":
        cpu.require(args.cases == ["11"] and args.archive is not None)
        prepare(args.archive, [args.name])
    cpu.require(args.label.isalnum() and not args.label.startswith("a"))
    for pair in args.cases:
        run(args.name, *map(int, pair), args.label, args.fallback, args.tier)
