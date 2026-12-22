"""Direct-only replay for rooms17. Run from repository root."""
from contextlib import ExitStack
from pathlib import Path
import hashlib
import json
import struct

import numpy as np

from projects.relighting.rooms17_layers import ag, bg, sh17

ROOT = Path("build/campaign19/rooms17/strip-v1")
OUT = Path("build/direct23/layers")
BASE = Path("build/campaign19/sp/install/base")
ROWS = np.dtype([("i", "<u4"), ("sh", "<f4", (9, 3))])


def replay(name, resources):
    maps = ROOT/"campaign"/name/"maps"
    folder = maps/name/"lighting"
    scene = ag.Scene(name, ROOT/"input", maps, resources, None,
                     json.loads((ROOT/"input/manifest.json").read_bytes()))
    path = folder/"grid.sh1"
    data = json.loads(path.read_bytes())
    layer = ag.cpu.load(path, scene.identity, scene.layout, scene.coarse,
                        ag.cpu.sha(ag.cpu.encode(data["settings"])))
    nodes = list(scene.coarse.values()) + [v for _, v in sorted(layer[1].items())]
    positions = np.array([v[0] for v in nodes])
    raw = (folder/"grid.od2").read_bytes()
    index, count, extra = struct.unpack_from("<iII", raw, 196)
    assert count+extra == len(nodes)
    assert raw[:4] == b"OD02"
    assert raw[132:196] == hashlib.sha256(raw[196:]).hexdigest().encode()
    pairs = np.frombuffer(raw, "<f4", offset=272).reshape(-1, 2, 9, 3)
    full = np.array([v[1][:27] for v in nodes], dtype="<f4").reshape(-1,9,3)
    error = abs(full - pairs.sum(1))
    assert np.all(error <= 2e-5*(1+abs(pairs).sum(1)))
    print(name, len(nodes), "OD02 bytes", len(raw), "closure", error.max(), flush=True)
    # Independent restore via the stored direct (not full minus residual).
    # Test signed coefficients before any final diffuse clamp.
    for coverage in (0., .125, .5, .875, 1.):
        restored = full + coverage * (pairs[:, 1] - (full - pairs[:, 0]))
        assert np.all(abs(restored-full) <= 2e-5*(1+abs(pairs).sum(1)))
    print("restore max", abs(restored-full).max(), flush=True)
    del restored, error
    sources = scene.scene["sources"]
    env = scene.scene["environment"]

    def check(i, reference):
        source = sources[i] if i >= 0 else None
        key = source["id"] if source else "sun"
        isolated = dict(scene.scene, sources=[source] if source else [],
                        environment=dict(env, dome=None, directional=None if source else env["directional"]))
        direct = np.concatenate([bg.illuminate(scene.g, isolated, scene.cookies, positions[k:k+8192])[:, :9]
                                 for k in range(0, len(nodes), 8192)]).astype("<f4")
        assert np.isfinite(direct).all()
        if reference is not None:
            np.testing.assert_array_equal(direct, reference)
        identity = dict(source=key, base=scene.identity["base"], layer=data["sha256"],
                        scene=scene.identity["scene"], map=name)
        destination = OUT / (name+"-"+hashlib.sha256(key.encode()).hexdigest()+".npz")
        print(name, key, "active", np.count_nonzero(np.any(direct, axis=(1,2))),
              "bytes", direct.nbytes, "max error",
              abs(direct-reference).max() if reference is not None else "no reference", flush=True)
        if source:
            active = np.flatnonzero(np.any(direct != 0, axis=(1,2)))
            regions, inverse = np.unique(np.floor(positions[active]/256).astype("<i4"), axis=0, return_inverse=True)
            order = active[np.argsort(inverse.ravel())]
            offsets = np.r_[0, np.cumsum(np.bincount(inverse.ravel()))].astype("<u4")
            for region, (start, stop) in enumerate(zip(offsets, offsets[1:])):
                assert np.all(np.floor(positions[order[start:stop]]/256) == regions[region])
            np.savez(destination, **identity, regions=regions, offsets=offsets,
                     nodes=order.astype("<u4"), direct=direct[order])
            print("sparse", len(active), "regions", len(regions), "bytes",
                  112*len(order)+regions.nbytes+offsets.nbytes, flush=True)
        else:
            table, ids = np.unique(direct.reshape(-1,27), axis=0, return_inverse=True)
            ids = ids.ravel().astype(np.min_scalar_type(len(table)-1))
            assert np.array_equal(table[ids], direct.reshape(-1,27))
            np.savez(destination, **identity, table=table, ids=ids)
            print("disk dictionary", len(table), "bytes", table.nbytes+ids.nbytes, flush=True)

    selected = sources[index]["id"] if index >= 0 else "sun"
    assert hashlib.sha256(selected.encode()).hexdigest().encode() == raw[208:272]
    check(index, pairs[:,1])
    if name == "t3_rift":
        check(-1, None)
    if name == "t3_stamp":
        raw = (folder/"grid.od3").read_bytes()
        assert raw[:4] == b"OD03"
        assert raw[132:196] == hashlib.sha256(raw[196:]).hexdigest().encode()
        cursor = 348
        for header in (204, 276):
            i, n = struct.unpack_from("<iI", raw, header)
            assert hashlib.sha256(sources[i]["id"].encode()).hexdigest().encode() == raw[header+8:header+72]
            rows = np.frombuffer(raw, ROWS, n, cursor)
            cursor += rows.nbytes
            reference = np.zeros_like(full)
            reference[rows["i"]] = rows["sh"]
            check(i, reference)
        assert cursor == len(raw)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        files = sh17.Resources(BASE.resolve(), stack)
        for name in ("t3_hevil", "t3_rift", "t3_stamp", "hoth3"):
            replay(name, files)
