"""Write contact sheets and measure hand-marked pixel regions in RC29 captures."""

import argparse
from array import array
from collections import defaultdict
import csv
import json
import math
from pathlib import Path
import re
from statistics import median
import sys

from PIL import Image, ImageDraw


def pfm(path):
    with path.open("rb") as stream:
        if stream.readline().strip() != b"PF":
            raise ValueError(f"Expected RGB PFM in {path}")
        width, height = map(int, stream.readline().split())
        scale = float(stream.readline())
        values = array("f")
        values.frombytes(stream.read())
    if (scale < 0) != (sys.byteorder == "little"):
        values.byteswap()
    if len(values) != width * height * 3:
        raise ValueError(f"Incorrect buffer size in {path}")
    return width, height, abs(scale), values


def luminance(rgb):
    return sum(channel * weight for channel, weight in zip(rgb, (0.2126, 0.7152, 0.0722)))


def percentile(values, p):
    return sorted(values)[math.ceil(p * len(values)) - 1]


def read_evs(path):
    receipt = {}
    active = None
    for line in path.read_text(errors="replace").splitlines():
        shot = re.search(r"RC29_SHOT (\d+) ", line)
        if shot:
            active = int(shot[1])
        if "EXPOSURE|" in line and active is not None:
            receipt.setdefault(active, dict(re.findall(r"(\w+)=([^ ]+)", line.strip())))
    return receipt


def analyze(run, regions, results):
    first_row = len(results)
    for index in sorted(run.glob("*/shots.json")):
        base = index.parent / "base"
        evs = read_evs(base / "qconsole.log")
        for shot in json.loads(index.read_text()):
            label, mode = shot["label"], shot["mode"]
            if label not in regions:
                continue
            pfm_path = base / "screenshots" / f"exposure-{shot['id']:06d}.pfm"
            if not pfm_path.exists():
                continue
            width, height, scale, values = pfm(pfm_path)
            ldr_path = pfm_path.with_name(label + ".png")
            ldr = Image.open(ldr_path).convert("RGB") if mode == "beauty" and ldr_path.is_file() else None
            for name, polygon in regions[label].items():
                mask = Image.new("1", (width, height))
                ImageDraw.Draw(mask).polygon([tuple(pt) for pt in polygon], fill=1)
                pixels = mask.getdata()
                hdr, display, hdr_clip, ldr_clip = [], [], 0, 0
                for i, include in enumerate(pixels):
                    if not include:
                        continue
                    y, x = divmod(i, width)
                    p = ((height - 1 - y) * width + x) * 3
                    rgb = [channel * scale for channel in values[p:p + 3]]
                    hdr_clip += int(any(not math.isfinite(c) or abs(c) >= 65504 for c in rgb))
                    if all(math.isfinite(c) for c in rgb):
                        hdr.append(luminance(rgb))
                    if ldr:
                        rgb8 = ldr.getpixel((x, y))
                        display.append(luminance(rgb8))
                        ldr_clip += int(max(rgb8) >= 254)
                exposed = evs.get(shot["id"], {})
                if hdr:
                    results.append(dict(
                        run=run.name, session=index.parent.name, shot=label, mode=mode,
                        region=name, pixels=sum(pixels), hdr_median=median(hdr),
                        hdr_p95=percentile(hdr, .95), hdr_clip=hdr_clip / sum(pixels),
                        ldr_median=median(display) if display else "",
                        ldr_p95=percentile(display, .95) if display else "",
                        ldr_clip=ldr_clip / len(display) if display else "",
                        time=exposed.get("t", ""), origin=exposed.get("origin", ""),
                        forward=exposed.get("forward", ""), gain=exposed.get("gain", ""),
                    ))
    if len(results) == first_row:
        print(f"No matching linear captures in {run}")


def gallery(path, labels, columns=3, width=320):
    tile_h = int(width * 9 / 16) + 25
    labels = labels[:]
    if not labels:
        return
    sheet = Image.new("RGB", (width * columns, tile_h * math.ceil(len(labels) / columns)), "#202020")
    draw = ImageDraw.Draw(sheet)
    for i, (caption, file) in enumerate(labels):
        x, y = i % columns * width, i // columns * tile_h
        draw.text((x + 5, y + 5), caption, fill="white")
        if file.is_file():
            image = Image.open(file).convert("RGB")
            image.thumbnail((width, tile_h - 25))
            sheet.paste(image, (x, y + 25))
    sheet.save(path, quality=93)


def performance(logs):
    samples = defaultdict(list)
    for path in logs:
        run = path.parents[2].name
        active = None
        for line in path.read_text(errors="replace").splitlines():
            match = re.search(r"RC29_TIMER (\S+) (\d+) (\d+)", line)
            if match:
                active = (run, *match.groups())
                continue
            if "RC29_TIMER_END" in line:
                active = None
            if not active:
                continue
            fx = re.search(r"FX_FILL_SELECT\|fast=(\d+) candidates=(\d+) selected=(\d+) us=([\d.]+)", line)
            if fx and fx[1] == active[-1]:
                samples[active + ("fill_select_us",)].append(float(fx[4]))
                samples[active + ("fill_candidates",)].append(int(fx[2]))
                samples[active + ("fill_selected",)].append(int(fx[3]))
            cpu = re.search(r"\bfr:\d+ all:\s*(\d+).*\brf:\s*(\d+) bk:\s*(\d+)", line)
            if cpu:
                for key, value in zip(("com_all_ms", "render_frontend_ms", "render_backend_ms"), cpu.groups()):
                    samples[active + (key,)].append(int(value))
            gpu = re.sub(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ", "", line)
            for label, value in re.findall(r"([^:]+): (\d+\.\d+)ms", gpu):
                if label.strip() and not any(c.isdigit() for c in label[:4]):
                    samples[active + ("gpu_" + label.strip() + "_ms",)].append(float(value))
    return [
        dict(run=run, pose=pose, repeat=repeat, fast=mode, metric=metric, count=len(values),
             median=median(values), p95=percentile(values, .95), p99=percentile(values, .99))
        for (run, pose, repeat, mode, metric), values in samples.items()
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--regions", type=Path)
    parser.add_argument("--run", type=Path, action="append", default=[])
    parser.add_argument("--historic", type=Path)
    parser.add_argument("--perf-log", type=Path, action="append", default=[])
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    images = {}
    for run in args.run:
        images[run.name] = {f.stem: f for f in run.glob("*/base/screenshots/*.png")}
    if args.historic:
        images["RC historical"] = {f.stem + "-early": f for f in args.historic.glob("*.tga")}
    names = list(dict.fromkeys(label for run in images.values() for label in sorted(run)))
    for lo in range(0, len(names), 10):
        labels = []
        group = names[lo:lo + 10]
        for label in group:
            for name, shots in images.items():
                if label in shots:
                    labels.append((f"{name} | {label}", shots[label]))
        gallery(args.out / f"gallery-{lo:03d}.jpg", labels)
    if args.regions:
        results = []
        regions = json.loads(args.regions.read_text())
        for run in args.run:
            analyze(run, regions, results)
        if results:
            with (args.out / "pixels.csv").open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=results[0])
                writer.writeheader()
                writer.writerows(results)
    timings = performance(args.perf_log)
    if timings:
        with (args.out / "performance.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=timings[0])
            writer.writeheader()
            writer.writerows(timings)


if __name__ == "__main__":
    main()
