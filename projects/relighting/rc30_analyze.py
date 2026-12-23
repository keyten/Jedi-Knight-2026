"""Join RC30 observations by renderer frame and summarize matched replays."""

import argparse
from collections import defaultdict
import gzip
import json
import math
from pathlib import Path
import re

from PIL import Image, ImageDraw


def values(line):
    return dict(re.findall(r"(\w+)=([^\s]+)", line))


def percentile(series, p):
    ordered = sorted(series)
    if not ordered:
        return None
    index = (len(ordered) - 1) * p / 100
    lower = int(index)
    fraction = index - lower
    return round(ordered[lower] * (1 - fraction) + ordered[math.ceil(index)] * fraction, 6)


def stats(series):
    return {f"p{p}": percentile(series, p) for p in (50, 95, 99, 100)}


def read_log(run):
    path = run / "base/qconsole.log"
    if path.is_file():
        log = path.read_text(errors="replace")
    else:
        with gzip.open(path.with_suffix(".log.gz"), "rt", errors="replace") as source:
            log = source.read()
    return [re.sub(r"^(?:\d{4}-\d\d-\d\d \d\d:\d\d:\d\d )|\^[0-9]", "", line)
            for line in log.splitlines()]


def frames_from_log(lines, anchor):
    frames = defaultdict(lambda: {"actors": {}, "lights": [], "fog": None})
    phase = None
    shot = None
    actor = None
    for line in lines:
        fields = line.split()
        if not fields:
            continue
        if line.startswith("RC30_BEGIN "):
            phase = fields[1]
        elif line.startswith("RC30_SHOT "):
            shot = fields[1]
        elif phase and fields[0] in ("GridStart", "GridLegacy"):
            _, number, key, model, *position = fields
            if len(position) != 3 or not int(key, 16):
                actor = None
                continue
            frame = frames[int(number)]
            actor = {"position": list(map(float, position)), "model": int(model), "rays": []}
            frame["actors"].setdefault(key, actor)
        elif actor is not None and line.startswith(("GridRay ", "RefineRay ", "RefineStep ")):
            actor["rays"].append(fields)
        elif actor is not None and line.startswith("GridAudit "):
            actor["audit"] = values(line)
        elif actor is not None and line.startswith("GridResult "):
            actor.update(values(line), status=fields[1])
        elif actor is not None and line.startswith(("SunArea ", "SunEdge ")):
            actor[fields[0]] = float(fields[1])
        elif actor is not None and line.startswith("ObjectDirect receiver "):
            actor["od"] = fields[2:]
        elif actor is not None and line.startswith("GridEnd "):
            actor = None
        elif phase and line.startswith("SceneMeter "):
            frame = frames[int(fields[1])]
            frame.update(y=float(fields[3]), shot=shot, phase=phase)
            shot = None
        elif phase and line.startswith("EXPOSURE|"):
            exposure = values(line)
            frames[int(exposure["frame"])]["exposure"] = exposure
        elif phase and line.startswith("MotionFog "):
            frames[int(fields[1])]["fog"] = values(line)
        elif phase and line.startswith("MotionLight "):
            frames[int(fields[1])]["lights"].append(values(line))

    eligible = [(frame, info) for frame, info in sorted(frames.items()) if info["actors"] and "y" in info]
    if not eligible:
        return []
    candidates = eligible[0][1]["actors"]
    player = min(candidates, key=lambda k: math.dist(anchor, candidates[k]["position"]))
    rows = []
    for number, info in eligible:
        if player not in info["actors"] or "exposure" not in info:
            continue
        deltas = {}
        for lag in (1, 3):
            if len(rows) < lag or number - rows[-lag]["frame"] != lag or info["phase"] != rows[-lag]["phase"]:
                continue
            before = rows[-lag]
            if info["y"] > 0 and before["y"] > 0:
                deltas[f"d{lag}"] = abs(math.log2(info["y"] / before["y"]))
        rows.append({"frame": number, **info, **info["actors"][player], **deltas})
        del rows[-1]["actors"]
    return rows


def identity(light):
    return tuple(light[key] for key in ("id", "type", "spot", "flags", "shadow", "areaShadow", "origin"))


def strip(run, window, output):
    paths = [list((run / "base/screenshots").glob(f"{row['shot']}.*")) for row in window]
    if any(len(path) != 1 for path in paths):
        return
    canvas = Image.new("RGB", (320 * len(paths), 204), "#181818")
    draw = ImageDraw.Draw(canvas)
    for i, (path, row) in enumerate(zip(paths, window)):
        with Image.open(path[0]) as image:
            canvas.paste(image.resize((320, 180), Image.Resampling.LANCZOS), (320 * i, 0))
        draw.text((320 * i + 5, 184), f"{row['frame']}   Y {row['y']:.4g}   EV {row['exposure']['applied']}   {row.get('path', '?')}")
    canvas.save(output, quality=92)


def summarize(run, rows, output):
    summary = {}
    for phase in ("still", "orbit", "walk", "rest"):
        subset = [r for r in rows if r["phase"] == phase]
        if not subset:
            continue
        changes = defaultdict(int)
        for before, after in zip(subset, subset[1:]):
            changes["path"] += before.get("path") != after.get("path")
            changes["step"] += before.get("step") != after.get("step")
            changes["lights"] += set(map(identity, before["lights"])) != set(map(identity, after["lights"]))
            changes["fogReset"] += bool(after["fog"] and after["fog"]["history"] == "0")
        start, end = subset[0]["position"], subset[-1]["position"]
        result = {"frames": len(subset), "start": start, "end": end,
                  "span": [round(max(r["position"][axis] for r in subset) - min(r["position"][axis] for r in subset), 4)
                           for axis in range(3)],
                  "steps": sorted({r.get("step", "?") for r in subset}),
                  "paths": sorted({r.get("path", "?") for r in subset}), "changes": dict(changes),
                  "max_ev_step": max((abs(float(b["exposure"]["applied"]) - float(a["exposure"]["applied"]))
                                      for a, b in zip(subset, subset[1:])), default=0)}
        for lag in (1, 3):
            key = f"d{lag}"
            indices = [i for i, row in enumerate(subset) if key in row]
            result[key] = stats([subset[i][key] for i in indices])
            if not indices:
                continue
            i = max(indices, key=lambda i: subset[i][key])
            old, new = subset[i-lag], subset[i]
            result[key]["event"] = {"frame": new["frame"], "position": new["position"],
                    "path": [old.get("path"), new.get("path")], "step": [old.get("step"), new.get("step")],
                    "sun_area": [old.get("SunArea"), new.get("SunArea")], "dc": [old.get("dc"), new.get("dc")],
                    "light_set_changed": set(map(identity, old["lights"])) != set(map(identity, new["lights"])),
                    "fog": [old["fog"], new["fog"]], "ev": [old["exposure"]["applied"], new["exposure"]["applied"]]}
            window = subset[max(0, i-lag-1):i+2]
            strip(run, window, output / f"{run.name}-{phase}-{key}.jpg")
        summary[phase] = result
    return summary


def profile(lines):
    log = "\n".join(lines)
    walk = log.split("RC30_BEGIN walk\n", 1)[1].split("RC30_BEGIN rest", 1)[0]
    gpu = [float(v) for v in re.findall(r"Main View \d+: ([\d.]+)ms", walk)]
    cpu = [int(v) for v in re.findall(r"^fr:\d+ all:\s*(\d+)", walk, re.M)]
    grid = defaultdict(float)
    for number, us in re.findall(r"^GridCpu (\d+) ([\d.]+) ", log, re.M):
        grid[int(number)] += float(us)
    abba = defaultdict(list)
    for mode, us in re.findall(r"^GridSearch \d+ \S+ ([01]) \d+ \d+\nGridActor \d+ ([\d.]+) ", log, re.M):
        abba[mode].append(float(us))
    if "SceneMeter " in walk or "GridStart " in walk or "MotionLight " in walk:
        raise RuntimeError("Readback or detailed trace in performance window")
    return {"gpu_main_ms": stats(gpu), "gpu_samples": len(gpu), "cpu_frame_ms": stats(cpu),
            "cpu_samples": len(cpu), "grid_us_per_sampled_frame": stats(list(grid.values())),
            "grid_samples": len(grid),
            "grid_abba_us_per_actor": {mode: {"samples": len(items), **stats(items)} for mode, items in abba.items()}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    inputs = json.loads((args.run / "inputs.json").read_text())
    report = {}
    walks = {}
    for run in sorted(args.run.glob("*-*-*")):
        if not any((run / "base" / name).is_file() for name in ("qconsole.log", "qconsole.log.gz")):
            continue
        label, case, repeat = run.name.rsplit("-", 2)
        log = read_log(run)
        if "RC30_COMPLETE" not in log:
            continue
        if case.startswith("perf"):
            report[run.name] = profile(log)
            continue
        rows = frames_from_log(log, inputs["routes"][label][1][:3])
        report[run.name] = summarize(run, rows, args.out)
        walks[(label, case, repeat)] = [r["position"] for r in rows if r["phase"] == "walk"]
        with (args.out / (run.name + ".jsonl")).open("w") as f:
            for row in rows:
                f.write(json.dumps(row, separators=(",", ":")) + "\n")
    for (label, case, repeat), positions in walks.items():
        if repeat == "1" and (label, case, "2") in walks:
            second = walks[label, case, "2"]
            report[f"{label}-{case}-repeat"] = {"counts": [len(positions), len(second)],
                "exact_match": bool(positions) and positions == second,
                "max_position_delta": max((math.dist(a, b) for a, b in zip(positions, second)), default=None)}
    (args.out / "summary.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
