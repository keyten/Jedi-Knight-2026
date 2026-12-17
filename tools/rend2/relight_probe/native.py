"""In-process tracer and fused point/spot responses (relight_native.cpp), loaded with ctypes.

Results are identical to the reference path (segtrace.exe through files, forward.geometric in numpy):
the tracer is segtrace.cpp's code and the geometric term repeats the numpy operations in double.
RELIGHT_NATIVE=0 selects the reference path everywhere. The DLL is rebuilt with the w64devkit g++ when
relight_native.cpp is newer than it; if that fails the reference path is used.
SPDX-License-Identifier: GPL-2.0-or-later
"""
import ctypes
import hashlib
import os
import subprocess
import sys
from collections import OrderedDict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
SRC = Path(__file__).with_name("relight_native.cpp")
DLL = ROOT / "build" / "relight-probe" / "relight_native.dll"
GXX = Path(r"C:\Users\Keyten\Desktop\projects\OpenJK\build\toolchain\w64devkit\bin\g++.exe")
LIGHT_CHUNK = 4096          # lights per native call: bounds the temporary copy of the results

_lib = None
_failed = False
_bvh = OrderedDict()        # content hash -> handle (a few triangle sets per scene: all, without sky)
_tree = OrderedDict()


def enabled():
    return os.environ.get("RELIGHT_NATIVE", "1") != "0" and lib() is not None


def build():
    DLL.parent.mkdir(parents=True, exist_ok=True)
    tmp = DLL.with_name("relight_native.%d.tmp.dll" % os.getpid())      # parallel workers may build at once
    cmd = [str(GXX), "-O2", "-fopenmp", "-ffp-contract=off", "-shared", "-static", "-o", str(tmp), str(SRC)]
    subprocess.run(cmd, check=True, env=dict(os.environ, PATH=str(GXX.parent) + os.pathsep + os.environ.get("PATH", "")))
    try:
        os.replace(tmp, DLL)
    except OSError:               # the DLL is loaded by another process: that one built it already
        tmp.unlink()
        if DLL.stat().st_mtime < SRC.stat().st_mtime:
            raise


def lib():
    global _lib, _failed
    if _lib is not None or _failed:
        return _lib
    try:
        if not DLL.exists() or DLL.stat().st_mtime < SRC.stat().st_mtime:
            build()
        L = ctypes.CDLL(str(DLL))
    except Exception as e:                                      # no compiler, locked file, ...
        print("relight_native unavailable (%s); using segtrace.exe and numpy" % e, file=sys.stderr, flush=True)
        _failed = True
        return None
    vp, i64, dp, fp = ctypes.c_void_p, ctypes.c_int64, ctypes.c_void_p, ctypes.c_void_p
    L.rn_bvh_create.restype, L.rn_bvh_create.argtypes = vp, [fp, i64]
    L.rn_bvh_free.argtypes = [vp]
    L.rn_tree_create.restype, L.rn_tree_create.argtypes = vp, [ctypes.c_char_p, i64]
    L.rn_tree_free.argtypes = [vp]
    L.rn_trace.argtypes = [vp, vp, fp, i64, vp]
    L.rn_responses.restype = vp
    L.rn_responses.argtypes = [vp, vp, dp, dp, dp, i64, dp, dp, vp, dp, dp, i64, ctypes.c_int, ctypes.c_double]
    L.rn_result_nnz.restype, L.rn_result_nnz.argtypes = i64, [vp]
    L.rn_result_copy.argtypes = [vp, vp, vp, vp]
    L.rn_result_free.argtypes = [vp]
    _lib = L
    return _lib


def _ptr(a):
    return a.ctypes.data_as(ctypes.c_void_p)


def _cached(cache, key, make, free, keep=4):
    h = cache.get(key)
    if h is not None:
        cache.move_to_end(key)
        return h
    h = cache[key] = make()
    while len(cache) > keep:
        free(cache.popitem(last=False)[1])
    return h


def bvh(tris):
    """BVH handle for a triangle array float32[T,3,3], built once per distinct content."""
    t = np.ascontiguousarray(tris, np.float32)
    key = (t.shape, hashlib.sha1(t.tobytes()).hexdigest())
    return _cached(_bvh, key, lambda: lib().rn_bvh_create(_ptr(t), len(t)), lib().rn_bvh_free)


def tree(data):
    """Solid tree handle for solid_tree() bytes, or None."""
    if data is None:
        return None
    key = hashlib.sha1(data).hexdigest()
    return _cached(_tree, key, lambda: lib().rn_tree_create(data, len(data)), lib().rn_tree_free)


def trace(tris, origins, ends, tree_bytes=None):
    """bspdata.trace_segments without files: bool occlusion per segment."""
    seg = np.ascontiguousarray(np.concatenate([origins, ends], 1), np.float32)
    out = np.zeros(len(seg), np.uint8)
    if len(seg):
        lib().rn_trace(bvh(tris), tree(tree_bytes), _ptr(seg), len(seg), _ptr(out))
    return out.astype(bool)


def responses(scene, lights, envelope, cut, solid):
    """forward.responses for point and spot lights: list of (int32 luxel indices, float32 codes)."""
    L = lib()
    pos = np.ascontiguousarray(scene.pos, np.float64)
    nrm = np.ascontiguousarray(scene.nrm, np.float64)
    org = np.ascontiguousarray(scene.org, np.float64)
    hb, ht = bvh(scene.tris), tree(scene.tree if solid else None)
    out = []
    for c0 in range(0, len(lights), LIGHT_CHUNK):
        ch = lights[c0:c0 + LIGHT_CHUNK]
        n = len(ch)
        origin = np.ascontiguousarray([l["origin"] for l in ch], np.float64).reshape(n, 3)
        photons = np.array([l["photons"] for l in ch], np.float64)
        spot = np.array([l["kind"] == "spot" for l in ch], np.uint8)
        normal = np.zeros((n, 3))
        rbd = np.zeros(n)
        for k, l in enumerate(ch):
            if spot[k]:
                normal[k] = l["normal"]
                rbd[k] = l["radius_by_dist"]
        h = L.rn_responses(hb, ht, _ptr(pos), _ptr(nrm), _ptr(org), len(pos), _ptr(origin), _ptr(photons), _ptr(spot),
                           _ptr(normal), _ptr(rbd), n, int(bool(envelope)), float(cut))
        try:
            nnz = L.rn_result_nnz(h)
            ptr = np.zeros(n + 1, np.int64)
            idx = np.zeros(nnz, np.int32)
            val = np.zeros(nnz, np.float32)
            L.rn_result_copy(h, _ptr(ptr), _ptr(idx), _ptr(val))
        finally:
            L.rn_result_free(h)
        out += [(idx[ptr[k]:ptr[k + 1]], val[ptr[k]:ptr[k + 1]]) for k in range(n)]
    return out
