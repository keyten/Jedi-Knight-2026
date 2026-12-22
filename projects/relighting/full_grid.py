"""Build and verify bounded adaptive layers over complete v2 bases."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import time
import zipfile

import numpy as np

from . import adaptive_sun, campaign_points as cp, full_base, full_cones
from .campaign_points import ag, bg, cpu, digest, write


def inspect_point(reader, p):
    x = (p-reader.origin)/reader.step
    if np.any((x < 0) | (x > reader.dims-1)):
        return None, "outside", []
    if not reader.valid(p):
        return None, "solid", []
    log = []
    a = reader.sample(p, log=log)
    if a is not None:
        return a, "lit", log
    if not log:
        return None, "style", log
    _, support, count, blocked, _ = log[0]
    return None, ("weak" if count else "occluded" if blocked else "absent"), log


def survey(name, scene, world, args):
    # Sweep all storeys before spatial stratification. Hold out an offset lattice.
    floor, train = cp.floors(world, scene.g, scene.space, 128, 31.5, 0, 810)
    hold, test = cp.floors(world, scene.g, scene.space, 128, 95.5, 128, 811)
    anchors = cp.anchors(world, scene.space)
    points = np.vstack([floor+[0,0,24], floor+[0,0,56], anchors,
                        *cp.edges(scene.g, scene.space, floor, args.samples//8)])
    points = cp.limit(np.unique(points, axis=0), args.samples, 2026)
    base = scene.reader(None)
    reasons = Counter()
    valid = []
    for p in points:
        a, kind, log = inspect_point(base, p)
        reasons[kind] += 1
        if log:
            valid.append((p, a, log[0]))
    ranked = []
    if valid:
        reference = ag.metrics(scene.trace([p for p, _, _ in valid]))
        for (p, a, (_, support, count, blocked, _)), ref in zip(valid, reference):
            loss = 0 if a is None else np.max(abs(ag.metrics(a)[:10]-ref[:10]))
            score = (a is None)*2 + (support < .6 or count < 2) + (blocked > 0) + min(4., loss/.025)
            if score:
                ranked.append((-score, tuple(p.round().astype(int))))
    # Round-robin over spatial blocks so one difficult room cannot exhaust the budget.
    blocks = Counter()
    order = []
    for score, key in sorted(ranked):
        block = tuple(v//512 for v in key)
        order.append((blocks[block], score, key))
        blocks[block] += 1
    pilots = ag.PILOTS.get(name, [])
    targets = sorted(set(tuple(map(int, q)) for q in pilots+[r[2] for r in sorted(order)[:args.targets]]))
    probes = np.vstack([hold+[0,0,24], hold+[0,0,56]])
    return targets, probes, dict(train=train, hold=test, screened=dict(reasons), ranked=len(order))


def evaluate(scene, reader, probes, targets):
    # Local hold-outs differ from the cell centre and six axial training probes.
    local = (np.array(targets).reshape(-1,3)+[1.375, 2.625, .875])
    results = {}
    base = scene.reader(None)
    for label, points in (("volume",probes), ("local",local)):
        stats = [Counter(), Counter()]
        errors = [[], []]
        paired = []
        if len(points):
            truth = ag.metrics(scene.trace(points))
            for p, ref in zip(points, truth):
                values = []
                for i, r in enumerate((base, reader)):
                    a, kind, _ = inspect_point(r, p)
                    stats[i][kind] += 1
                    if a is not None:
                        delta = abs(ag.metrics(a)-ref)
                        row = [delta[0], max(delta[1:4]), max(delta[4:10]), abs(np.mean(ag.metrics(a)[10:]-ref[10:]))]
                        errors[i].append(row)
                        values.append(row)
                if len(values) == 2:
                    paired.append(values)
        results[label] = dict(count=len(points), states=list(map(dict, stats)),
                              errors=[np.percentile(e,[50,95,100],axis=0).tolist() if e else [] for e in errors],
                              paired=len(paired), mean=np.mean(paired, axis=0).tolist() if paired else [])
    return results


def replay(scene, folder, reader, dest, fixture):
    # Supply the same coarse contribution and blocked endpoints to the actual
    # renderer interpolation code. Use its four-ray mode to match the CPU oracle.
    points = []
    origin, step, dims = scene.layout
    for h, lookup in reader.levels:
        for lo in cp.limit(np.array(sorted(lookup)), 64, h if h >= 1 else 128):
            p = lo+h*np.array([.3125,.4375,.5625])
            if np.all(p >= origin) and np.all(p <= origin+step*(dims-1)):
                points.append(p)
    for h, cells in json.loads((folder/"grid.sh1").read_bytes())["levels"]:
        if len(reader.levels)>4 and len(cells)>96:
            cells = cp.limit(np.array(cells),96,h if h >= 1 else 128)
        points.extend(np.array(q)+h*.5 for q in cells)
    return replay_points(scene, folder, reader, dest, fixture, points)


def replay_points(scene, folder, reader, dest, fixture, points):
    rows = []
    expected = []
    original = reader.visible
    try:
        for p in points:
            if not scene.valid(p):
                continue
            base_log = []
            base = reader.sample(p, depth=0, log=base_log)
            if not base_log:
                continue
            total = base_log[0][1]
            initial = base[:27]*total if base is not None else np.zeros(27)
            blocked = []

            def visible(a,b):
                if original(a,b):
                    return True
                blocked.append(b)
                return False

            reader.visible = visible
            mixes = []
            value = reader.sample(p, mix_log=mixes)
            selected = 0 if total >= .25 else -1
            for i, _, mix in mixes:
                if i and mix > 0:
                    selected = 128 / (1 << i)
            rows.append([*p, total, *initial, len(blocked), *np.array(blocked).ravel()])
            expected.append([selected, *(value[:27] if value is not None else np.zeros(27))])
    finally:
        reader.visible = original
    path = dest/"replay.txt"
    with path.open("w") as f:
        print(scene.identity["bsp"], scene.identity["scene"], len(scene.coarse), len(rows), file=f)
        for axis in zip(*scene.layout):
            print(*axis, file=f)
        for row in rows:
            print(*row, file=f)
    result = subprocess.run([str(fixture),str(folder),str(path),"full"], capture_output=True,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),timeout=180, check=True)
    write(dest/"native.txt", result.stdout)
    if not rows:
        return dict(checked=0)
    actual = np.loadtxt(dest/"native.txt", ndmin=2)
    expected = np.array(expected)
    np.testing.assert_array_equal(actual[:,0], expected[:,0])
    delta = abs(actual[:,2:]-expected[:,1:])*1e-4
    if not np.isfinite(delta).all() or delta.max() > .001:
        raise ValueError("native SH mismatch "+str(delta.max()))
    return dict(checked=len(rows), selected=int((actual[:,0]>0).sum()), maxSH=float(delta.max()))


def settings(args):
    return dict(depth=4, samples=args.samples, targets=args.targets, memory=args.memory, nodes=args.nodes,
                code=[digest(Path(p)) for p in (__file__, ag.__file__, cpu.__file__, cp.__file__, adaptive_sun.__file__, full_cones.__file__)])


def verify(args, name, manifest):
    dest = args.output/name
    folder = args.output/"maps"/name/"lighting"
    record = json.loads((dest/"full.json").read_bytes())
    base = json.loads((dest/"full-base.json").read_bytes())
    scene = manifest[name]["sha256"]
    transport = manifest[name].get("tubeTransport")
    cpu.require(base.get("identity", {}).get("tubeTransport") == transport)
    cpu.require(base.get("identity", {}).get("alpha") == getattr(args, "alpha", None))
    if getattr(args, "alpha", None):
        full_base.bake((name, args, manifest))
        ag.verify_alpha(folder, base, json.loads((folder/"grid.sh1").read_bytes()))
    if transport is not None:
        from .tube_surface import settings as tube_settings
        cpu.require(transport == tube_settings(transport["ids"], transport["glass"]))
        cpu.require(json.loads((folder/"grid.transport.json").read_bytes()) ==
                    dict(base=digest(folder/"grid.json"), transport=transport))
    cpu.require(record["scope"] == "full-adaptive" and record["parameters"] == settings(args)
                and record["source"] == digest(dest/"full-base.json")
                and record["layer"] == digest(folder/"grid.sh1")
                and scene == base["identity"]["scene"] == digest(args.output/"maps"/(name+".lightscene.json"))
                and base["identity"]["scope"] == "full-v2" and record["map"] == name)
    for key, sha in base["files"].items():
        cpu.require(digest(folder/("grid."+key)) == sha)
    return record


def build(payload):
    name, args, manifest = payload
    dest = args.output/name
    receipt = dest/"full.json"
    if receipt.exists():
        verify(args, name, manifest)
        return name, "verified"
    if (dest/"bake.json").exists() or (dest/"points.json").exists():
        raise ValueError("refusing to overwrite a campaign pilot")
    full_base.bake(payload)
    start = time.perf_counter()
    files = bg.bsp.archive_view()
    scene = ag.Scene(name, args.root, args.output/"maps", files, None, manifest)
    folder = args.output/"maps"/name/"lighting"
    # First-level selection needs the same coarse disk visibility as later levels.
    for (_, channels), mask in zip(scene.coarse.values(), scene.masks):
        channels[27:] = [(mask >> i) & 1 for i in range(4)]
    world = bg.bsp.Bsp(name, files)
    targets, probes, sampling = survey(name, scene, world, args)
    cfg = dict(targets=targets, radius=0, neighborhoods=ag.PILOTS.get(name, []),
               depth=4, sparseLevels=True, sunEdges=True, generator="rooms4-adaptive-1",
               error=.025, disk=.25, nodes=args.nodes, memory=args.memory)
    if cfg["neighborhoods"]:
        cfg["shadowChildren"] = True
    path = folder/"grid.sh1"
    temp = folder/"grid.sh1.tmp"
    reader, stats = ag.build(scene, temp, cfg)
    reader, stats = full_cones.rebuild(scene, temp, cfg, reader, stats)
    temp.replace(path)
    results = evaluate(scene,reader,probes,targets)
    native = replay(scene,folder,reader,dest,args.fixture)
    record = dict(scope="full-adaptive", map=name, parameters=settings(args), sampling=sampling,
                  source=digest(dest/"full-base.json"), layer=digest(path), settings=cpu.sha(cpu.encode(cfg)),
                  stats=stats, validation=results, native=native, seconds=time.perf_counter()-start)
    write(receipt,cpu.encode(record))
    return name, "adaptive", native


def seal_collection(args, manifest):
    """Write a batch receipt after validating all requested per-map receipts."""
    names = sorted(args.maps)
    records = {}
    for name in names:
        verify(args, name, manifest)
        records[name] = digest(args.output/name/"full.json")
    scope = "campaign" if set(names) == set(manifest) else "pilot"
    path = args.output/(scope+".json")
    write(path, cpu.encode(dict(scope=scope, manifest=digest(args.root/"manifest.json"), maps=records)))
    return path


def package(args):
    manifest = ag.verify(args.root,bg.bsp.archive_view())
    if len(manifest)!=34 or set(args.maps)!=set(manifest):
        raise ValueError("publication requires the complete campaign")
    receipt = seal_collection(args, manifest)
    target = args.output/"rooms5-full.zip"
    if target.exists():
        raise FileExistsError(target)
    temp = target.with_suffix(".partial")
    with zipfile.ZipFile(temp,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=3) as archive:
        for name in sorted(manifest):
            for rel in ["maps/"+name+".lightscene.json"]+[
                    "maps/"+name+"/lighting/grid."+ext for ext in (("json","bin","rho","pos","sh1","alpha.json") if args.alpha else ("json","bin","rho","pos","sh1"))]:
                archive.write(args.output/rel,rel)
            for file in ("full.json","full-base.json"):
                archive.write(args.output/name/file,"receipts/"+name+"/"+file)
        archive.write(args.root/"manifest.json","manifest.json")
        archive.write(receipt,"receipts/campaign.json")
    with zipfile.ZipFile(temp) as archive:
        if len(archive.namelist()) != (8+bool(args.alpha))*len(manifest)+2 or archive.testzip():
            raise ValueError("archive verification failed")
    temp.replace(target)
    print(target, target.stat().st_size, len(manifest))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--maps", nargs="+", required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--nodes", type=int, default=18000)
    parser.add_argument("--memory", type=int, default=32 << 20)
    parser.add_argument("--samples", type=int, default=512)
    parser.add_argument("--targets", type=int, default=64)
    parser.add_argument("--fixture", type=Path, default=Path("build/msvc/Release/rend2_grid_fixture.exe"))
    parser.add_argument("--package", action="store_true")
    parser.add_argument("--alpha", choices=("point", "bilinear"))
    args = parser.parse_args()
    args.output = args.output.resolve()
    if (Path("build").resolve() not in args.output.parents
            or args.root.resolve() in [args.output,*args.output.parents]
            or args.output in args.root.resolve().parents
            or len(set(args.maps)) != len(args.maps)
            or min(args.workers, args.nodes, args.targets)<1 or args.samples<8
            or not 8192 <= args.memory <= 64 << 20):
        parser.error("use a separate build subdirectory, unique maps and valid budgets")
    if args.package:
        package(args)
    else:
        if not args.fixture.is_file():
            parser.error("build rend2_grid_fixture or pass its path with --fixture")
        cp.dispatch(build,args)
        manifest = json.loads((args.root/"manifest.json").read_bytes())
        seal_collection(args, manifest)


if __name__ == "__main__":
    main()
