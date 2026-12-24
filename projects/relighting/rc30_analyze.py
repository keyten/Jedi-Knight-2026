"""Join RC30 observations by renderer frame and summarize matched replays."""

import argparse
from collections import defaultdict
import gzip
import json
import math
from pathlib import Path
import re
from statistics import median

from PIL import Image, ImageDraw


def values(line):
    return dict(re.findall(r"(\w+)=([^\s]+)", line))


def percentile(ordered, p):
    if not ordered:
        return None
    index = (len(ordered) - 1) * p / 100
    lower = int(index)
    fraction = index - lower
    return round(ordered[lower] * (1 - fraction) + ordered[math.ceil(index)] * fraction, 6)


def stats(series):
    ordered = sorted(series)
    return {f"p{p}": percentile(ordered, p) for p in (50, 95, 99, 100)}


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
    frames = defaultdict(lambda: {"actors": {}, "lights": [], "views": [], "fog": None})
    phase = None
    shot = None
    actor = None
    segment = None
    for line in lines:
        fields = line.split()
        if not fields:
            continue
        if line.startswith("RC30_BEGIN "):
            phase = fields[1]
            segment = None
        elif line.startswith("RC30_MOVE "):
            segment = " ".join(fields[1:])
        elif line.startswith("RC30_SHOT "):
            shot = fields[1]
        elif phase and fields[0] in ("GridStart", "GridLegacy"):
            _, number, key, model, *position = fields
            if len(position) != 3 or not number.isdecimal() or not model.isdecimal() or not re.fullmatch(r"(?:0x)?[\da-fA-F]+", key):
                continue
            if not int(key, 16):
                actor = None
                continue
            frame = frames[int(number)]
            actor = {"position": list(map(float, position)), "model": int(model), "rays": []}
            if fields[0] == "GridLegacy":
                actor["path"] = "legacy"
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
            frame.update(y=float(fields[3]), shot=shot, phase=phase, segment=segment)
            shot = None
        elif phase and line.startswith("Isolate view "):
            eye_and_origin = list(map(float, fields[3:]))
            if len(eye_and_origin) == 6:
                frames[int(fields[2])]["views"].append(eye_and_origin)
        elif phase and line.startswith("ExposureCapture "):
            capture = values(line)
            frames[int(capture["frame"])]["hdr_id"] = int(capture["id"])
        elif phase and line.startswith("EXPOSURE|"):
            exposure = values(line)
            frame = frames[int(exposure["frame"])]
            frame["exposure"] = exposure
            if "forward" in exposure:
                frame["camera_forward"] = list(map(float, exposure["forward"].split(",")))
        elif phase and line.startswith("MotionFog "):
            frames[int(fields[1])]["fog"] = values(line)
        elif phase and line.startswith("MotionLight "):
            frames[int(fields[1])]["lights"].append(values(line))

    eligible = [(frame, info) for frame, info in sorted(frames.items())
                if "y" in info and any(actor["model"] == 0 for actor in info["actors"].values())]
    if not eligible:
        return []
    candidates = eligible[0][1]["actors"]
    player = min((k for k in candidates if candidates[k]["model"] == 0),
                 key=lambda k: math.dist(anchor, candidates[k]["position"]))
    if math.dist(anchor, candidates[player]["position"]) > 32:
        raise ValueError(f"No player body at route start {anchor}")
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
        body = info["actors"][player]
        views = info.pop("views")
        if views:
            view = min(views, key=lambda v: math.dist(v[3:], body["position"]))
            if math.dist(view[3:], body["position"]) <= 24:
                info.update(eye=view[:3], model_origin=view[3:])
        del info["actors"]
        rows.append({"frame": number, **info, **body, **deltas})
    return rows


def measure_patch(run, rows, regions):
    """Measure artist-marked rectangles covering the same model patch in linear HDR."""
    from rc29_analyze import luminance, pfm

    available = {f"motion-{row['hdr_id'] - 1:04d}": row for row in rows if "hdr_id" in row}
    for shot, annotation in regions.items():
        row = available.get(shot)
        if not row:
            raise ValueError(f"No frame-matched linear capture for {run.name}/{shot}")
        x0, y0, x1, y1 = annotation["rect"]
        width, height, scale, pixels = pfm(run / "base/screenshots" / f"exposure-{row['hdr_id']:06d}.pfm")
        if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
            raise ValueError(f"Patch outside {width}x{height} for {run.name}/{shot}")
        samples = []
        for y in range(y0, y1):
            for x in range(x0, x1):
                offset = ((height - 1 - y) * width + x) * 3
                rgb = [value * scale for value in pixels[offset:offset + 3]]
                value = luminance(rgb)
                if math.isfinite(value):
                    samples.append((value, rgb))
        if not samples:
            raise ValueError(f"Missing linear luminance for {run.name}/{shot}")
        value = median(y for y, _ in samples)
        row["patch"] = {**annotation, "y": value, "rgb": [median(rgb[c] for _, rgb in samples) for c in range(3)],
                        "pixels": len(samples)}

    for before, after in zip(rows, rows[1:]):
        a, b = before.get("patch"), after.get("patch")
        if (a and b and a["y"] > 0 and b["y"] > 0 and a["name"] == b["name"] and
                before["phase"] == after["phase"] and
                after["frame"] == before["frame"] + 1):
            after["patch_d1"] = abs(math.log2(b["y"] / a["y"]))


def identity(light):
    return tuple(light[key] for key in ("id", "type", "spot", "flags", "shadow", "areaShadow", "origin"))


def strip(rows, index, lag, shots, output):
    before = [row for row in rows[max(0, index - 26):index] if row["shot"] in shots]
    after = [row for row in rows[index:index + 26] if row["shot"] in shots]
    if not before or not after:
        return []
    window = before[-lag - 1:] + after[:2]
    canvas = Image.new("RGB", (320 * len(window), 204), "#181818")
    draw = ImageDraw.Draw(canvas)
    for i, row in enumerate(window):
        with Image.open(shots[row["shot"]]) as image:
            canvas.paste(image.resize((320, 180), Image.Resampling.LANCZOS), (320 * i, 0))
        draw.text((320 * i + 5, 184), f"{row['frame']}   Y {row['y']:.4g}   EV {row['exposure']['applied']}   {row.get('path', '?')}")
    canvas.save(output, quality=92)
    return [row["frame"] for row in window]


def event(before, after):
    fields = ("position", "y", "segment", "path", "step", "support", "base", "refined", "boundary", "recovery",
              "SunArea", "SunEdge", "dc", "eye", "camera_forward", "model_origin", "od", "patch")
    return {"frames": [before["frame"], after["frame"]],
            **{field: [before.get(field), after.get(field)] for field in fields},
            "light_set_changed": set(map(identity, before["lights"])) != set(map(identity, after["lights"])),
            "fog": [before["fog"], after["fog"]], "ev": [before["exposure"]["applied"], after["exposure"]["applied"]]}


def summarize(run, rows, output):
    summary = {}
    shots = {path.stem: path for path in (run / "base/screenshots").glob("motion-*.jpg")}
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
        walks = defaultdict(list)
        for row in subset:
            if row.get("segment"):
                walks[row["segment"]].append(row)
        eyes = [row["eye"] for row in subset if "eye" in row]
        result = {"frames": len(subset), "start": start, "end": end,
                  "span": [round(max(r["position"][axis] for r in subset) - min(r["position"][axis] for r in subset), 4)
                           for axis in range(3)],
                  "steps": sorted({r.get("step", "?") for r in subset}),
                  "paths": sorted({r.get("path", "?") for r in subset}), "changes": dict(changes),
                  "camera_max_step": max((math.dist(before["eye"], after["eye"])
                                          for before, after in zip(subset, subset[1:])
                                          if "eye" in before and "eye" in after and after["frame"] == before["frame"] + 1),
                                         default=None),
                  "camera_span": [max(axis) - min(axis) for axis in zip(*eyes)] if eyes else None,
                  "max_ev_step": max((abs(float(b["exposure"]["applied"]) - float(a["exposure"]["applied"]))
                                      for a, b in zip(subset, subset[1:])), default=0),
                  "segments": {name: {"frames": len(leg), "start": leg[0]["position"], "end": leg[-1]["position"],
                                      "d1": stats([row["d1"] for row in leg[1:] if "d1" in row])}
                               for name, leg in walks.items()}}
        for key, lag in (("d1", 1), ("d3", 3), ("patch_d1", 1)):
            indices = [i for i, row in enumerate(subset) if key in row]
            result[key] = stats([subset[i][key] for i in indices])
            if not indices:
                continue
            i = max(indices, key=lambda i: subset[i][key])
            old, new = subset[i-lag], subset[i]
            result[key]["event"] = event(old, new)
            result[key]["jpeg_frames"] = strip(subset, i, lag, shots, output / f"{run.name}-{phase}-{key}.jpg")
        switches = []
        for i, (before, after) in enumerate(zip(subset, subset[1:]), 1):
            if after["frame"] != before["frame"] + 1:
                continue
            if any(before.get(field) != after.get(field) for field in ("path", "step", "boundary")):
                switches.append({**event(before, after), "meter_d1": after.get("d1"), "patch_d1": after.get("patch_d1")})
                if len(switches) <= 6:
                    switches[-1]["jpeg_frames"] = strip(subset, i, 1, shots,
                                                       output / f"{run.name}-{phase}-switch-{after['frame']}.jpg")
        result["selection_events"] = switches
        summary[phase] = result
    return summary


def profile(lines):
    log = "\n".join(lines)
    walk = log.split("RC30_BEGIN walk\n", 1)[1].split("RC30_BEGIN rest", 1)[0]
    gpu = [float(v) for v in re.findall(r"Main View(?: \d+)?\s*:\s*([\d.]+)ms", walk)]
    cpu = [int(v) for v in re.findall(r"^fr:\d+ all:\s*(\d+)", walk, re.M)]
    grid = defaultdict(float)
    receiver = defaultdict(float)
    for number, us, part in re.findall(r"^GridCpu (\d+) ([\d.]+) \d+(?: receiver=([\d.]+))?", log, re.M):
        grid[int(number)] += float(us)
        if part:
            receiver[int(number)] += float(part)
    blocks = defaultdict(dict)
    by_recovery = defaultdict(list)
    records = re.finditer(r"^GridSearch (\d+) (\S+) ([01]) (\d+) \d+\nGridActor \1 ([\d.]+) \d+ \2$", log, re.M)
    for record in records:
        frame, actor, mode, retries, us = record.groups()
        number = int(frame)
        elapsed_us = float(us)
        by_recovery["retry" if int(retries) else "normal"].append(elapsed_us)
        block = blocks[(number // 4, actor)]
        _, elapsed, calls = block.get(number % 4, (int(mode), 0, 0))
        block[number % 4] = (int(mode), elapsed + elapsed_us, calls + 1)
    abba = defaultdict(list)
    static_abba = defaultdict(list)
    paired_difference = []
    matched = set()
    for (group, actor), block in blocks.items():
        if (len(block) != 4 or [block[i][0] for i in range(4)] != [0, 1, 1, 0] or
                len({entry[2] for entry in block.values()}) != 1):
            continue
        matched.add((group, actor))
        off, on = (block[0][1] + block[3][1]) / 2, (block[1][1] + block[2][1]) / 2
        if re.fullmatch(r"(?:0x)?0+|\(nil\)", actor, re.I):
            static_abba["0"].append(off)
            static_abba["1"].append(on)
            continue
        abba["0"].append(off)
        abba["1"].append(on)
        paired_difference.append(on - off)
    work_by_mode = defaultdict(lambda: {"samples": 0, "traces": 0, "cache_misses": 0, "thread_cycles": 0})
    for frame, actor, traces, misses, cycles in re.findall(r"^GridWork (\d+) (\S+) (\d+) (\d+) (\d+)", log, re.M):
        number = int(frame)
        key = (number // 4, actor)
        if key not in matched:
            continue
        totals = work_by_mode[str(blocks[key][number % 4][0])]
        totals["samples"] += 1
        totals["traces"] += int(traces)
        totals["cache_misses"] += int(misses)
        totals["thread_cycles"] += int(cycles)
    if any(marker in walk for marker in ("SceneMeter ", "ExposureCapture ", "GridStart ", "MotionLight ", "RC30_SHOT ")):
        raise RuntimeError("Readback or detailed trace in performance window")
    return {"status": "profiled" if gpu and cpu and (grid or abba or static_abba) else "missing_profile_samples",
            "gpu_main_ms": stats(gpu), "gpu_samples": len(gpu), "cpu_frame_ms": stats(cpu),
            "cpu_samples": len(cpu), "grid_us_per_sampled_frame": stats(list(grid.values())),
            "grid_receiver_us_inside_grid": stats(list(receiver.values())), "grid_samples": len(grid),
            "grid_abba_us_per_actor": {mode: {"blocks": len(items), **stats(items)} for mode, items in abba.items()},
            "grid_abba_static_us_per_frame": {mode: {"blocks": len(items), **stats(items)} for mode, items in static_abba.items()},
            "grid_abba_work": dict(work_by_mode),
            "grid_raw_us_by_recovery": {group: {"samples": len(items), **stats(items)} for group, items in by_recovery.items()},
            "grid_abba_us_on_minus_off": stats(paired_difference)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--patches", type=Path, help="JSON map from run to shot to a named model-patch rectangle")
    p.add_argument("--compress-frames", action="store_true")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    inputs = json.loads((args.run / "inputs.json").read_text())
    patches = json.loads(args.patches.read_text()) if args.patches else {}
    report = {}
    walks = {}
    for run in sorted(args.run.glob("*-*-*")):
        if not any((run / "base" / name).is_file() for name in ("qconsole.log", "qconsole.log.gz")):
            continue
        label, case, repeat = run.name.rsplit("-", 2)
        log = read_log(run)
        graphics = {key.lower(): next((line.split(":", 1)[1].strip() for line in reversed(log)
                                       if line.startswith(f"GL_{key}:")), None)
                    for key in ("RENDERER", "VERSION")}
        if "RC30_COMPLETE" not in log:
            report[run.name] = {"status": "incomplete"}
            continue
        if case.startswith("perf"):
            report[run.name] = {**profile(log), "graphics": graphics}
            continue
        rows = frames_from_log(log, inputs["routes"][label][1][:3])
        if run.name in patches:
            measure_patch(run, rows, patches[run.name])
        nav_status = next((line[len("RC30_NAV_"):].lower() for line in log
                           if line in {"RC30_NAV_REACHED", "RC30_NAV_DROPPED", "RC30_NAV_BLOCKED", "RC30_NAV_TIMEOUT"}), None)
        if "RC30_NAV_READY" in log and nav_status is None:
            nav_status = "missing_navigation_receipt"
        fit = {}
        point = None
        for line in log:
            if line.startswith("RC30_FIT "):
                point = line.split(maxsplit=1)[1]
            elif point and line.startswith("GridPlayerFit "):
                _, solid, floor_solid, fraction = line.split()
                fit[point] = {"solid": bool(int(solid)), "floor_solid": bool(int(floor_solid)),
                              "floor_distance_from_raised_start": 68 * float(fraction)}
                point = None
        report[run.name] = {"status": nav_status or ("captured" if rows else "no_visual_trace"),
                            "graphics": graphics, "player_fit": fit, **summarize(run, rows, args.out)}
        walks[(label, case, repeat)] = [r["position"] for r in rows if r["phase"] == "walk"]
        rows_path = args.out / (run.name + (".jsonl.gz" if args.compress_frames else ".jsonl"))
        with (gzip.open(rows_path, "wt", compresslevel=3) if args.compress_frames else rows_path.open("w")) as f:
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
