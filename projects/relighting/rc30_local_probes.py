"""Add a bounded 32-unit SH patch to the RC30B package."""
import argparse
from contextlib import ExitStack
from copy import copy
import json
from pathlib import Path
import struct
import subprocess
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

import numpy as np

from . import adaptive_grid as ag, object_campaign as od
from . import object_spot_pair as spots
from .motion_repair import bake_vertices
from .sh17 import Resources, file_hash

bg = ag.bg
STEP = 32
RC = "ea34873b5bab50cdc5149608b7c6f8afcb0e7d88f3b87d7d978abdb92311a802"
# Cover the short BSP sections joined to the documented transitions.
CORES = {
    "taspir1": [(-1472, y, 1280) for y in range(1728, 1857, STEP)],
    "kor2": [(x, 2624, -3040) for x in range(11488, 11553, STEP)],
}
SIDE_CARS = {
    "taspir1": {"sh1", "od2", "od3"},
    "kor2": {"sh1", "od2"},
}


def key(scene, index):
    return scene["sources"][index]["id"] if index >= 0 else scene["environment"]["directional"]["kind"]


def inspect(archive, root, resources, name):
    prefix = f"maps/{name}/lighting/grid."
    present = {n.removeprefix(prefix) for n in archive.namelist() if n.startswith(prefix)}
    fixed = {"bin", "json", "pos", "rho", "oc1", "alpha.json"}
    if present != fixed | SIDE_CARS[name]:
        raise ValueError(f"{name}: unexpected dependencies {sorted(present)}")
    for member in [f"maps/{name}.lightscene.json", *(prefix+ext for ext in present)]:
        archive.extract(member, root)
    maps = root/"maps"
    folder = maps/name/"lighting"
    manifest = {name: {"sha256": bg.sha((maps/(name+".lightscene.json")).read_bytes())}}
    scene = ag.Scene(name, root, maps, resources, None, manifest)
    data = json.loads((folder/"grid.sh1").read_bytes())
    layer = data.pop("sha256")
    if bg.sha(ag.cpu.encode(data)) != layer or scene.alpha_hash != data["settings"]["alphaVisibility"]:
        raise ValueError(f"{name}: SH inputs changed")
    origin, step, dims = scene.layout
    for core in np.asarray(CORES[name]):
        if np.any((core-origin) % STEP) or np.any(core < origin) or np.any(core+STEP > origin+step*(dims-1)):
            raise ValueError(f"{name}: core off lattice")
    base = len(scene.coarse)
    count = len(data["nodes"])
    for ext in SIDE_CARS[name]-{"sh1"}:
        raw = (folder/("grid."+ext)).read_bytes()
        if (raw[:4] != ("OD0" + ext[-1]).encode() or
                raw[4:68] != scene.identity["base"].encode() or raw[68:132] != layer.encode() or
                raw[132:196] != bg.sha(raw[196:]).encode()):
            raise ValueError(f"{name}: stale {ext}")
        counts = struct.unpack_from("<II", raw, 200 if ext == "od2" else 196)
        if counts != (base, count):
            raise ValueError(f"{name}: invalid {ext} dimensions")
    return scene, data, folder


def transfer(scene, points, index):
    source = key(scene.scene, index)
    env = scene.scene["environment"]
    isolated = dict(scene.scene, sources=[] if index < 0 else [scene.scene["sources"][index]],
                    environment=dict(env, directional=env["directional"] if index < 0 else None, dome=None))
    return source, bg.illuminate(scene.g, isolated, scene.cookies, points)[:, :9].astype("<f4")


def update(scene, data, folder, name):
    base = len(scene.coarse)
    old = sorted(data["nodes"], key=lambda row: row[:3])
    level = next(row for row in data["levels"] if row[0] == STEP)
    level[1] = sorted(set(map(tuple, level[1])) | set(CORES[name]))
    bake_vertices(scene, data, np.array(CORES[name]), STEP)
    added = data["nodes"][len(old):]
    if not added:
        raise ValueError(f"{name}: no new probes")
    order = {tuple(row[:3]): base+i for i, row in enumerate(sorted(data["nodes"], key=lambda row: row[:3]))}
    old_indices = np.r_[np.arange(base), [order[tuple(row[:3])] for row in old]]
    new_indices = np.array([order[tuple(row[:3])] for row in added])
    rows = np.array(added)
    points = rows[:, :3]+rows[:, 3:6]
    packed = ag.pack(data)
    layer = json.loads(packed)["sha256"]
    out = {"sh1": packed}

    raw = (folder/"grid.od2").read_bytes()
    index, = struct.unpack_from("<i", raw, 196)
    source, direct = transfer(scene, points, index)
    if bg.sha(source.encode()).encode() != raw[208:272]:
        raise ValueError(f"{name}: OD02 source mismatch")
    original = np.frombuffer(raw, "<f4", offset=272).reshape(-1,2,9,3)
    pairs = np.empty((base+len(order),2,9,3), "<f4")
    pairs[old_indices] = original
    pairs[new_indices,1] = direct
    full = rows[:, 6:33].reshape(-1,9,3)
    pairs[new_indices,0] = full-direct
    np.testing.assert_array_equal(pairs[old_indices], original)
    np.testing.assert_allclose(pairs[new_indices].sum(1), full, rtol=2e-5, atol=2e-5)
    out["od2"] = od.encode_adaptive(scene.identity["base"], layer, source, index, base, pairs)

    if "od3" in SIDE_CARS[name]:
        raw = (folder/"grid.od3").read_bytes()
        offset = spots.HEADER
        entries = []
        for header in (204, 276):
            index, count = struct.unpack_from("<iI", raw, header)
            source, direct = transfer(scene, points, index)
            if bg.sha(source.encode()).encode() != raw[header+8:header+72]:
                raise ValueError(f"{name}: OD03 source mismatch")
            original = np.frombuffer(raw, spots.ROWS, count, offset)
            offset += original.nbytes
            mapped = original.copy()
            mapped["index"] = old_indices[original["index"]]
            lit = np.any(direct != 0, axis=(1,2))
            extra = np.empty(lit.sum(), spots.ROWS)
            extra["index"], extra["sh"] = new_indices[lit], direct[lit]
            entries.append((index, source, np.sort(np.concatenate([mapped, extra]), order="index")))
        if offset != len(raw):
            raise ValueError(f"{name}: OD03 trailing data")
        out["od3"] = spots.encode(scene.identity["base"], layer, base, len(order), entries)
    print(name, "added probes:", len(added), flush=True)
    return {f"maps/{name}/lighting/grid.{ext}": value for ext, value in out.items()}


def copy_member(source, destination, info):
    # Preserve the entire original compressed local record, as in rc_package.py.
    entry = copy(info)
    source.fp.seek(entry.header_offset)
    header = source.fp.read(30)
    if header[:4] != b"PK\x03\x04" or entry.flag_bits & 9:
        raise ValueError(f"Unsupported original ZIP record {info.filename}")
    size = sum(struct.unpack_from("<HH", header, 26)) + entry.compress_size
    entry.header_offset = destination.fp.tell()
    payload = source.fp.read(size)
    if len(payload) != size:
        raise ValueError(f"Truncated ZIP record {info.filename}")
    destination.fp.write(header)
    destination.fp.write(payload)
    destination.filelist.append(entry)
    destination.NameToInfo[entry.filename] = entry
    destination.start_dir = destination.fp.tell()
    destination._didModify = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--bake", action="store_true")
    args = parser.parse_args()
    if file_hash(args.archive) != RC:
        raise ValueError("Expected the RC30B source archive")
    args.out.mkdir(exist_ok=True)
    target = args.out/args.archive.name
    if target.exists() or target.resolve() == args.archive.resolve():
        raise ValueError("Choose a new output directory")
    root = args.out/"inputs"
    root.mkdir(exist_ok=True)
    # The receipt pins the bake_grid.py version before the empty-style experiment.
    pinned = root/"pinned_bake_grid.py"
    pinned.write_bytes(subprocess.check_output(["git", "show", "754f5cc3f:projects/relighting/bake_grid.py"]))
    planned = {f"maps/{name}/lighting/grid.{ext}" for name in CORES for ext in SIDE_CARS[name]}
    with ExitStack() as stack, ZipFile(args.archive) as source:
        resources = Resources(args.assets, stack)
        with patch.object(bg, "__file__", str(pinned)):
            inputs = {name: inspect(source, root, resources, name) for name in CORES}
        print(json.dumps(dict(changed=sorted(planned), cores=CORES,
                              copied=len(source.infolist())-len(planned)), indent=2), flush=True)
        if not args.bake:
            return
        files = {}
        for name, (scene, data, folder) in inputs.items():
            files.update(update(scene, data, folder, name))
        if files.keys() != planned:
            raise ValueError("Baked members differ from the plan")
        temporary = target.with_suffix(".part")
        with ZipFile(temporary, "x", ZIP_DEFLATED) as output:
            for entry in source.infolist():
                if entry.filename in files:
                    output.writestr(entry.filename, files[entry.filename])
                else:
                    copy_member(source, output, entry)
        with ZipFile(temporary) as output:
            if output.namelist() != source.namelist() or output.testzip() is not None:
                raise ValueError("Invalid output archive")
            changed = {name for name in output.namelist()
                       if output.getinfo(name).CRC != source.getinfo(name).CRC}
            if changed != planned:
                raise ValueError(f"Unexpected archive changes: {changed ^ planned}")
        temporary.rename(target)
        print(file_hash(target), target, flush=True)


if __name__ == "__main__":
    main()
