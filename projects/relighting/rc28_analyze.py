"""Summarize RC28 model traces and build matched screenshot sheets."""

import argparse
import csv
import json
import math
from pathlib import Path
import re
from statistics import median

from PIL import Image, ImageDraw

from rc29_analyze import pfm, percentile


STYLE_CONFIGSTRING = 744  # CS_LIGHT_STYLES in the SP protocol


def read_log(base):
    return re.sub(r"\^[0-9]", "", (base / "qconsole.log").read_text(errors="replace"))


def split_records(log, marker, end=None):
    pattern = rf"{marker} ([^\n]+)\n"
    hits = list(re.finditer(pattern, log))
    for index, hit in enumerate(hits):
        stop = hits[index + 1].start() if index + 1 < len(hits) else len(log)
        part = log[hit.end():stop]
        yield hit[1], part.split(end, 1)[0] if end else part


def grid_records(log):
    for match in re.finditer(
        r"GridStart (\d+) (\S+) (\d+) ([^\n]+)\n((?:(?!GridStart ).)*?)"
        r"GridResult (\S+) ([^\n]+)\n([^\n]*GridAudit [^\n]+)?",
        log, re.S,
    ):
        frame, actor, model, coords, details, result, properties, audit = match.groups()
        audit = dict(re.findall(r"(\w+)=([^\s]+)", audit or ""))
        yield dict(
            frame=int(frame), actor=actor, model=int(model), xyz=list(map(float, coords.split())),
            result=result, **dict(re.findall(r"(\w+)=([^\s]+)", properties)),
            audit=audit, rays=re.findall(r"GridRay ([^\n]+)", details),
            styles=re.findall(r"GridStyle ([^\n]+)", details),
            direct=re.findall(r"(?:ObjectDirect|ObjectSpotPair) receiver ([^\n]+)", details),
        )


def inspect_shot(base, part, shot, region):
    target = shot["xyz"]
    records = list(grid_records(part))
    matches = [r for r in records if int(r["actor"], 16) and
               math.dist(target, r["xyz"]) <= 0.126]
    probes = [r for r in records if not int(r["actor"], 16)]
    row = dict(label=shot["label"], expected=target, matched=len(matches), probe=probes[0] if probes else None)
    row["actor"] = matches[-1] if matches else None
    row["nearby_actor_xyz"] = sorted({tuple(r["xyz"]) for r in records if int(r["actor"], 16)},
                                     key=lambda point: math.dist(point, target))[:3]
    row["legacy_rgb"] = re.findall(r"GridLegacy ([^\n]+)", part)[:1]
    configstrings = dict(re.findall(r"\b(7[4-9]\d|8[0-9]\d): ([a-z]+)\b", part))
    row["styles"] = {style: [configstrings.get(str(STYLE_CONFIGSTRING + 3 * style + channel))
                              for channel in range(3)] for style in (1, 32, 38, 39, 40, 44)}
    row["exposure"] = re.findall(r"EXPOSURE\|([^\n]+)", part)[:1]
    capture = re.search(r"ExposureCapture id=(\d+) frame=(\d+) time=(\d+)", part)
    row["capture_time"] = int(capture[3]) if capture and int(capture[1]) == shot["id"] else None
    if region:
        width, height, scale, values = pfm(base / "screenshots" / f"exposure-{shot['id']:06d}.pfm")
        x0, y0, x1, y1 = region
        if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
            raise ValueError(f"Region is outside {width}x{height}: {region}")
        offsets = [((height - 1 - y) * width + x) * 3 for y in range(y0, y1) for x in range(x0, x1)]
        row["linear_rgb"] = [median(values[offset + c] * scale for offset in offsets) for c in range(3)]
        row["region"] = region
    return row


def timing(log):
    rows = {}
    for label, part in split_records(log, "RC28_PERF", "RC28_PERF_END"):
        frames = {}
        modes = {}
        for frame, _, casts, misses, cycles in re.findall(
            r"GridWork (\d+) (\S+) (\d+) (\d+) ([.\d]+)", part
        ):
            entry = frames.setdefault(frame, [0, 0, 0, 0, 0.0])
            entry[0] += int(casts)
            entry[1] += int(misses)
            entry[2] += float(cycles)
            entry[3] += 1
        for frame, elapsed, _, _ in re.findall(r"GridActor (\d+) ([.\d]+) (\d+) (\S+)", part):
            frames[frame][4] += float(elapsed)
        for frame, _, enabled, _, _ in re.findall(r"GridSearch (\d+) (\S+) (\d+) (\d+) (\d+)", part):
            modes[frame] = int(enabled)
        cpu = [int(x) for x in re.findall(r"\ball:\s*(\d+)", part)]
        gpu = [float(x) for x in re.findall(r"Main View(?: \d+)?\s*:\s*([\d.]+)ms", part)]
        poses = re.findall(r"maps/[^ \n]+ \([^\n]+", part)
        if len(poses) != 2 or len(set(poses)) != 1:
            raise ValueError(f"Unstable timing camera at {label}: {poses}")
        if label.endswith("-cache"):
            for mode in (0, 1):
                subset = {frame: work for frame, work in frames.items() if modes.get(frame) == mode}
                rows[f"{label}-{mode}"] = dict(grid_work=subset, cpu=[], gpu_main=[], pose=poses[0])
        else:
            rows[label] = dict(grid_work=frames, cpu=cpu, gpu_main=gpu, pose=poses[0])
    return rows


def sheet(out, runs, labels, size=(420, 236)):
    width, height = size
    line = height + 23
    image = Image.new("RGB", (width * len(runs), line * len(labels)), (28, 29, 33))
    draw = ImageDraw.Draw(image)
    for col, (run, base) in enumerate(runs):
        for row, label in enumerate(labels):
            path = base / "screenshots" / f"{label}.png"
            if not path.is_file():
                continue
            x, y = col * width, row * line
            draw.text((x + 8, y + 5), f"{run.name}  |  {label}", fill=(230, 230, 230))
            with Image.open(path) as shot:
                image.paste(shot.convert("RGB").resize(size, Image.Resampling.LANCZOS), (x, y + 23))
    image.save(out, quality=94)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--regions", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    regions = json.loads(args.regions.read_text()) if args.regions else {}
    all_rows, all_timing, boundary, runs = {}, {}, {}, []
    perf = []
    for run in args.runs:
        manifest = json.loads((run / "manifest.json").read_text())
        base = run / "home/base"
        log = read_log(base)
        parts = {int(key.split()[0]): part for key, part in split_records(log, "RC28_SHOT")}
        if manifest["shots"]:
            runs.append((run, base))
            all_rows[run.name] = [
                inspect_shot(base, parts[shot["id"]], shot, regions.get(shot["label"].split("-dx", 1)[0]))
                for shot in manifest["shots"]
            ]
        boundary[run.name] = [
            list(grid_records(part.split("RC28_MAP_END", 1)[0]))
            for part in log.split("RC28_BOUNDARY\n")[1:]
        ]
        all_timing[run.name] = timing(log)
        for label, data in all_timing[run.name].items():
            work = list(data["grid_work"].values())
            for key, values in (("casts", [row[0] for row in work]), ("misses", [row[1] for row in work]),
                                ("cycles", [row[2] for row in work]), ("queries", [row[3] for row in work]),
                                ("grid_us", [row[4] for row in work]), ("cpu", data["cpu"]), ("gpu_main", data["gpu_main"])):
                if values:
                    perf.append([run.name, label, key, len(values), median(values),
                                 percentile(values, .95), percentile(values, .99)])
    for name, data in (("samples", all_rows), ("timing", all_timing), ("boundaries", boundary)):
        (args.out / f"{name}.json").write_text(json.dumps(data, indent=2))
    with (args.out / "timing.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["run", "point", "metric", "n", "median", "p95", "p99"])
        writer.writerows(perf)
    if runs:
        labels = list(dict.fromkeys(row["label"] for rows in all_rows.values() for row in rows))
        for i in range(0, len(labels), 6):
            sheet(args.out / f"frames-{i//6 + 1}.jpg", runs, labels[i:i + 6])


if __name__ == "__main__":
    main()
