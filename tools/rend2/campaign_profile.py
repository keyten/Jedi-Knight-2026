"""Profile campaign grids in isolated SW_HIDE single player."""
import argparse
from functools import partial
import json
from pathlib import Path
import shutil

from projects.relighting.campaign_points import bg, digest
from . import grid_runtime, grid_peaks_sp, sun_crowd
from .grid_08d_sp import loose
from .grid_09b_sp import settings


def install(maps, home, names, case, *, od, rect=None):
    loose(maps, home, names, case)
    if rect:
        for name in names:
            source = rect/name/"grid.rx1"
            receipt = json.loads((rect/name/"rect.json").read_bytes())
            if digest(source)!=receipt["sha256"]:
                raise ValueError("stale rectangle "+name)
            shutil.copyfile(source,home/"maps"/name/"lighting"/source.name)
    if od:
        for name in names:
            source = od/name/"grid.od2"
            receipt = json.loads((od/name/"od.json").read_bytes())
            dest = home/"maps"/name/"lighting"
            if digest(source)!=receipt["sha256"] or receipt["layer"]!=digest(dest/"grid.sh1"):
                raise ValueError("stale split "+name)
            shutil.copyfile(source, dest/source.name)


def commands(name, case, records, *, probes, crowd):
    if crowd:
        return sun_crowd.commands(name, "area", records)
    setup = grid_peaks_sp.commands(name, case, records, records_root=probes)
    k = setup.index("echo START_PROBES")
    return setup[:k]+["wait 32", "echo PERF_BEGIN", "r_speeds 100", "r_lightSceneGridProfile 1",
                      "wait 96", "r_speeds 0", "r_lightSceneInfo", "r_lightSceneGridProfile 0",
                      "echo PERF_END"]+setup[k:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("campaign", "probes", "binaries", "output"):
        parser.add_argument(k, type=Path)
    parser.add_argument("case")
    parser.add_argument("--maps", nargs="+", required=True)
    parser.add_argument("--od", type=Path)
    parser.add_argument("--crowd", action="store_true")
    parser.add_argument("--detail",action="store_true")
    parser.add_argument("--half",action="store_true")
    parser.add_argument("--rect",type=Path)
    parser.add_argument("--assets",type=Path,help="existing read-only copy of the four assets PK3 files")
    args = parser.parse_args()
    out = args.output.resolve()
    if Path("build").resolve() not in out.parents or not args.case.isalnum():
        parser.error("use an isolated build directory and a simple case name")
    assets = args.assets.resolve() if args.assets else out/"assets"
    if not args.assets:
        (assets/"base").mkdir(parents=True, exist_ok=True)
    for i in range(4):
        path = bg.bsp.BASE/("assets%d.pk3" % i)
        dst = assets/"base"/path.name
        if not args.assets and not dst.exists():
            shutil.copyfile(path, dst)
        if dst.stat().st_size != path.stat().st_size:
            raise ValueError(dst)
    cfg = settings("od2" if args.od else "refine")
    cfg.update(r_lightSceneGridRect=int(bool(args.rect)),r_lightSceneGridHalf=int(args.half),r_lightSceneGridDetail=int(args.detail),r_lightSceneObjectDirectCampaign=1, r_lightSceneGridGuard=0)
    grid_runtime.run(args.campaign/"maps", out, args.case, map_names=args.maps,
                     executable_dir=args.binaries, install=partial(install,od=args.od,rect=args.rect),
                     make_commands=partial(commands, probes=args.probes, crowd=args.crowd),
                     basepath=assets, overrides=cfg)


if __name__ == "__main__":
    main()
