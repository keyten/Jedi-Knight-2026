"""Object-direct experiment 09. Read 08A without writing to its pilot."""
import argparse
import json
from pathlib import Path
import shutil
import struct
import time

import numpy as np

from . import bake_grid as bg
from . import adaptive_grid as ag


def partition(scene, key):
    """Split *before* illumination. The bounce pass always sees the original scene."""
    env = scene["environment"]
    sources = scene["sources"]
    if key == "sun":
        if not env["directional"] or env["directional"]["kind"] != "sun":
            raise ValueError(key)
        return (-1, dict(scene, environment=dict(env, directional=None)),
                dict(scene, sources=[], environment=dict(env, dome=None)))
    index, = [i for i, s in enumerate(sources) if s["id"] == key]
    s = sources[index]
    if s["emitter"]["kind"] != "spot" or not all(
            s["channels"][c] for c in ("direct", "objects", "shadows")):
        raise ValueError(key)
    return (index, dict(scene, sources=sources[:index]+sources[index+1:]),
            dict(scene, sources=[s], environment=dict(env, directional=None, dome=None)))


def encode(base_hash, index, pairs):
    data = struct.pack("<i", index)+pairs.astype("<f4").tobytes()
    return b"OD01"+base_hash.encode()+bg.sha(data).encode()+data


def prepare(args, name, key, files, manifest):
    start = time.perf_counter()
    src = args.pilot/name/"lighting"
    scene_path = args.root/"maps"/(name+".lightscene.json")
    oracle = ag.Scene(name, args.root, args.pilot, files, None, manifest)
    scene, cookies = oracle.scene, oracle.cookies
    if len(scene["sources"]) != manifest[name]["sources"]:
        raise ValueError("source count mismatch")
    layout, coarse, identity = oracle.layout, oracle.coarse, oracle.identity
    summary = json.loads((src/"build.json").read_bytes())
    layer = ag.cpu.load(src/"grid.sh1", identity, layout, coarse, summary["settings"])
    if layer is None or bg.sha((src/"grid.sh1").read_bytes()) != summary["sidecar"]:
        raise ValueError("08A mismatch")
    if json.loads((src/"grid.sh1").read_bytes())["settings"].get("alphaVisibility") != oracle.alpha_hash:
        raise ValueError("mismatched alpha settings")
    reader = oracle.reader(layer)
    index, rest, direct = partition(scene, key)
    p = np.array([v[0] for v in reader.nodes.values()])
    full = np.array([v[1][:27] for v in reader.nodes.values()]).reshape(-1, 9, 3)
    a = bg.bake(oracle.g, scene, cookies, p, direct_scene=rest)[:, :9]
    b = bg.illuminate(oracle.g, direct, cookies, p)[:, :9]
    pairs = np.stack((a, b), axis=1).astype("<f4")
    error = abs(pairs.sum(1)-full)
    if np.any(error > 2e-5*(1+abs(a)+abs(b))):
        raise ValueError(("split closure", error.max()))
    dest = args.output/"base/maps"/name/"lighting"
    dest.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(scene_path, dest.parent.parent/scene_path.name)
    for suffix in ("json", "bin", "pos", "rho"):
        shutil.copyfile(src/("grid."+suffix), dest/("grid."+suffix))
    if oracle.alpha_hash:
        shutil.copyfile(src/"grid.alpha.json", dest/"grid.alpha.json")
    blob = encode(identity["base"], index, pairs[:len(coarse)])
    (dest/"grid.od1").write_bytes(blob)
    if index < 0:
        vis = oracle.disk(p).mean(1)
    else:
        delta = scene["sources"][index]["emitter"]["center"]-p
        vis = (bg.visibility(oracle.g, p, bg.unit(delta), np.linalg.norm(delta, axis=1)-.25)[1] >= np.linalg.norm(delta, axis=1)-.25)
    # Apply exactly the 08A weights and wall tests to this source's own SH and visibility.
    for q, sh, v in zip(reader.nodes, b, vis):
        reader.nodes[q] = reader.nodes[q][0], np.r_[sh.ravel(), np.repeat(float(v), 4)]
    stats = dict(identity=identity, sidecar=summary["sidecar"], source=key, index=index,
                 nodes=len(p), coarse=len(coarse), bytes=len(blob), sha256=bg.sha(blob),
                 maxError=float(error.max()), prepareSeconds=time.perf_counter()-start)
    print(name, stats, flush=True)
    return oracle, reader, direct, cookies, stats


def main():
    parser = argparse.ArgumentParser()
    for opt in ("root", "pilot", "output"):
        parser.add_argument("--"+opt, type=Path, required=True)
    parser.add_argument("--gpu", action="store_true")
    args = parser.parse_args()
    files = bg.bsp.archive_view()
    manifest = ag.verify(args.root, files)
    for name, key in (("t3_hevil", "sun"), ("t3_stamp", "gate-task-2943")):
        oracle, reader, direct, cookies, stats = prepare(args, name, key, files, manifest)
        if args.gpu:
            from .object_direct_gpu import measure
            target = [512, 448, 1802] if key == "sun" else [-4836, 1088, 560]
            stats["gpu"] = measure(oracle, reader, direct, cookies, target)
        (args.output/(name+".json")).write_text(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
