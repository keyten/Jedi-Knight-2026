"""Measure skin, lighting-grid provenance and frame timings for RC29B."""

import argparse
from collections import defaultdict
import csv
import gzip
import json
import lzma
from pathlib import Path
import re
import struct
import zipfile

import numpy as np
from PIL import Image, ImageDraw


LUMA = np.array([.2126, .7152, .0722])
STATUE = np.array([14483.25, -492.75, -3108.75])
# Interior of the forehead, cheek and jaw. The eyes, lips, silhouette and
# background are excluded. The wider original RC29 region is retained too.
SKIN = [[(320, 122), (324, 122), (327, 125), (321, 126)],
        [(317, 130), (320, 131), (326, 132), (325, 135), (318, 136)],
        [(318, 138), (325, 138), (323, 141), (319, 141)]]
SURFACES = {
    "plinth": [(119, 167), (157, 167), (157, 197), (119, 197)],
    "ramp": [(429, 199), (468, 188), (471, 209), (434, 217)],
}


def read_pfm(path):
    opener = lzma.open if path.suffix == ".xz" else gzip.open
    with opener(path, "rb") as stream:
        if stream.readline().strip() != b"PF":
            raise ValueError(f"Expected RGB PFM: {path}")
        width, height = map(int, stream.readline().split())
        scale = float(stream.readline())
        pixels = np.frombuffer(stream.read(), "<f4" if scale < 0 else ">f4")
    return pixels.reshape(height, width, 3)[::-1] * abs(scale)


def get_mask(width, height, polygons):
    mask = Image.new("1", (width, height))
    draw = ImageDraw.Draw(mask)
    for polygon in polygons:
        draw.polygon([tuple(point) for point in polygon], fill=1)
    return np.asarray(mask)


def receipt(log):
    frames, markers, ids = {}, {}, {}
    shot = None
    for line in log.splitlines():
        found = re.search(r"RC29B_SHOT (\S+)", line)
        if found:
            shot = found[1]
        capture = re.search(r"ExposureCapture id=(\d+) frame=(\d+)", line)
        if capture:
            ids[int(capture[1])] = int(capture[2])
        if "EXPOSURE|" in line:
            fields = dict(re.findall(r"(\w+)=([^ ]+)", line.split("EXPOSURE|")[1]))
            frame = int(fields["frame"])
            frames[frame] = fields
            if shot is not None:
                markers.setdefault(shot, frame)
    return frames, markers, ids


def image_stats(run, manifest, log, regions):
    frames, markers, ids = receipt(log)
    screenshots = run / "home/base/screenshots"
    for shot in manifest["shots"]:
        label = shot["label"]
        hdr_id = shot["hdr"]
        frame = ids[hdr_id] if hdr_id else markers.get(label)
        ev = frames.get(frame, {})
        picture = None
        if shot["png"]:
            with Image.open(screenshots / f"{label}.png") as image:
                picture = np.asarray(image.convert("RGB"))
        hdr = None
        if hdr_id:
            capture = screenshots / f"exposure-{hdr_id:06d}.pfm.xz"
            hdr = read_pfm(capture if capture.is_file() else capture.with_suffix(".gz"))
        reference = picture if picture is not None else hdr
        height, width = reference.shape[:2]
        if (width, height) != (640, 360):
            raise ValueError("The drawn masks require 640x360 images")
        pose = re.match(r"(entrance|portal|statue)-(face|back|auto)-", label)
        key = f"{pose[1]}-{('face' if pose[2] == 'auto' else pose[2])}" if pose else None
        if label in ("turn-mid", "turn-settled", "statue-minus-ev") or label.startswith("statue-headroom-"):
            key = "statue-face"
        if key:
            areas = {name: [shape] for name, shape in regions[f"kor2-{key}"].items()}
            if key == "statue-face":
                areas.update(skin=SKIN, **{name: [poly] for name, poly in SURFACES.items()})
        else:
            areas = {"screen": [[(0, 0), (639, 0), (639, 359), (0, 359)]]}
        for name, polygons in areas.items():
            mask = get_mask(width, height, polygons)
            row = dict(run=run.name, shot=label, region=name, n=int(mask.sum()),
                       ev=ev.get("applied"), gain=ev.get("gain"), frame=frame,
                       time=ev.get("t"), raw=ev.get("raw"), requested=ev.get("requested"),
                       adapted=ev.get("adapted"), p92=ev.get("p92"), origin=ev.get("origin"),
                       forward=ev.get("forward"))
            if hdr is not None:
                rgb = hdr[mask].astype(np.float64)
                if not np.isfinite(rgb).all():
                    raise ValueError(f"Non-finite values in {run.name} / {label} / {name}")
                y = rgb @ LUMA
                row.update(linear_median=np.median(y), linear_p95=np.percentile(y, 95),
                           exposed_median=np.median(y) * float(ev["gain"]),
                           exposed_p95=np.percentile(y, 95) * float(ev["gain"]))
            if picture is not None:
                rgb = picture[mask]
                y = rgb @ LUMA
                p05, p50, p95 = np.percentile(y, [5, 50, 95])
                row.update(display_median=p50, display_p95=p95, display_span=p95 - p05,
                           clip_any_pct=100 * np.mean(rgb.max(axis=1) >= 254),
                           clip_all_pct=100 * np.mean(rgb.min(axis=1) >= 254))
            yield row


def timers(run, log):
    samples = defaultdict(list)
    window = None
    timer = re.compile(r"(Gameplay exposure|Main View|Post processing)(?: \d+)?: (\d+\.\d+)ms")
    for line in log.splitlines():
        begin = re.search(r"RC29B_TIMER (\d+) (\d+)", line)
        if begin:
            window = (int(begin[1]), int(begin[2]))
        elif "RC29B_TIMER_END" in line:
            window = None
        elif window is not None:
            for label, duration in timer.findall(line):
                samples[window + (label,)].append(float(duration))
            cpu = re.search(r"\bfr:\d+ all:\s*(\d+)", line)
            if cpu:
                samples[window + ("com_all",)].append(float(cpu[1]))
    if "RC29B_TIMER " in log and sum(key[2] == "Main View" for key in samples) != 8:
        raise RuntimeError(f"Missing Main View timing windows in {run}")
    for (repeat, rolloff, name), values in sorted(samples.items()):
        # GPU queries are reported a few frames late.
        settled = values[5:-5]
        if len(settled) < 100:
            raise RuntimeError(f"Too few samples for {name} in window {repeat}")
        p50, p95, p99 = np.percentile(settled, [50, 95, 99])
        yield dict(run=run.name, repeat=repeat, rolloff=rolloff, timer=name,
                   n=len(settled), p50_ms=p50, p95_ms=p95, p99_ms=p99)


def occlusion(tri, point, end):
    # Two-sided open segment against the OC01 triangles. This is a geometric
    # cross-check of the file, separate from the engine's collision traces.
    delta = end - point
    edge1, edge2 = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    cross = np.cross(delta, edge2)
    det = np.einsum("ij,ij->i", edge1, cross)
    keep = np.abs(det) > 1e-8
    det, edge1, edge2, cross = det[keep], edge1[keep], edge2[keep], cross[keep]
    offset = point - tri[keep, 0]
    u = np.einsum("ij,ij->i", offset, cross) / det
    cross = np.cross(offset, edge1)
    v = cross @ delta / det
    t = np.einsum("ij,ij->i", edge2, cross) / det
    hits = t[(u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6) & (t < 1 - 1e-6)]
    return float(hits.min()) if hits.size else None


def direct_rect(shape, radius, triangles):
    # Four area samples, following the bake's distance and range conventions.
    # Return isolated E/pi at the point for three test normals in world space.
    center = np.array(shape["center"])
    forward, right = np.array(shape["direction"]), np.array(shape["right"])
    up = np.cross(forward, right)
    width, height = shape["size"]
    from_center = STATUE - center
    nearest = from_center - np.clip(from_center @ right, -width/2, width/2) * right
    nearest -= np.clip(from_center @ up, -height/2, height/2) * up
    fade = max(0, 1 - (np.linalg.norm(nearest) / radius)**4)**2
    facing = max(0, from_center @ forward)
    result = np.zeros(3)
    visible = 0
    for x, y in ((-1, -1), (-1, 1), (1, -1), (1, 1)):
        end = center + x * width * .25 * right + y * height * .25 * up
        delta = end - STATUE
        distance = np.linalg.norm(delta)
        if occlusion(triangles, STATUE, end - delta / distance * .1) is not None:
            continue
        visible += 1
        solid_angle = min(np.pi / 2, width * height * .25 * facing / distance**3)
        direction = delta / distance
        result += np.maximum(0, [direction[0], -direction[0], direction[2]]) * solid_angle
    return dict(visible_samples=visible, test_normals=["+X", "-X", "+Z"],
                y_nits=(result * shape["luminanceNits"] * fade / np.pi).tolist())


def grid(repo):
    rc = repo / "build/lighting-rc/improv_20_lightscene.pk3"
    stock = repo / "build/campaign19/sp/install/base/assets0.pk3"
    prefix = "maps/kor2/lighting/grid"
    node_type = np.dtype([("id", "<u4"), ("l2", "<f4", (9, 3))])
    placements = np.dtype([("delta", "<f4", 3), ("reason", "<u4")])
    with zipfile.ZipFile(rc) as archive, zipfile.ZipFile(stock) as assets:
        bsp = assets.read("maps/kor2.bsp")
        meta = json.loads(archive.read(prefix + ".json"))
        nodes = np.frombuffer(archive.read(prefix + ".bin"), node_type)
        offsets = np.frombuffer(archive.read(prefix + ".pos"), placements)
        triangles = np.frombuffer(archive.read(prefix + ".oc1"), "<f4", offset=132).reshape(-1, 3, 3)
        scene = json.loads(archive.read("maps/kor2.lightscene.json"))

    def lump(index):
        offset, size = struct.unpack_from("<II", bsp, 8 + 8 * index)
        return bsp[offset:offset + size]

    data = np.frombuffer(lump(15), dtype=np.uint8).reshape(-1, 30)
    ids = np.frombuffer(lump(17), dtype="<u2")
    base, step = np.array(meta["origin"]), np.array(meta["step"])
    dims = meta["dimensions"]
    point = (STATUE - base) / step
    cell = np.floor(point).astype(int)
    fraction = point - cell
    rows = []
    for mask in range(8):
        corner = (mask >> np.arange(3)) & 1
        coord = cell + corner
        index = int(coord @ [1, dims[0], dims[0] * dims[1]])
        origin = base + coord * step
        weight = float(np.prod(np.where(corner, fraction, 1 - fraction)))
        at = int(np.searchsorted(nodes["id"], index))
        have_sh = at < len(nodes) and nodes["id"][at] == index
        shifted = origin + offsets["delta"][at] if have_sh else origin
        sample = data[ids[index]]
        rows.append(dict(index=index, record=int(ids[index]), weight=weight,
                         xyz=origin.tolist(), sh_xyz=shifted.tolist() if have_sh else None,
                         oc01_hit=occlusion(triangles, STATUE, shifted),
                         styles=sample[24:28].tolist(),
                         ambient=sample[:12].reshape(4, 3).tolist(),
                         direct=sample[12:24].reshape(4, 3).tolist(),
                         sh_dc=(nodes["l2"][at, 0, :] * .282094792).tolist() if have_sh else None))
    nearest = max(rows, key=lambda row: row["weight"])
    # BSP grid bytes prior to per-style color, normal evaluation and PBR conversion.
    ambient = sum(row["weight"] * np.array(row["ambient"]) for row in rows)
    direct = sum(row["weight"] * np.array(row["direct"]) for row in rows)
    ents = []
    for block in re.findall(r"\{([^{}]*)\}", lump(0).decode("ascii", errors="replace")):
        ents.append(dict(re.findall(r'"([^"]+)"\s+"([^"]*)"', block)))
    nearby_fx = []
    for index, entity in enumerate(ents):
        if entity.get("classname") == "fx_runner" and entity.get("origin"):
            xyz = np.fromstring(entity["origin"], sep=" ")
            distance = float(np.linalg.norm(STATUE - xyz))
            if distance < 400:
                nearby_fx.append(dict(index=index, origin=xyz.tolist(), distance=distance,
                                      file=entity["fxFile"], spawnflags=entity.get("spawnflags"),
                                      oc01_hit=occlusion(triangles, STATUE, xyz)))
    emitters = []
    for source in scene["sources"]:
        shape = source["emitter"]
        origin = shape.get("center")
        if not origin or not source["channels"]["objects"]:
            continue
        distance = float(np.linalg.norm(STATUE - origin))
        if distance > source.get("rangeWorld", 0):
            continue
        emitters.append(dict(id=source["id"], kind=shape["kind"], origin=origin,
                             distance=distance, oc01_center_hit=occlusion(triangles, STATUE, origin),
                             source=source.get("origin"), fx=source.get("efxBounce"),
                             direct=direct_rect(shape, source["rangeWorld"], triangles)
                             if shape["kind"] == "rect" and source["channels"]["direct"] else None))
    return dict(statue=STATUE.tolist(), corners=rows, nearest_bsp_index=nearest["index"],
                weighted_bsp_ambient=ambient.tolist(), weighted_bsp_direct=direct.tolist(),
                nearby_bsp_fx=nearby_fx,
                visible_sh_weight=sum(row["weight"] for row in rows
                                      if row["sh_dc"] is not None and row["oc01_hit"] is None),
                emitters=sorted(emitters, key=lambda row: row["distance"]))


def write_csv(path, rows):
    if rows:
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
            writer.writeheader()
            writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("runs", nargs="+", type=Path)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True)
    regions = json.loads(Path(__file__).with_name("rc29_regions.json").read_text())
    images, performance = [], []
    for run in args.runs:
        manifest = json.loads((run / "manifest.json").read_text())
        log = (run / "home/base/qconsole.log").read_text(errors="replace")
        images.extend(image_stats(run, manifest, log, regions))
        performance.extend(timers(run, log))
    write_csv(args.out / "pixels.csv", images)
    write_csv(args.out / "performance.csv", performance)
    (args.out / "grid.json").write_text(json.dumps(grid(args.repo), indent=2) + "\n")


if __name__ == "__main__":
    main()
