"""Measure reviewed material regions in pre-exposure PFM and final TGA pairs."""
import argparse
import csv
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

LUMA = np.array([0.2126, 0.7152, 0.0722])


def read_pfm(path):
    with path.open("rb") as stream:
        if stream.readline().strip() != b"PF":
            raise ValueError(f"Expected RGB PFM: {path}")
        width, height = map(int, stream.readline().split())
        scale = float(stream.readline())
        if scale == 0:
            raise ValueError(f"Invalid PFM scale: {path}")
        data = np.frombuffer(stream.read(), "<f4" if scale < 0 else ">f4")
    return data.reshape(height, width, 3)[::-1] * abs(scale)


def edges(rgb, mask):
    return np.concatenate((
        (rgb[1:] - rgb[:-1])[mask[1:] & mask[:-1]],
        (rgb[:, 1:] - rgb[:, :-1])[mask[:, 1:] & mask[:, :-1]],
    ))


def srgb_decode(ldr):
    value = ldr / 255.0
    return np.where(value <= .04045, value / 12.92, ((value + .055) / 1.055) ** 2.4)


def metrics(hdr, ldr, mask):
    if not mask.any() or not np.isfinite(hdr[mask]).all():
        raise ValueError("Mask is empty or HDR has nonfinite samples")
    linear = srgb_decode(ldr)
    channel_delta = np.abs(edges(np.log2(np.maximum(hdr, 1e-6)), mask))
    saturated = ldr == 255
    both_clipped = np.concatenate((
        (saturated[1:] & saturated[:-1])[mask[1:] & mask[:-1]],
        (saturated[:, 1:] & saturated[:, :-1])[mask[:, 1:] & mask[:, :-1]],
    ))
    details = channel_delta >= .1
    equal_output = edges(ldr.astype(np.int16), mask) == 0
    ldr_details = np.abs(edges(np.log2(np.maximum(linear @ LUMA, 1e-6)), mask))
    hdr_details = np.abs(edges(np.log2(np.maximum(hdr @ LUMA, 1e-6)), mask))
    values = dict(
        pixels=int(mask.sum()),
        hdrY=float(np.mean(hdr[mask] @ LUMA)),
        ldrY=float(np.mean(linear[mask] @ LUMA)),
        hdrContrastEV=float(np.median(hdr_details)),
        ldrContrastEV=float(np.median(ldr_details)),
    )
    for i, channel in enumerate("RGB"):
        values["clip" + channel] = np.mean(saturated[mask, i])
        values["nearWhite" + channel] = np.mean(ldr[mask, i] >= 250)
        edge_count = max(1, np.count_nonzero(details[:, i]))
        values["lostEdge" + channel] = np.count_nonzero((details & both_clipped)[:, i]) / edge_count
        values["flatEdge" + channel] = np.count_nonzero((details & equal_output)[:, i]) / edge_count
    return values


def samples(case, regions):
    home = case / "home/OpenJK"
    captures = json.loads((case / "manifest.json").read_text())["captures"]
    log = (home / "qconsole.log").read_text(errors="replace")
    exposure = {}
    pending = None
    for line in log.splitlines():
        captured = re.search(r"ExposureCapture id=(\d+) frame=(\d+) time=(\d+)", line)
        if captured:
            capture, frame, time = map(int, captured.groups())
            if capture in exposure:
                raise ValueError(f"Capture {capture} was reused in {case.name}")
            pending = (capture, frame, time)
        elif pending and "EXPOSURE|" in line:
            row = dict(re.findall(r"(\w+)=([^\s]+)", line))
            capture, frame, time = pending
            if (int(row["frame"]), int(row["t"])) == (frame, time):
                exposure[capture] = row
            pending = None
    for name, number in captures.items():
        if name not in regions:
            continue
        hdr = read_pfm(home / "screenshots" / f"exposure-{number:06d}.pfm")
        ldr = np.asarray(Image.open(home / "screenshots" / f"{name}.tga").convert("RGB"))
        if hdr.shape != ldr.shape:
            raise ValueError(f"HDR and LDR size mismatch in {case.name}/{name}")
        for region, corners in regions[name].items():
            mask = Image.new("1", (ldr.shape[1], ldr.shape[0]))
            ImageDraw.Draw(mask).polygon([tuple(point) for point in corners], fill=1)
            row = exposure[number]
            values = dict(case=case.name, shot=name, region=region, frame=row["frame"],
                          time=row["t"], camera=row["mode"], meter=row["meter"],
                          origin=row["origin"], direction=row["forward"],
                          ev=row["applied"], gain=row["gain"], target=row["target"], p92=row["p92"])
            yield {**values, **metrics(hdr, ldr, np.asarray(mask))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("regions", type=Path, help="JSON shot -> region -> polygon in top-left coordinates")
    parser.add_argument("output", type=Path)
    parser.add_argument("runs", type=Path, nargs="+")
    args = parser.parse_args()
    regions = json.loads(args.regions.read_bytes())
    rows = [row for case in args.runs for row in samples(case, regions)]
    with args.output.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
