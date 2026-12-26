
"""Bake a sparse two-spot object diffuse pilot over one verified v2/SH1 grid."""
import argparse
import json
from pathlib import Path
import struct
import zipfile

import numpy as np

from . import adaptive_grid as ag
from .object_direct import partition

HEADER = 348
BUDGET = 8 << 20
STRIDE = 112
ROWS = np.dtype([("index", "<u4"), ("sh", "<f4", (9, 3))])


def encode(base_hash, layer_hash, base_count, extra_count, entries):
    payload = struct.pack("<II", base_count, extra_count)
    if len(entries) != 2 or entries[0][0] == entries[1][0]:
        raise ValueError("OD03 requires two distinct spot sources")
    for index, name, rows in entries:
        if index < 0 or not len(rows) or rows.dtype != ROWS:
            raise ValueError("invalid spot index or rows")
        if (rows["index"][-1] >= base_count+extra_count or
                np.any(rows["index"][1:] <= rows["index"][:-1]) or
                not np.isfinite(rows["sh"]).all() or np.any(abs(rows["sh"]) > 1e10) or
                not np.all(np.any(rows["sh"] != 0, axis=(1,2)))):
            raise ValueError("invalid sparse transfer")
        payload += struct.pack("<iI", index, len(rows)) + ag.bg.sha(name.encode()).encode()
    if HEADER + STRIDE*sum(len(rows) for _, _, rows in entries) > BUDGET:
        raise ValueError("OD03 file budget")
    payload += b"".join(rows.tobytes() for _, _, rows in entries)
    return b"OD03" + base_hash.encode() + layer_hash.encode() + ag.bg.sha(payload).encode() + payload


def prepare(root, grids, output, name, names):
    files = ag.bg.bsp.archive_view()
    manifest = ag.verify(root, files)
    oracle = ag.Scene(name, root, grids, files, None, manifest)
    path = grids/name/"lighting/grid.sh1"
    raw = path.read_bytes()
    metadata = json.loads(raw)
    meta = json.loads(path.with_name("grid.json").read_bytes())
    if "rectIntegral" in metadata["settings"] or meta["generator"].startswith("offline-rect-"):
        from .rect_integral import configure
        configure(oracle.g,meta,metadata)
    layer = ag.cpu.load(path, oracle.identity, oracle.layout, oracle.coarse,
                        ag.cpu.sha(ag.cpu.encode(metadata["settings"])))
    if layer is None or not layer[1]:
        raise ValueError("the input requires matching v2 and a populated SH1")
    nodes = list(oracle.coarse.values())+[v for _, v in sorted(layer[1].items())]
    p = np.array([v[0] for v in nodes])
    count = len(oracle.coarse)
    entries = []
    summary = []
    for key in names:
        index, _, isolated = partition(oracle.scene, key)
        if index < 0:
            raise ValueError("OD03 expects spots")
        direct = np.concatenate([
            ag.bg.illuminate(oracle.g, isolated, oracle.cookies, batch)[:, :9].astype("<f4")
            for batch in np.array_split(p, max(1, (len(p)+8191)//8192))
        ])
        kept = np.flatnonzero(np.any(direct != 0, axis=(1,2)))
        rows = np.empty(len(kept), dtype=ROWS)
        rows["index"], rows["sh"] = kept, direct[kept]
        entries.append((index, key, rows))
        summary.append(dict(source=key, index=index, base=int((kept < count).sum()),
                            extra=int((kept >= count).sum()), bytes=rows.nbytes))
    # Check every affected node independently by evaluating the same integrator
    # with both selected direct emitters removed. Bounce still sees the full scene.
    marked = np.union1d(entries[0][2]["index"], entries[1][2]["index"])
    full = np.array([nodes[q][1][:27] for q in marked]).reshape(-1,9,3)
    selected = np.zeros_like(full)
    for _, _, rows in entries:
        selected[np.searchsorted(marked, rows["index"])] += rows["sh"]
    remaining = dict(oracle.scene, sources=[s for s in oracle.scene["sources"] if s["id"] not in names])
    residual = ag.bg.bake(oracle.g, oracle.scene, oracle.cookies, p[marked], direct_scene=remaining)[:, :9]
    errors = abs(residual+selected-full)
    if not np.isfinite(errors).all() or np.any(errors > 2e-5*(1+abs(residual)+abs(selected))):
        raise ValueError("OD03 does not close against the independent residual")
    blob = encode(oracle.identity["base"], metadata["sha256"], count, len(layer[1]), entries)
    dest = output/"maps"/name/"lighting"
    dest.mkdir(parents=True, exist_ok=False)
    (dest/"grid.od3").write_bytes(blob)
    receipt = dict(map=name, identity=oracle.identity, sh1=ag.bg.sha(raw), layerPayload=metadata["sha256"],
                   baseNodes=count, extraNodes=len(layer[1]), sources=summary, fileBytes=len(blob),
                   checkedNodes=int(len(marked)), closure=float(errors.max()), sha256=ag.bg.sha(blob))
    (output/(name+".json")).write_bytes(ag.cpu.encode(receipt))
    return receipt


def package(grids, output, name):
    path = output/f"zz_{name}_lightscene_spot_pair.pk3"
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED) as pk3:
        scene = name+".lightscene.json"
        pk3.write(grids/scene, "maps/"+scene)
        for ext in ("json", "rho", "bin", "pos", "sh1", "od3"):
            member = Path("maps")/name/"lighting"/("grid."+ext)
            source = (output/member) if ext == "od3" else (grids/member.relative_to("maps"))
            pk3.write(source, member.as_posix())
    with zipfile.ZipFile(path) as pk3:
        if pk3.testzip() is not None:
            raise ValueError("invalid pilot archive")
    return path


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("root", "grids", "output"):
        parser.add_argument("--"+flag, type=Path, required=True)
    parser.add_argument("--map", default="t3_stamp")
    parser.add_argument("--lights", nargs=2, default=["lintel-2960", "lintel-2962"])
    parser.add_argument("--pk3", action="store_true", help="also pack the matching grid and OD03")
    args = parser.parse_args()
    if Path("build").resolve() not in args.output.resolve().parents:
        parser.error("use a fresh subdirectory of build")
    print(prepare(args.root,args.grids,args.output,args.map,args.lights))
    if args.pk3:
        print(package(args.grids,args.output,args.map))
