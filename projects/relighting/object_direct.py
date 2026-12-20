"""Object-direct experiment 09. Read 08A without writing to its pilot."""
import argparse
from functools import lru_cache
import io
import json
from pathlib import Path
import shutil
import struct
import time

import numpy as np
from PIL import Image

from . import bake_grid as bg
from .grid_positions import Space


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


def prepare(args, name, key, files, ag):
    start = time.perf_counter()
    src = args.pilot/name/"lighting"
    scene_path = args.root/"maps"/(name+".lightscene.json")
    raw = scene_path.read_bytes()
    scene = json.loads(raw)
    bsp = bg.bsp.read_member(files, "maps/"+name+".bsp")
    manifest = json.loads((args.root/"manifest.json").read_bytes())[name]
    if (manifest["sha256"] != bg.sha(raw) or manifest["bytes"] != len(raw)
            or manifest["sources"] != len(scene["sources"]) or scene["map"] != name
            or scene["bspSha256"] != bg.sha(bsp)):
        raise ValueError("rooms4 mismatch")
    layout, coarse, identity = ag.cpu.base(src, bg.sha(bsp), bg.sha(raw))
    summary = json.loads((src/"build.json").read_bytes())
    layer = ag.cpu.load(src/"grid.sh1", identity, layout, coarse, summary["settings"])
    if layer is None or bg.sha((src/"grid.sh1").read_bytes()) != summary["sidecar"]:
        raise ValueError("08A mismatch")
    w = bg.bsp.Bsp(name, files)
    lumps = bg.bsp.bsp_lumps(bsp)
    styles = np.frombuffer(lumps[15], "u1").reshape(-1, 30)[np.frombuffer(lumps[17], "<u2"), 24:28]
    style = np.where(styles[:, 0] == 255, 0, np.where((styles == [0, 255, 255, 255]).all(1), 1, -1))
    # Reuse the pilot's solid/visibility oracle, without regenerating the pilot.
    oracle = ag.Scene.__new__(ag.Scene)
    oracle.space = Space(lumps, w.shader_cflags)
    oracle.g = bg.Geometry(w, np.fromfile(src/"grid.rho", "<f4").reshape(32, 3).astype(float))
    oracle.clear = lru_cache(16384)(oracle._clear)
    oracle.region = lru_cache(4096)(oracle._region)
    oracle.line = lru_cache(65536)(oracle._line)
    oracle.scene = scene
    reader = ag.cpu.Reader(layout, coarse, style, oracle.valid, oracle.visible, layer)
    cookies = {}
    for s in scene["sources"]:
        if "cookie" in s["emitter"]:
            path = s["emitter"]["cookie"]["path"]
            data = bg.bsp.read_member(files, path.lower())
            cookies[path] = np.array(Image.open(io.BytesIO(data)).convert("RGB"))/255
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
    blob = encode(identity["base"], index, pairs[:len(coarse)])
    (dest/"grid.od1").write_bytes(blob)
    if index < 0:
        vis = oracle.disk(p).mean(1)
    else:
        delta = scene["sources"][index]["emitter"]["center"]-p
        vis = (oracle.g.trace(p, bg.unit(delta))[1] >= np.linalg.norm(delta, axis=1)-.25)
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
    parser.add_argument("--reader", type=Path, help="08A projects/relighting if not merged")
    parser.add_argument("--gpu", action="store_true")
    args = parser.parse_args()
    if args.reader:
        import projects.relighting
        projects.relighting.__path__.append(str(args.reader))
    from . import adaptive_grid as ag
    files = bg.bsp.archive_view()
    ag.verify(args.root, files)
    for name, key in (("t3_hevil", "sun"), ("t3_stamp", "gate-task-2943")):
        oracle, reader, direct, cookies, stats = prepare(args, name, key, files, ag)
        if args.gpu:
            from .object_direct_gpu import measure
            stats["gpu"] = measure(oracle, reader, direct, cookies, [512, 448, 1802] if key == 'sun' else [-4836, 1088, 560])
        (args.output/(name+".json")).write_text(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
