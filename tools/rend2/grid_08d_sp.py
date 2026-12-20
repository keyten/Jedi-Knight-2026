"""Hidden SP motion on stock BSPs with a private basepath and loose SH pilots."""
import argparse
from functools import partial
from pathlib import Path
import re
import shutil

import numpy as np

from projects.relighting.campaign_points import bg, cpu, digest
from . import grid_runtime
from .grid_runtime_check import read
from .sun_report import quant

ROUTES = {
    # Starts and yaw cover the shadow edges from the offline route windows.
    "academy1": (-1411, -1016, 720, 0, 112),
    "academy4": (-1495, -944, 720, 0, 112),
    "t3_hevil": (512, 439, 1860, 90, 180),
}


def loose(pilots, home, maps, case, *, warm=None):
    if warm is not None:
        shutil.copytree(warm/case/"home/base/glslcache",home/"glslcache")
    for name in maps:
        dest = home/"maps"/name/"lighting"
        dest.mkdir(parents=True)
        shutil.copyfile(pilots/(name+".lightscene.json"), home/"maps"/(name+".lightscene.json"))
        for ext in ("bin","json","pos","rho","sh1"):
            path = pilots/name/"lighting"/("grid."+ext)
            shutil.copyfile(path,dest/("grid."+ext))


def commands(name, case, records):
    setup = grid_runtime.commands(name,"routes",{name:[]})
    setup = setup[:setup.index("r_lightSceneGridTrace 1")]
    x,y,z,yaw,frames = ROUTES[name]
    position = ["noclip", f"setviewpos {x} {y} {z} {yaw} 0", "wait 4"]
    if name == "t3_hevil":
        position.append("noclip")
    back = frames if name == "t3_hevil" else frames+80
    return setup+position+[
        "wait 90",
        "g_speed "+("50" if name == "t3_hevil" else "150"),
        "r_lightSceneIsolate 3", "r_lightSceneMeter 35", "wait 12",
        "screenshot_tga before_"+name, "wait 4", "echo WALK_BEGIN",
        "r_lightSceneGridTrace 1", "+forward", f"wait {frames}", "-forward", "wait 16",
        "+back", f"wait {back}", "-back", "wait 16", "r_lightSceneGridTrace 0", "echo WALK_END",
        "screenshot_tga after_"+name, "r_lightSceneMeter 0", "r_lightSceneIsolate 0", "wait 32",
        "echo PERF_BEGIN", "r_lightSceneGridProfile 1", "r_speeds 100",
        "+forward", f"wait {frames}", "-forward", "wait 16", "+back", f"wait {back}", "-back",
        "wait 16", "r_speeds 0", "r_lightSceneInfo", "r_lightSceneGridProfile 0", "echo PERF_END",
        "echo END_"+name, "fx_freeze 0",
    ]


def report(out, case, maps):
    log = read(out,case)
    result = {}
    for name in maps:
        text = log.split("BEGIN_"+name,1)[1].split("END_"+name,1)[0]
        if "GridRefine ready" not in text or "reason=experimental" not in text:
            raise RuntimeError("SH layer was not accepted on "+name)
        walk = text.split("WALK_BEGIN",1)[1].split("WALK_END",1)[0]
        meter = {int(k):float(x) for k,x in re.findall(r"SceneMeter (\d+) 81 (\S+)",walk)}
        rows = []
        seen = set()
        axis = 1 if ROUTES[name][3] == 0 else 2
        fixed = ROUTES[name][1 if axis == 1 else 0]
        for entry in walk.split("GridStart ")[1:]:
            frame, _, model, x,y,z = entry.splitlines()[0].split()
            frame = int(frame)
            if model != "0" or frame not in meter or frame in seen or abs(float(y if axis == 1 else x)-fixed) > 1:
                continue
            seen.add(frame)
            dc = re.search(r"GridSum \S+ (\S+)",entry)
            level = re.search(r"RefineSelected (-?\d+)",entry)
            if dc and level:
                area = re.search(r"SunArea (\S+)",entry)
                rows.append([frame,float(x),float(y),float(z),int(level[1]),float(dc[1]),meter[frame],
                             float(area[1]) if area else -1.])
        xyz = np.asarray(rows)
        if len(xyz) < 60 or np.ptp(xyz[:,axis]) < (8 if name == "t3_hevil" else 40):
            raise ValueError("no comparable movement on "+name)
        perf = text.split("PERF_BEGIN",1)[1].split("PERF_END",1)[0]
        elapsed = {}
        active = 0
        for frame, us, refined in re.findall(r"GridCpu (\d+) ([\d.]+) (\d+)",perf):
            elapsed[frame] = elapsed.get(frame,0)+float(us)
            active += int(refined)
        if not elapsed:
            raise ValueError("missing timings on "+name)
        ev = abs(np.diff(np.log2(np.maximum(xyz[:,6],1e-8))))
        matched = np.diff(xyz[:,0]) == 1
        # The academy noclip traversal overshoots the interval of interest.
        # Keep the contiguous steps whose endpoints are both inside the target window.
        if name != "t3_hevil":
            distance = xyz[:,axis]-ROUTES[name][axis-1]
            in_window = (distance >= -.01) & (distance <= 84.)
            matched &= in_window[:-1] & in_window[1:]
        speed = np.diff(xyz[:,axis])
        directions = {}
        for tag, mask in (("forward",matched & (speed > 0)),("back",matched & (speed < 0))):
            if not mask.any():
                raise ValueError("missing "+tag+" movement on "+name)
            directions[tag] = dict(frames=int(mask.sum()),hdrEV=quant(ev[mask]),
                                   dc=quant(abs(np.diff(xyz[:,5]))[mask]))
        result[name] = dict(frames=len(xyz), movement=float(np.ptp(xyz[:,axis])),
                            dc=quant(abs(np.diff(xyz[:,5]))[matched]), hdrEV=quant(ev[matched]),
                            active=active,cpuFrames=len(elapsed),cpuUs=quant(list(elapsed.values())),
                            directions=directions, areaFrames=int((xyz[:,7] >= 0).sum()))
        np.savetxt(out/case/(name+".csv"),xyz,delimiter=",",fmt="%.8g",
                   header="frame,x,y,z,step,dc,hdr,diskArea",comments="")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("pilots","binaries","output"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--candidate",type=Path)
    parser.add_argument("--warm",type=Path,help="Reuse shader caches from a previous isolated 08D run")
    parser.add_argument("--maps",choices=ROUTES,nargs="+",default=list(ROUTES))
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True)
    base = out/"assets"
    (base/"base").mkdir(parents=True)
    for path in bg.bsp.BASE.glob("assets[0-3].pk3"):
        shutil.copyfile(path,base/"base"/path.name)
    if len(list((base/"base").glob("*.pk3"))) != 4:
        raise ValueError("incomplete stock asset set")
    result = dict(binaries={p.name:digest(p) for p in args.binaries.glob("rd*-rend2_*.dll")})
    cases = [("fine",args.pilots)]
    if args.candidate is not None:
        cases.append(("shadow",args.candidate))
    for case,pilots in cases:
        grid_runtime.run(pilots,out,case,map_names=args.maps,executable_dir=args.binaries,
                         make_commands=commands,install=partial(loose,warm=args.warm),
                         basepath=base,overrides=dict(r_lightSceneGridSunEdge=int(case == "shadow"),
                                                    r_lightSceneGridSunArea=int(case == "shadow"),
                                                    r_lightSceneObjectDirect=0,r_lightSceneFogScaleEnable=1))
        result[case] = report(out,case,args.maps)
        (out/"results.json").write_bytes(cpu.encode(result))
    if args.candidate is not None:
        for name in args.maps:
            before, after = [np.loadtxt(out/case/(name+".csv"), delimiter=",", skiprows=1)
                             for case, _ in cases]
            np.testing.assert_array_equal(before[:,:4],after[:,:4],err_msg=name+" path mismatch")
        result["matchedPaths"] = args.maps
        (out/"results.json").write_bytes(cpu.encode(result))


if __name__ == "__main__":
    main()
