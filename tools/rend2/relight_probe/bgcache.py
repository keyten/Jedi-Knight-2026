"""Disk cache of luxel values from compiler bakes that do not depend on the solver (solve.background).

The values depend on the stock map, everything handed to bake() (light-list text, extra entity text,
options, BSP edit), the code that bakes and reads them back, and the luxel sample T. All of that goes
into the key; any change is a miss. Files: build/relight-probe/cache/<prefix>_<map>_<key>.npz.
RELIGHT_BG_CACHE=0 disables the cache (always bake, never write).
SPDX-License-Identifier: GPL-2.0-or-later
"""
import hashlib
import inspect
import json
import os

import numpy as np

from tools.rend2.relight_probe.bspdata import Bsp, ROOT, archive_view, read_member

CACHE = ROOT / "build" / "relight-probe" / "cache"
VERSION = 2


def enabled():
    return os.environ.get("RELIGHT_BG_CACHE", "1") != "0"


def luxel_hash(T):
    h = hashlib.sha256()
    for k in sorted(T):
        a = np.ascontiguousarray(T[k])
        h.update(("%s|%s|%s|" % (k, a.dtype.str, a.shape)).encode())
        h.update(a.tobytes())
    return h.hexdigest()


def code_hash(objs):
    """Source of the modules and functions the cached values come from."""
    h = hashlib.sha256()
    for o in objs:
        h.update(inspect.getsource(o).encode("utf-8"))
    return h.hexdigest()


def _baker_code():
    # whole modules for the baking side (module constants such as oracle.ASSETS_VERSION decide what the
    # bake sees), functions for the luxel read-back
    from tools.rend2.relight_probe import compare, oracle, recompile
    return [oracle, recompile, compare, Bsp.__init__, Bsp.texels, Bsp._raster, Bsp.surface_mesh, Bsp.surface_triangles]


def key_of(prefix, stock, T, bakes, code=()):
    """bakes: JSON-able description of every bake() call (texts, extra_ents, options, edit names)."""
    q3 = recompile_q3map2()
    st = q3.stat() if q3.exists() else None
    parts = dict(version=VERSION, prefix=prefix, stock=stock,
                 bsp=hashlib.sha256(read_member(archive_view(), "maps/%s.bsp" % stock)).hexdigest(),
                 q3map2=[str(q3), st.st_size if st else None, int(st.st_mtime) if st else None],
                 bakes=bakes, code=code_hash(_baker_code() + list(code)), luxels=luxel_hash(T))
    text = json.dumps(parts, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:24], text


def recompile_q3map2():
    from tools.rend2.relight_probe.recompile import Q3MAP2
    return Q3MAP2


def cached(prefix, stock, T, bakes, compute, code=()):
    """Arrays returned by compute() (a tuple), from the cache when the key matches."""
    if not enabled():
        return compute()
    key, text = key_of(prefix, stock, T, bakes, code)
    path = CACHE / ("%s_%s_%s.npz" % (prefix, stock.replace("/", "_"), key))
    if path.exists():
        try:
            with np.load(path, allow_pickle=False) as z:
                if str(z["key"]) == text:
                    return tuple(z["v%d" % k] for k in range(int(z["n"])))
        except Exception:
            pass
    vals = compute()
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.stem + ".tmp.npz")
    np.savez_compressed(tmp, key=np.array(text), n=np.array(len(vals)), **{"v%d" % k: np.asarray(v) for k, v in enumerate(vals)})
    os.replace(tmp, path)
    return vals
