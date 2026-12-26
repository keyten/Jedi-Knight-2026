"""Small end-to-end layer builds, kept outside the game directory."""
import json
import time
import tempfile
from pathlib import Path

import numpy as np
from copy import deepcopy

from . import adaptive_grid as ag, physical_grid, object_direct_adaptive as od2, object_spot_pair as od3
from .tube_migrate import NAME, ROOT, FILE, bg


def run(spots=False):
    root = ROOT/"tube11"
    src = root/"input"
    out = root/("spot-pilot" if spots else "pilot")/"maps"
    files = bg.bsp.archive_view()
    if spots:
        doc = bg.load_scene((src/"maps"/FILE).read_bytes())
        manifest = json.loads((src/"manifest.json").read_bytes())
        template = json.loads((ROOT/"rooms8/maps/t3_stamp.lightscene.json").read_bytes())
        lamp = next(s for s in template["sources"] if s["id"] == "gate-task-2943")
        keys = ["test-spot-a", "test-spot-b"]
        for key, x in zip(keys, [-768, -736]):
            s = deepcopy(lamp)
            s.update(id=key, origin=dict(kind="manual"))
            s["emitter"].update(center=[x, 128, 4872], direction=[0, 0, -1])
            doc["sources"].append(s)
        raw = ag.cpu.encode(doc)
        manifest[NAME].update(sha256=bg.sha(raw), bytes=len(raw), sources=len(doc["sources"]))
        src = root/"spot-input"
        (src/"maps").mkdir(exist_ok=True, parents=True)
        (src/"maps"/FILE).write_bytes(raw)
        (src/"manifest.json").write_bytes(ag.cpu.encode(manifest))
    manifest = ag.verify(src, files)
    start = time.perf_counter()
    sc = ag.Scene(NAME, src, out, files, [[-768, 128, 4848], [512, -2552, 4950]], manifest)
    t = time.perf_counter()
    levels = [[h, [[-768, 128, 4848//h*h], [512, -2560, 4950//h*h]]] for h in (64, 32, 16, 8)]
    path = out/NAME/"lighting/grid.sh1"
    _, data, settings = physical_grid.bake(sc, levels, path, expanded=True)
    report = dict(base=len(sc.coarse), extra=len(data["nodes"]), v2Seconds=t-start,
                  shSeconds=time.perf_counter()-t)
    if spots:
        dest = Path(tempfile.mkdtemp(prefix="od3-", dir=out.parent))
        report["od3"] = od3.prepare(src, out, dest, NAME, keys)
        report["path"] = dest.name
    else:
        layer = ag.cpu.load(path, sc.identity, sc.layout, sc.coarse, settings)
        index, pairs, report["od2"] = od2.bake_pairs(sc, layer, "sun")
        blob = od2.encode_adaptive(sc.identity["base"], json.loads(path.read_bytes())["sha256"],
                                   "sun", index, len(sc.coarse), pairs)
        (path.parent/"grid.od2").write_bytes(blob)
        reader = sc.reader(layer)
        points = np.array([[-768., y, 4848.] for y in np.linspace(112, 144, 65)])
        samples = [reader.sample(p) for p in points]
        valid = [i for i, v in enumerate(samples) if v is not None]
        grid = ag.metrics(np.array([samples[i] for i in valid]))
        truth = ag.metrics(sc.trace(points[valid]))
        report["motion"] = dict(valid=len(valid), maxGridDC=float(abs(grid[:,0]-truth[:,0]).max()),
                                maxGridAxis=float(abs(grid[:,4:10]-truth[:,4:10]).max()))
        np.savez(out.parent/"motion.npz", p=points[valid], grid=grid, truth=truth)
    report["totalSeconds"] = time.perf_counter()-start
    (out.parent/"pilot.json").write_bytes(ag.cpu.encode(report))
    print(report, flush=True)


if __name__ == "__main__":
    run()
    run(True)
