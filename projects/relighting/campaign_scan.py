"""08C resumable comparison of independent probes against v2 and adaptive SH."""
import json
from pathlib import Path
import time

import numpy as np

from . import campaign_points as cp, campaign_measure as cm, campaign_bake as cb
from .campaign_points import ag, cpu, bg, digest, write


def stratified(labels, truth, seed):
    """One independent check per spatial purpose, height and luminance bin."""
    bins = np.digitize(truth, [.01,.05,.2])
    groups = labels[:,0]*1000+labels[:,1]*10+bins
    rng = np.random.default_rng(seed)
    return [rng.choice(np.flatnonzero(groups == key)) for key in np.unique(groups)]


def measure(s, reader, accel, lm, raw, p, labels, seed):
    start = time.perf_counter()
    blends = np.zeros((len(p), 5, 3))
    v, weights, level = cm.samples(s, reader, p, accel, blends=blends)
    ref, parts = cm.irradiance(s, p)
    old = cm.legacy(raw, s.layout, p)
    context = lm.context(p)
    truth = ag.metrics(ref)[:,:10]
    diff = abs(ag.metrics(v)[:,:,:10]-truth[:,None])
    outliers = (np.any(diff > .05, axis=(1,2)) | np.isnan(diff).any(axis=(1,2)) |
                (truth[:,0] >= np.percentile(truth[:,0], 99)))
    check = np.zeros(len(p), bool)
    check[stratified(labels, truth[:,0], seed)] = True
    verify = outliers | check
    # A separate reversed batch goes through the unmodified reference tracer.
    repeat = s.trace(p[verify][::-1])[::-1]
    residual = np.max(abs(repeat-ref[verify]), axis=1)
    np.testing.assert_allclose(repeat, ref[verify], atol=1e-7, rtol=1e-9)
    # The native accelerator only supplies candidate visibility to the same reader.
    # Confirm the scalar 08B path including all fallback decisions.
    scalar_blends = np.zeros_like(blends[check])
    scalar, log, _ = cm.samples(s, reader, p[check], None, blends=scalar_blends)
    np.testing.assert_allclose(scalar, v[check], rtol=1e-10, atol=1e-8, equal_nan=True)
    np.testing.assert_allclose(log, weights[check], atol=1e-9)
    np.testing.assert_allclose(scalar_blends, blends[check], atol=1e-9)
    return dict(points=p, labels=labels, grid=v, weights=weights, blends=blends, level=level,
                ref=ref, parts=parts, legacy=old, lm=context, outlier=outliers,
                independent=check, maxRepeat=residual.max(), seconds=time.perf_counter()-start)


def identity(args, dest, manifest):
    meta = cb.checked(dest, manifest)
    return dict(files=meta["files"], points=meta["points"], settings=meta["settings"],
                chunk=args.chunk, seed=args.seed, native=digest(args.dll) if args.dll else None,
                code=[digest(Path(path)) for path in (__file__, cm.__file__, cpu.__file__, ag.__file__,
                      cp.__file__, bg.__file__, Path(__file__).with_name("audit_grid.py"))])


def audit(payload):
    name,args,manifest = payload
    start = time.perf_counter()
    dest = args.output/name
    key = identity(args,dest,manifest)
    chunks = dest/"chunks"
    chunks.mkdir(exist_ok=True)
    receipt = dest/"audit.json"
    index = json.loads(receipt.read_bytes()) if receipt.exists() else dict(identity=key, chunks={})
    if index["identity"] != key:
        raise ValueError(name+" input or settings changed, use fresh output")
    data = np.load(dest/"points.npz")
    p, labels = data["points"], data["labels"]
    todo = []
    for i in range(0, len(p), args.chunk):
        filename = "%08d.npz"%i
        path = chunks/filename
        if not path.exists() or digest(path) != index["chunks"].get(filename):
            todo.append((i,path))
    if not todo:
        return name, "resume", len(p)
    files = bg.bsp.archive_view()
    maps = args.output/"maps"
    s = ag.Scene(name, args.root, maps, files, None, manifest)
    layer = None
    if key["settings"]:
        layer = cpu.load(maps/name/"lighting/grid.sh1", s.identity, s.layout, s.coarse, key["settings"])
        if layer is None:
            raise ValueError("sidecar rejected "+name)
    reader = s.reader(layer)
    accel = cm.Packet(s, args.dll) if args.dll else None
    raw = bg.bsp.read_member(files, "maps/"+name+".bsp")
    lm = cm.Lightmaps(bg.bsp.Bsp(name, files), s.g)
    for i,path in todo:
        block = slice(i,i+args.chunk)
        rows = measure(s,reader,accel,lm,raw,p[block],labels[block],args.seed+i)
        cp.save(path, **rows)
        index["chunks"][path.name] = digest(path)
        index["rows"] = len(p)
        write(receipt, cpu.encode(index))
        print(name, i, len(rows["points"]), round(rows["seconds"],2), flush=True)
    return name, "audited", len(p), round(time.perf_counter()-start,2)


if __name__ == "__main__":
    parser = cp.options()
    parser.add_argument("--chunk", type=int, default=4096)
    parser.add_argument("--seed", type=int, default=803)
    parser.add_argument("--dll", type=Path)
    args = parser.parse_args()
    if args.chunk <= 0:
        parser.error("chunk must be positive")
    cp.dispatch(audit, args)
