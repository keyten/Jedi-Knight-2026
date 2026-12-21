"""Audit and build pilot SH8 support cells from a verified release."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from hashlib import file_digest
import json
from pathlib import Path
import time
import struct
from zipfile import ZipFile

import numpy as np

from . import object_campaign, object_direct_adaptive as od, rect_grid, support_refine as support
from .grid_positions import POSITION
from .campaign_points import ag, bg, cpu, digest, write


def verify_archive(archive):
    with archive.open("rb") as stream:
        expected = archive.with_suffix(".sha256").read_text().split()[0]
        cpu.require(file_digest(stream, "sha256").hexdigest() == expected.lower())
    return expected.lower()


def extract(archive, target, names):
    verify_archive(archive)
    with ZipFile(archive) as package:
        manifest = json.loads(package.read("manifest.json"))
        cpu.require(len(manifest) == 34 and set(names) <= manifest.keys())
        target.mkdir(parents=True)
        package.extract("manifest.json", target)
        package.extract("receipts/occlusion.json", target)
        for name in names:
            members = [key for key in package.namelist()
                       if key.startswith((f"maps/{name}/lighting/", f"receipts/{name}/"))
                       or key == f"maps/{name}.lightscene.json"]
            for key in members:
                package.extract(key, target)


def base_angles(scene, p, reader, folder):
    info = {}
    reader.sample(p, details=info)
    raw = (folder / "grid.bin").read_bytes()
    indices = np.frombuffer(raw, [("index", "<u4"), ("coefficients", "<f4", 27)])["index"]
    placements = np.fromfile(folder / "grid.pos", dtype=POSITION)
    origin, step, dims = scene.layout
    levels = []
    by_level = {level["level"]: level for level in info["levels"]}
    for i, h in enumerate([step] + [h for h, _ in reader.levels]):
        key = support.cell_key(scene, p, h)
        level = by_level.get(i)
        if level is None:
            levels.append(dict(level=i, step=h, cell=key, state="no-core-or-halo"))
            continue
        for item in level["corners"]:
            q = item["xyz"]
            k = item["index"]
            item["mask"] = (k >> 2) + (k & 2) + ((k & 1) << 2)
            if i == 0:
                index = np.ravel_multi_index(((q-origin)//step)[::-1], dims[::-1])
                offset = np.searchsorted(indices, index)
                item["style"] = int(scene.styles[index])
                if offset < len(indices) and indices[offset] == index:
                    item["placement"] = int(placements[offset]["reason"])
                else:
                    nearby = list(scene.space.nearby(q, 2.01))
                    item["solidBrushInterior"] = any(float(d.max()) < -1e-6 for _, d in nearby)
                    item["leaf"] = scene.space.leaf(q)[:2].tolist()
                    reason = {}
                    keep, _ = ag.place(scene.space, scene.g, np.array([q], float), reasons=reason)
                    item["placeWouldKeep"] = bool(keep[0])
                    item["placementReason"] = reason[0]
        levels.append(level)
    q = np.asarray([p], float)
    _, floor = scene.g.trace(q, np.array([[0.,0.,-1.]]))
    return dict(point=p, floorDistance=float(floor[0]), trace=ag.metrics(scene.trace([p]))[0, :10].tolist(), status=info["result"],
                standing=support.standing(scene.space, np.asarray(p)), levels=levels)


def compare(scene, old, new, checkpoint, name, result, candidates, dest):
    data = np.load(checkpoint / f"{name}.npz")
    body = np.load(checkpoint / "near" / f"{name}.npz")
    receipt = json.loads((checkpoint / f"{name}.json").read_bytes())
    cpu.require(receipt["data"] == digest(checkpoint / f"{name}.npz")
                and receipt["scene"] == scene.identity and str(body["data"]) == receipt["data"])
    p, status, truth = data["p"], data["status"], data["truth"]
    clear = body["clear"]
    missing = clear & (status == "support")
    origin = scene.layout[0]
    existing = {}
    for i in (3, 4):
        if i < len(old.levels):
            h, lookup = old.levels[i]
            core = sum(any(np.array_equal(x, key) for x in v) for key, v in lookup.items())
            keys = [support.cell_key(scene, point, h) for point in p[missing]]
            present = sum(key in lookup for key in keys)
            inside = sum(key in lookup and any(np.array_equal(x, key) for x in lookup[key]) for key in keys)
            existing[str(h)] = dict(totalCores=core, missesInCore=inside, missesInCoreOrHalo=present)
    trial = {}
    with (checkpoint / "trial.csv").open(newline="") as src:
        for row in csv.DictReader(src):
            if row["map"] == name and row["group"] == "missing" and row["h"] == "8":
                trial[int(row["index"])] = float(row["support"]) >= support.MIN_SUPPORT
    # Use the historical independent phase and heights as holdouts. Evaluate all
    # clear rows touched by an added cell or its halo, plus all sampled trials.
    affected = np.zeros(len(p), bool)
    available = np.zeros(len(p), bool)
    selected = {}
    for h, key in result["cores"]:
        selected.setdefault(h, set()).add(tuple(key))
    for h in support.STEPS:
        cell = origin + ((p - origin) // h) * h
        if h in selected:
            ring = {tuple(q + h*d) for q in map(np.asarray, selected[h]) for d in cpu.RING}
            affected |= np.array([tuple(q) in ring for q in cell])
        keys = {q for step, q in candidates if step == h}
        if keys:
            available |= np.array([tuple(q) in keys for q in cell])
    before = data["final"].copy()
    after = before.copy()
    lit_mismatch = np.zeros(len(p), bool)
    changed = np.flatnonzero(affected & clear)
    disk = scene.disk(p[changed])
    for j, i in enumerate(changed):
        value = new.sample(p[i])
        after[i] = np.nan if value is None else ag.metrics(value)[:10]
        if value is not None:
            lit_mismatch[i] = bool(np.any((disk[j] == 0) & (value[27:] > .01)))
    ok = np.isfinite(after[:, 0])
    baseline = clear & (status == "ok")
    paired = clear & ok & baseline
    gains = missing & ok
    ref_error = abs(after-truth)
    prior_error = abs(before-truth)
    def stats(values):
        return dict(mae=float(values.mean()), p95=float(np.quantile(values, .95)),
                    p99=float(np.quantile(values, .99))) if len(values) else {}
    # Select the worst recovered near-ground receivers for native replay,
    # independently of selection. Clearance is rechecked with the standing box.
    floor = np.flatnonzero(gains & (data["group"] == 0))
    ranked = floor[np.argsort(-ref_error[floor, 0], kind="stable")]
    positions = []
    for index in ranked:
        point = p[index] + [0, 0, .25]
        if support.standing(scene.space, point) and all(np.linalg.norm(point-q) > 96 for q in positions):
            positions.append(point)
            if len(positions) == 3:
                break
    if name == "t2_dpred":
        positions.insert(0, np.array([-1728., -2880., 312.]))
    motion = []
    for point in positions:
        for axis in np.eye(3)[:2]:
            line = [point+distance*axis for distance in np.arange(-8, 8.5, .5)
                    if scene.valid(point+distance*axis) and scene.visible(point, point+distance*axis)]
            if len(line) > 1:
                motion.extend(line)
                motion.extend(line[::-1])
    queries = np.array(motion or positions).reshape(-1, 3)
    if len(queries):
        truth_motion = ag.metrics(scene.trace(queries))[:, :10]
        values = np.full((2, len(queries), 10), np.nan)
        for j, reader in enumerate((old, new)):
            for i, point in enumerate(queries):
                coeff = reader.sample(point)
                if coeff is not None:
                    values[j, i] = ag.metrics(coeff)[:10]
        np.savez_compressed(dest / "replay.npz", actors=positions, p=queries, truth=truth_motion, value=values)
    return dict(clear=int(clear.sum()), outside=int((clear & (status=="outside")).sum()),
                style=int((clear & (status=="style")).sum()), missing=int(missing.sum()), legacy=existing,
                nearMissing=int((missing & body["near"]).sum()), candidatesAtHoldout=int((missing & available).sum()),
                gained=int(gains.sum()), lost=int((baseline & ~ok).sum()), changed=int((affected & clear).sum()),
                pairedBaseline=stats(prior_error[paired, 0]), pairedNew=stats(ref_error[paired, 0]),
                gainedDC=stats(ref_error[gains, 0]), gainedAxes=stats(ref_error[gains, 4:10].max(axis=1)),
                gainedAxisMAE=[float(x) for x in ref_error[gains, 4:10].mean(axis=0)] if gains.any() else [],
                gainedBright=int((gains & (after[:, 0] - truth[:, 0] > .05)).sum()),
                gainedDiskMismatch=int((gains & lit_mismatch).sum()),
                worsened=int((paired & (ref_error[:, 0]-prior_error[:, 0] > .025)).sum()),
                trial=len(trial), trialSynthetic=sum(trial.values()),
                trialFound=sum(available[i] for i in trial).item() if trial else 0,
                trialRestored=sum(ok[i] for i in trial).item() if trial else 0)


def rebuild_sidecars(scene, folder, receipts, dest, old, new, old_hash, new_hash):
    """Retain the selected direct sources and every existing split sample."""
    source = (folder / "grid.od2").read_bytes()
    receipt = json.loads((receipts / "od.json").read_bytes())
    cpu.require(cpu.sha(source) == receipt["sha256"] and source[:4] == b"OD02"
                and source[4:68] == scene.identity["base"].encode()
                and source[68:132] == old_hash.encode()
                and source[132:196] == cpu.sha(source[196:]).encode())
    index, count, extras = struct.unpack_from("<iII", source, 196)
    cpu.require((index, count, extras) == (receipt["index"], len(scene.coarse), len(old[1])))
    cpu.require(source[208:272] == cpu.sha(receipt["key"].encode()).encode())
    previous = np.frombuffer(source, "<f4", offset=272).reshape(count + extras, 2, 9, 3)
    before = {key: i for i, key in enumerate(sorted(old[1]), count)}
    keys = sorted(new[1])
    pairs = np.empty((count + len(keys), 2, 9, 3), dtype="<f4")
    pairs[:count] = previous[:count]
    remap = np.arange(count + extras)
    new_rows = []
    for i, key in enumerate(keys, count):
        if key in before:
            j = before[key]
            remap[j] = i
            pairs[i] = previous[j]
        else:
            new_rows.append(i)
    p = np.array([new[1][keys[i-count]][0] for i in new_rows]).reshape(-1, 3)
    full = np.array([new[1][keys[i-count]][1][:27] for i in new_rows]).reshape(-1, 9, 3)
    if len(p):
        direct_scene, = [direct for i, key, direct in object_campaign.candidates(receipt["map"], scene.scene)
                         if i == index and key == receipt["key"]]
        pairs[new_rows, 1] = bg.illuminate(scene.g, direct_scene, scene.cookies, p)[:, :9]
        pairs[new_rows, 0] = full-pairs[new_rows, 1]
        np.testing.assert_allclose(pairs[new_rows].sum(1), full, rtol=2e-5, atol=.001)
    blob = od.encode_adaptive(scene.identity["base"], new_hash, receipt["key"], index, count, pairs, budget=192<<20)
    write(dest / "grid.od2", blob)
    sizes = dict(od2Bytes=len(blob)-len(source))
    rx = folder / "grid.rx1"
    if rx.exists():
        original = rx.read_bytes()
        meta, triangles, rows = rect_grid.decode(original, scene.identity, old_hash, count + extras)
        lamp = scene.scene["sources"][meta["index"]]
        close = np.flatnonzero(rect_grid.distance(lamp["emitter"], p) < 12) if len(p) else []
        old_rows = rows.copy()
        old_rows["index"] = remap[rows["index"]]
        extra = np.empty(len(close), dtype=rect_grid.ROW)
        if len(close):
            extra["index"] = np.asarray(new_rows)[close]
            extra["sh"] = rect_grid.direct(scene, lamp, p[close])
            extra = extra[extra["sh"].any(1)]
        rows = np.sort(np.concatenate([old_rows, extra]), order="index")
        meta.update(layer=new_hash, count=len(pairs), rows=len(rows))
        blob = rect_grid.encode(meta, triangles, rows)
        rect_grid.decode(blob, scene.identity, new_hash, len(pairs))
        write(dest / "grid.rx1", blob)
        sizes["rx1Bytes"] = len(blob)-len(original)
    return sizes


def run(name, args):
    start = time.monotonic()
    root = args.release
    manifest = json.loads((root / "manifest.json").read_bytes())
    if "tubeTransport" in manifest[name]:
        raise ValueError("this bake requires the versioned tube transport in the release receipt")
    files = bg.bsp.archive_view()
    world = bg.bsp.Bsp(name, files)
    scene = ag.Scene(name, root, root / "maps", files, None, manifest)
    folder = root / "maps" / name / "lighting"
    path = folder / "grid.sh1"
    receipt = json.loads((root / "receipts" / name / "full.json").read_bytes())
    prior_blob = path.read_bytes()
    cpu.require(cpu.sha(prior_blob) == receipt["layer"])
    original = cpu.load(path, scene.identity, scene.layout, scene.coarse, receipt["settings"])
    cpu.require(original is not None)
    if args.checkpoint:
        check = json.loads((args.checkpoint / f"{name}.json").read_bytes())
        cpu.require(check["layer"] == receipt["layer"])
    current = scene.reader(original)
    dest = args.output / name
    dest.mkdir(parents=True)
    if name == "t2_dpred":
        write(dest / "control.json", cpu.encode(base_angles(scene, [-1728,-2880,312], current, folder)))
    points = support.floor_receivers(world, scene, stride=32, phase=11.5, limit=args.scan_limit, seed=1301)
    print(name, "receivers", len(points), flush=True)
    data = json.loads(prior_blob)
    prior_hash = data.pop("sha256")
    layer_cap = min(90000, ((192<<20)-272)//216-len(scene.coarse))
    votes, classes = support.candidate_votes(scene, current, points, args.max_step)
    result = support.add_support(scene, data, votes, classes, args.support_bytes, layer_cap)
    blob = prior_blob
    candidate = current
    if result["cores"]:
        output_layer = dest / "grid.sh1"
        blob = ag.pack(data)
        cpu.require(len(blob) <= min(data["settings"]["memory"], len(prior_blob)+args.support_bytes))
        write(output_layer, blob)
        settings = cpu.sha(cpu.encode(data["settings"]))
        new_layer = cpu.load(output_layer, scene.identity, scene.layout, scene.coarse, settings)
        cpu.require(new_layer is not None)
        candidate = scene.reader(new_layer)
    if args.checkpoint:
        result["holdout"] = compare(scene,current,candidate,args.checkpoint,name,result,votes,dest)
    if result["cores"]:
        result.update(rebuild_sidecars(scene, folder, root / "receipts" / name, dest, original, new_layer,
                                       prior_hash, json.loads(blob)["sha256"]))
    result.update(bytes=len(blob)-len(prior_blob), seconds=round(time.monotonic()-start, 2),
                  layer=cpu.sha(blob), source=receipt["layer"], receivers=len(points), maxStep=args.max_step, budget=args.support_bytes)
    write(dest / "result.json", cpu.encode(result))
    print(name, {k:v for k,v in result.items() if k != "cores"}, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="extract selected maps into a new --release directory")
    for key in ("release", "output", "checkpoint"):
        parser.add_argument("--"+key, type=Path, required=key!="checkpoint")
    parser.add_argument("--maps", nargs="+", required=True)
    parser.add_argument("--support-bytes", type=int, required=True, help="opt in with an extra SH1 budget per map")
    parser.add_argument("--max-step", type=int, choices=support.STEPS, default=64)
    parser.add_argument("--scan-limit", type=int, default=12000)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    build_root = Path("build/relighting/sh8").resolve()
    if not all(build_root in p.resolve().parents for p in (args.release,args.output)):
        parser.error("release and output must be inside the isolated SH8 build")
    if args.archive:
        extract(args.archive, args.release, args.maps)
    if args.support_bytes <= 0 or args.scan_limit <= 0 or len(set(args.maps)) != len(args.maps):
        parser.error("positive budgets and distinct maps are required")
    args.output.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(args.workers) as pool:
        for task in [pool.submit(run, name, args) for name in args.maps]:
            task.result()


if __name__ == "__main__":
    main()
