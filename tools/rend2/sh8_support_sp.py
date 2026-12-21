"""Replay SH8 field queries and standing player positions in hidden single player."""
import argparse
from functools import partial
import json
import os
from pathlib import Path
import re
import subprocess
from unittest.mock import patch

import numpy as np

from projects.relighting.campaign_points import bg, cpu, digest
from . import grid_runtime as runtime
from .grid_09b_sp import settings
from .grid_peaks_report import extract
from .grid_runtime_check import read
from .occlusion_campaign import commands
from .interior_crowd import prepare as prepare_crowd, commands as crowd_commands, rect_crowd
from .interior_profile import actors as crowd_actors

RUN = subprocess.run


def hidden(cmd, **options):
    cpu.require(Path(cmd[0]).name == "openjk_sp.x86_64.exe")
    for key, value in (("r_hiddenWindow","1"), ("r_offscreenPresent","1"), ("r_fullscreen","0")):
        cpu.require(cmd[cmd.index(key)+1] == value)
    si = options["startupinfo"]
    cpu.require(si.dwFlags & subprocess.STARTF_USESHOWWINDOW and si.wShowWindow == subprocess.SW_HIDE)
    home = Path(cmd[cmd.index("fs_homepath")+1])
    cpu.require(home == Path(options["cwd"]) / "home")
    return RUN(cmd, creationflags=subprocess.CREATE_NO_WINDOW, **options)


def overlay_files(release, overlay, name, target):
    source = overlay / name
    report = json.loads((source / "result.json").read_bytes())
    if not report["cores"]:
        return
    baseline = release / "maps" / name / "lighting"
    cpu.require(digest(baseline / "grid.sh1") == report["source"]
                and digest(source / "grid.sh1") == report["layer"])
    names = ["grid.sh1", "grid.od2"]
    if (baseline / "grid.rx1").exists():
        names.append("grid.rx1")
    target.mkdir()
    for filename in names:
        os.link(source / filename, target / filename)


def mount(maps, home, names, case, *, release, overlay):
    for name in names:
        rel = Path("maps") / name / "lighting"
        (home / rel).mkdir(parents=True)
        scene = Path("maps") / (name+".lightscene.json")
        os.link(release / scene, home / scene)
        for file in (release / rel).glob("grid.*"):
            os.link(file, home / rel / file.name)
        if overlay:
            overlay_files(release,overlay,name,home / rel / "support")


def sequence(name, case, records, *, probes, actors):
    cmd = commands(name, case, records, queries=probes)
    cmd.pop()
    for i, (x,y,z) in enumerate(actors[name]):
        cmd += [f"echo ACTOR_{i}_BEGIN", f"setviewpos {x:.4f} {y:.4f} {z+25:.4f} 0 0",
                "wait 80", "r_lightSceneGridTrace 1", "wait 3", "r_lightSceneGridTrace 0",
                "viewpos", f"echo ACTOR_{i}_END"]
    return cmd + ["echo END_"+name]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("release", "overlay", "binaries", "output"):
        parser.add_argument("--"+k, type=Path, required=True)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--maps", nargs="+", required=True)
    parser.add_argument("--column", type=Path, help="replay the recorded t2_dpred column and standing positions")
    parser.add_argument("--case", choices=("old", "field", "old-nosplit", "field-nosplit",
                                         "crowd-old", "crowd-field", "baseline"), required=True)
    args = parser.parse_args()
    cpu.require({p.name for p in (args.assets / "base").glob("*.pk3")} == {f"assets{i}.pk3" for i in range(4)})
    root = args.output.resolve()
    cpu.require(Path("build").resolve() in root.parents)
    enabled = args.case in ("field","field-nosplit","crowd-field")
    crowd = args.case.startswith("crowd-")
    config = settings("od2")
    config.update(r_lightSceneGridGuard=0, r_lightSceneGridVisibilityFirst=1, r_lightSceneGridRecovery=1,
                  r_lightSceneGridOcclusion=1, r_lightSceneGridDetail=1, r_lightSceneGridHalf=1,
                  r_lightSceneGridRect=1, r_lightSceneObjectDirectCampaign=1,
                  r_lightSceneGridSupportField=int(enabled),
                  r_lightSceneObjectDirect=int(not args.case.endswith("nosplit")))
    if crowd:
        # Repeat the established 24-actor stress fixture with fixed model and path.
        cpu.require(args.maps == ["t3_rift"])
        install = partial(prepare_crowd, archives=[args.release])
        def install_crowd(maps, home, names, case):
            install(maps, home, names, case)
            if enabled:
                name, = names
                folder = home / "maps" / name / "lighting" / "support"
                overlay_files(args.release,args.overlay,name,folder)
        mount_files = install_crowd
        command = crowd_commands
    else:
        mount_files = partial(mount, release=args.release, overlay=None if args.case=="baseline" else args.overlay)
        probes, actors = {}, {}
        for name in args.maps:
            replay = args.overlay / name / "replay.npz"
            if args.column:
                cpu.require(name == "t2_dpred")
                column = json.loads(args.column.read_bytes())
                probes[name] = np.array([column["point"], *(row["receiver"] for row in column["column"])])
                actors[name] = [row["receiver"] for row in column["column"] if row["standing"]]
            elif args.case=="baseline":
                probes[name] = np.array([[-1728., -2880., z] for z in (232, 280, 312, 344, 392)])
                actors[name] = probes[name][2:3]
            else:
                source = np.load(replay)
                probes[name], actors[name] = source["p"], source["actors"]
        command = partial(sequence, probes=probes, actors=actors)
    with patch.object(runtime.subprocess,"run",hidden):
        runtime.run(None,root,args.case,map_names=args.maps,executable_dir=args.binaries.resolve(),
                    install=mount_files,overrides=config,basepath=args.assets.resolve(),make_commands=command)
    log = read(root,args.case)
    cpu.require(("GridSupportField loaded" in log) == enabled)
    report = {}
    if crowd:
        before, rest = log.split("PERF_BEGIN",1)
        seg, after = rest.split("PERF_END",1)
        positions = np.array(rect_crowd.POINTS)
        group, end = [crowd_actors(x.split("TRACE_BEGIN")[1].split("TRACE_END")[0], positions, False)
                      for x in (before, after)]
        cpu.require(group == end and len(group) == 24)
        matches = re.findall(r"GridActor (\d+) (\S+) \d+ (\S+)", seg)
        grouped = {}
        for frame, us, model in matches:
            if model in group:
                grouped.setdefault(frame, {})[model] = float(us)
        frame_times = [sum(actors.values()) for actors in grouped.values() if len(actors)==24]
        cpu.require(bool(frame_times))
        report = dict(frames=len(frame_times), actors=24, p50p95Us=np.quantile(frame_times,[.50,.95]).tolist())
    else:
        for name in args.maps:
            ids = np.arange(len(probes[name]))
            dc, steps = extract(log,name,dict(p=probes[name]),ids)
            report[name] = dict(accepted=int(np.isfinite(dc).sum()), queries=len(dc))
            finite = np.isfinite(dc[1:]) & np.isfinite(dc[:-1])
            links = np.isclose(np.linalg.norm(np.diff(probes[name],axis=0),axis=1),.5)
            if args.case!="baseline" and not args.column:
                source = np.load(args.overlay / name / "replay.npz")
                truth = source["truth"][:,0]
                diff = abs(np.diff(dc-truth))[finite & links]
                _, inverse = np.unique(probes[name], axis=0, return_inverse=True)
                previous = {}
                reverse = []
                repeat_status = 0
                for key, value in zip(inverse, dc):
                    if key in previous:
                        first = previous[key]
                        repeat_status += int(np.isfinite(first) != np.isfinite(value))
                        if np.isfinite(first) and np.isfinite(value):
                            reverse.append(abs(first-value))
                    else:
                        previous[key] = value
                report[name].update(reverseMax=max(reverse,default=0.), reverseStatusChanges=repeat_status,
                                    stepErrorP95=float(np.quantile(diff,.95)) if len(diff) else None,
                                    stepErrorMax=float(diff.max()) if len(diff) else None,
                                    transitions=int((links & (np.isfinite(dc[:-1]) != np.isfinite(dc[1:]))).sum()))
            np.savez_compressed(root / args.case / f"{name}.npz", p=probes[name], dc=dc, steps=steps)
    (root / args.case / "result.json").write_text(json.dumps(report,indent=2))
    print(report)


if __name__=="__main__":
    main()
