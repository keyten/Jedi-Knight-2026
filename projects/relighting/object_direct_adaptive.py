"""Prepare OD02 over an existing, hash-verified full SH and adaptive layer."""
import argparse
import json
from pathlib import Path
import shutil
import struct
import time

import numpy as np

from . import adaptive_grid as ag
from .object_direct import encode, partition

MAP_SOURCES = {"t3_hevil": "sun", "t3_stamp": "gate-task-2943"}
MAX_BYTES = 128 << 20
HEADER_BYTES = 272


def encode_adaptive(base_hash, layer_hash, key, index, count, pairs, *, budget=MAX_BYTES):
    if count < 0 or count > len(pairs) or pairs.shape != (len(pairs), 2, 9, 3):
        raise ValueError("invalid split dimensions")
    if HEADER_BYTES+216*len(pairs) > budget:
        raise ValueError("OD02 exceeds the file budget")
    payload = struct.pack("<iII", index, count, len(pairs)-count)
    payload += ag.bg.sha(key.encode()).encode()+pairs.astype("<f4", copy=False).tobytes()
    return b"OD02"+base_hash.encode()+layer_hash.encode()+ag.bg.sha(payload).encode()+payload


def bake_pairs(oracle, layer, key):
    # Keep exactly the file's x-fast base order and the engine's sorted XYZ extra order.
    nodes = list(oracle.coarse.values())+[node for _, node in sorted(layer[1].items())]
    if HEADER_BYTES+216*len(nodes) > MAX_BYTES:
        raise ValueError("OD02 exceeds the file budget")
    index, rest, direct = partition(oracle.scene, key)
    p = np.array([node[0] for node in nodes])
    full = np.array([node[1][:27] for node in nodes]).reshape(-1, 9, 3)
    pairs = np.empty((len(p), 2, 9, 3), dtype="<f4")
    for start in range(0, len(p), 8192):
        batch = slice(start, start+8192)
        selected = ag.bg.illuminate(oracle.g, direct, oracle.cookies, p[batch])[:, :9]
        pairs[batch, 1] = selected
        # The saved full bake is authoritative for bounce, sky and all other sources.
        pairs[batch, 0] = full[batch]-selected
    error = abs(pairs.sum(1)-full)
    if not np.isfinite(pairs).all() or np.any(error > 2e-5*(1+abs(pairs).sum(1))):
        raise ValueError("stored split does not close against full SH")
    count = len(oracle.coarse)
    # Check a reproducible subset from both layers, including strongly lit nodes.
    audited = set()
    for lo, hi in ((0, count), (count, len(p))):
        energy = pairs[lo:hi, 1, 0] @ ag.Y
        if len(energy):
            audited.update(lo+np.linspace(0,len(energy)-1,min(96,len(energy)),dtype=int))
            audited.update(lo+np.argsort(energy,kind="stable")[-min(32,len(energy)):])
    ix = sorted(audited)
    independently_baked = ag.bg.bake(oracle.g, oracle.scene, oracle.cookies, p[ix], direct_scene=rest)[:, :9]
    diff = abs(pairs[ix, 0]-independently_baked)
    if np.any(diff > 2e-5*(1+abs(independently_baked)+abs(pairs[ix, 1]))):
        raise ValueError("independent residual bake does not match the grid integrator")
    return index, pairs, dict(closure=float(error.max()), residualCheck=float(diff.max()), audited=len(ix))


def gpu_reference(oracle, layer, key, pairs):
    from .object_direct_gpu import measure

    index, _, direct = partition(oracle.scene, key)
    reader = oracle.reader(layer)
    order = list(oracle.coarse)+sorted(layer[1])
    positions = np.array([reader.nodes[q][0] for q in order])
    if index < 0:
        masks = np.array([reader.nodes[q][1][27:] for q in order])
        target = [512, 448, 1802]
    else:
        delta = oracle.scene["sources"][index]["emitter"]["center"]-positions
        visible = ag.bg.visibility(oracle.g, positions, ag.bg.unit(delta), np.linalg.norm(delta, axis=1)-.25)[1] >= np.linalg.norm(delta, axis=1)-.25
        masks = np.repeat(visible[:, None], 4, axis=1)
        target = [-4836, 1088, 560]
    for q, p, sh, mask in zip(order, positions, pairs[:,1], masks):
        reader.nodes[q] = p, np.r_[sh.ravel(), mask]
    return measure(oracle, reader, direct, oracle.cookies, target)


def prepare(name, grids, root, output, files, manifest, reference=False):
    clock = time.perf_counter()
    src = grids/name/"lighting"
    oracle = ag.Scene(name, root, grids, files, None, manifest)
    sh1 = (src/"grid.sh1").read_bytes()
    data = json.loads(sh1)
    ag.cpu.require(data["settings"].get("alphaVisibility") == oracle.alpha_hash)
    settings = ag.cpu.sha(ag.cpu.encode(data["settings"]))
    layer = ag.cpu.load(src/"grid.sh1", oracle.identity, oracle.layout, oracle.coarse, settings)
    if layer is None or not layer[1]:
        raise ValueError("the input requires a populated, matching SH1")
    key = MAP_SOURCES[name]
    i, pairs, stats = bake_pairs(oracle, layer, key)
    count = len(oracle.coarse)
    blob = encode_adaptive(oracle.identity["base"], data["sha256"], key, i, count, pairs)
    legacy = encode(oracle.identity["base"], i, pairs[:count])
    maps = output/"base/maps"
    dest = maps/name/"lighting"
    dest.mkdir(parents=True, exist_ok=False)
    scene = grids/(name+".lightscene.json")
    shutil.copyfile(scene, maps/scene.name)
    for suffix in ("json", "bin", "pos", "rho"):
        shutil.copyfile(src/("grid."+suffix), dest/("grid."+suffix))
    if oracle.alpha_hash:
        shutil.copyfile(src/"grid.alpha.json", dest/"grid.alpha.json")
    (dest/"grid.sh1").write_bytes(sh1)
    (dest/"grid.od1").write_bytes(legacy)
    (dest/"grid.od2").write_bytes(blob)
    summary = dict(map=name, source=key, index=i, inputs=oracle.identity, layer=ag.bg.sha(sh1),
                   layerPayload=data["sha256"], settings=settings, baseNodes=count, extraNodes=len(pairs)-count,
                   bytes=len(blob), sha256=ag.bg.sha(blob), legacySha256=ag.bg.sha(legacy),
                   seconds=time.perf_counter()-clock, **stats)
    if reference:
        summary["gpuReference"] = gpu_reference(oracle, layer, key, pairs)
    (output/(name+".json")).write_bytes(ag.cpu.encode(summary))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--grid", required=True, action="append", metavar="MAP=MAPS_DIR")
    parser.add_argument("--gpu-reference", action="store_true",
                        help="run the offscreen depth/Embree comparison with a sliding proxy blocker")
    args = parser.parse_args()
    selections = [item.partition("=") for item in args.grid]
    names = {name for name, _, _ in selections}
    if len(names) != len(selections) or not names <= MAP_SOURCES.keys() or any(not path for _, _, path in selections):
        parser.error("provide unique supported MAP=MAPS_DIR inputs")
    output = args.output.resolve()
    if Path("build").resolve() not in output.parents:
        parser.error("use a fresh subdirectory of build")
    files = ag.bg.bsp.archive_view()
    manifest = ag.verify(args.root, files)
    output.mkdir(parents=True, exist_ok=False)
    for name, _, path in selections:
        print(prepare(name,Path(path),args.root,output,files,manifest,args.gpu_reference),flush=True)


if __name__ == "__main__":
    main()
