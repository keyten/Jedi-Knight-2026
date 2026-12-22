"""Audit stock light styles against the SH8 release and replay them in hidden SP."""

import argparse
from collections import Counter
import csv
import hashlib
from itertools import product
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
from zipfile import ZipFile


MAPS = dict(t3_bounty=2082, kor2=1256, kor1=450, t3_stamp=246, t1_fatal=71)
CONTROL = (-2016, 2848, -2728)
KOR1 = "6f70c0e44ed63ab8f73a4739e2697d4ed500b1d75bc46697a2e797a05e918223"
STOCK = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Jedi Academy\GameData\base")
ARCHIVE = "rooms8-tube11-interiors"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_digest(path):
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def entities(lump):
    return [dict(re.findall(r'"([^"]*)"\s+"([^"]*)"', e))
            for e in re.findall(r"\{([^{}]*)\}", lump.decode("latin1"))]


def channels(record):
    return [(style, record[slot*3:slot*3+3], record[12+slot*3:15+slot*3])
            for slot, style in enumerate(record[24:28]) if style not in (0, 255)]


def indexed_grid(bsp):
    lumps = [bsp[offset:offset+size] for offset, size in struct.iter_unpack("<ii", bsp[8:152])]
    records = [lumps[15][i:i+30] for i in range(0, len(lumps[15]), 30)]
    return records, [i for (i,) in struct.iter_unpack("<H", lumps[17])], entities(lumps[0])


def xyz_of(index, layout):
    nx, ny, _ = layout["dimensions"]
    z, rem = divmod(index, nx * ny)
    y, x = divmod(rem, nx)
    return [o + i * s for o, i, s in zip(layout["origin"], (x, y, z), layout["step"])]


def corners(point, layout):
    q = [(x-o)/s for x,o,s in zip(point, layout["origin"], layout["step"])]
    nx, ny, nz = layout["dimensions"]
    if not all(0 <= x <= n-1 for x,n in zip(q, (nx, ny, nz))):
        return
    low = [min(math.floor(x), n-2) for x,n in zip(q, (nx, ny, nz))]
    frac = [x-i for x,i in zip(q, low)]
    for mask in product((0, 1), repeat=3):
        x, y, z = [i+j for i,j in zip(low, mask)]
        weight = math.prod(f if b else 1-f for f,b in zip(frac, mask))
        if weight > 0:
            yield x + nx*(y + ny*z), weight


def summary(point, layout, grid):
    styled = {}
    for index, weight in corners(point, layout):
        for style, ambient, direct in grid.get(index, ()):
            out = styled.setdefault(style, [0.] * 6)
            for i, v in enumerate(ambient + direct):
                out[i] += weight * v
    return styled


def audit(source, out):
    archive = source / (ARCHIVE + ".zip")
    expected = (source / (ARCHIVE + ".sha256")).read_text().split()[0].lower()
    require(file_digest(archive) == expected, "SH8 archive checksum")
    field = (source / "field/review.csv").open(newline="", encoding="utf-8")
    with field as stream:
        rows = list(csv.DictReader(stream))
    package = out / "package"
    stock = out / "stock/base"
    stock.mkdir(parents=True, exist_ok=False)
    for i in range(4):
        name = f"assets{i}.pk3"
        shutil.copyfile(STOCK/name, stock/name)
    results = {}
    representatives = {}
    with ZipFile(stock/"assets0.pk3") as pk3, ZipFile(archive) as bundle:
        manifest = json.loads(bundle.read("manifest.json"))
        require(len(manifest) == 34, "SH8 campaign count")
        with (out/"bsp-styled.csv").open("w", newline="", encoding="utf-8") as stream, \
             (out/"field-styled.csv").open("w", newline="", encoding="utf-8") as field_out:
            csv_nodes = csv.writer(stream)
            csv_nodes.writerow(("map", "index", "x", "y", "z", "style", "ambient", "direct"))
            csv_field = csv.writer(field_out)
            csv_field.writerow(("map", "x", "y", "z", "clear", "near", "traceDC",
                                "weightedStyledRGB"))
            for name in sorted(manifest):
                raw = pk3.read(f"maps/{name}.bsp")
                bsp_sha = digest(raw)
                if name == "kor1":
                    require(bsp_sha == KOR1, "stock kor1 BSP checksum")
                prefix = f"maps/{name}/lighting/"
                layout = json.loads(bundle.read(prefix + "grid.json"))
                require(layout["bspSha256"] == bsp_sha, name + " BSP checksum")
                records, lookup, ents = indexed_grid(raw)
                require(len(lookup) == math.prod(layout["dimensions"]), name + " BSP grid size")
                styled_records = {i: s for i,r in enumerate(records) if (s := channels(r))}
                grid = {i: styled_records[r] for i,r in enumerate(lookup) if r in styled_records}
                if not grid:
                    continue
                counts = Counter()
                for i, styles in grid.items():
                    for style, ambient, direct in styles:
                        counts[str(style) + (" live" if any(ambient + direct) else " empty")] += 1
                        csv_nodes.writerow((name, i, *xyz_of(i, layout), style,
                                            ambient.hex(), direct.hex()))
                require(name in MAPS, "unexpected styled map: " + name)
                scene_file = f"maps/{name}.lightscene.json"
                scene_bytes = bundle.read(scene_file)
                require(digest(scene_bytes) == manifest[name]["sha256"] == layout["sceneSha256"],
                        name + " source scene checksum")
                scene = json.loads(scene_bytes)
                field_meta = json.loads((source/"field"/(name+".json")).read_bytes())
                require(field_meta["scene"]["bsp"] == bsp_sha and
                        field_meta["scene"]["scene"] == digest(scene_bytes) and
                        field_meta["layer"] == digest(bundle.read(prefix + "grid.sh1")),
                        name + " field provenance")
                layers = [m for m in bundle.namelist() if m.startswith(prefix)]
                for member in [scene_file, *layers]:
                    bundle.extract(member, package)
                with (package/(prefix + "grid.bin")).open("rb") as data:
                    overlap = sum(i in grid for i, *_ in struct.iter_unpack("<I27f", data.read()))
                shifts = []
                points = {}
                for row in rows:
                    if row["map"] != name or row["status"] != "style":
                        continue
                    p = tuple(float(row[a]) for a in "xyz")
                    values = summary(p, layout, grid)
                    require(bool(values), (name, p, "no weighted style"))
                    live = any(any(v) for v in values.values())
                    csv_field.writerow((name, *p, row["clear"], row["near"], row["trace"], json.dumps(values)))
                    if row["clear"] == "1":
                        shifts.append((p, values, live, float(row["trace"])))
                        points[",".join(map(str, p))] = [live, float(row["trace"])]
                require(len(shifts) == MAPS[name], name + " clear count")
                curves = {k: v for k,v in ents[0].items() if k.startswith("ls_")}
                switches = {i: e for i,e in enumerate(ents) if e["classname"] == "light" and
                            e.get("targetname") and e.get("style", "0") != "0"}
                source_links = [s["id"] for s in scene["sources"]
                                if s["origin"].get("entity") in switches or
                                s["origin"].get("fxEntity") in switches]
                recipients = {e["targetname"] for e in switches.values()}
                triggers = {i: e for i,e in enumerate(ents) if any(
                    "target" in k and v in recipients for k,v in e.items() if k != "targetname")}
                best_live = max((r for r in shifts if r[2]), key=lambda r: max(map(sum, r[1].values())))
                empty = [r for r in shifts if not r[2]]
                sample = [best_live[0]]
                if empty:
                    sample.append(max(empty, key=lambda r: r[3])[0])
                if name == "kor1":
                    sample.insert(0, CONTROL)
                representatives[name] = dict(probes=sample, points=points, switches=switches)
                results[name] = dict(bsp=bsp_sha, nodes=len(lookup), styled=len(grid), counts=counts,
                                     overlap=overlap, curves=curves, switches=switches,
                                     triggers=triggers, sourceLinks=source_links,
                                     sceneObjects=sum(s["channels"]["objects"] for s in scene["sources"]),
                                     sceneFX=sum("fxEntity" in s["origin"] for s in scene["sources"]),
                                     sceneFXObjects=sum("fxEntity" in s["origin"] and s["channels"]["objects"]
                                                        for s in scene["sources"]),
                                     sceneFXBounce=sum(bool(s.get("efxBounce")) or bool(s.get("transport", {}).get("efxBounce"))
                                                       for s in scene["sources"]),
                                     od=json.loads(bundle.read(f"receipts/{name}/od.json")),
                                     clear=len(shifts), clearEmpty=len(empty),
                                     emptyZero=sum(r[3] == 0 for r in empty),
                                     liveZero=sum(r[3] == 0 for r in shifts if r[2]),
                                     bestLive=best_live, probes=sample)
                if name == "kor1":
                    results[name]["control"] = [
                        [xyz_of(i, layout), w, list(records[lookup[i]][24:28]),
                         [(s, list(a), list(d)) for s,a,d in grid.get(i, ())]]
                        for i,w in corners(CONTROL, layout)]
                print(name, counts, "clear empty", len(empty), "probes", sample, flush=True)
    require(set(results) == set(MAPS), "styled map inventory")
    write_json(out/"audit.json", dict(sha256=expected, maps=results))
    write_json(out/"probes.json", representatives)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="SH8 directory in main checkout")
    parser.add_argument("out", type=Path, help="new audit directory in this worktree")
    args = parser.parse_args()
    audit(args.source.resolve(), args.out.resolve())


if __name__ == "__main__":
    main()
