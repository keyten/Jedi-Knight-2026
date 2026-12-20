"""Optional full-base accelerator. Never approximate contact resolution."""
import ctypes
from pathlib import Path
from unittest.mock import patch

import numpy as np

from . import full_base, grid_positions as gp
from .campaign_points import dispatch, digest, write, cpu


class Classifier:
    def __init__(self, dll):
        self.call = ctypes.CDLL(str(dll.resolve())).classify_grid
        self.call.argtypes = [ctypes.c_int]+[ctypes.c_void_p]*8
        self.call.restype = None
        self.space = None
        self.reference = gp.place
        self.count = self.slow = self.checked = 0

    def __call__(self, space, geometry, points):
        if space is not self.space:
            self.space = space
            lengths = [0 if b is None else len(b) for b in space.brushes]
            self.tree = [np.ascontiguousarray(v) for v in (
                space.planes, space.nodes, space.leaves, space.refs, np.cumsum([0]+lengths,dtype=np.int32),
                np.concatenate([b for b in space.brushes if b is not None]))]
        p = np.ascontiguousarray(points, dtype=np.float64)
        flags = np.empty(len(p), np.int8)
        self.call(len(p), *(v.ctypes.data for v in (p,*self.tree,flags)))
        keep = flags == 1
        records = np.zeros(len(p), gp.POSITION)
        axes = np.tile(gp.AXES,(len(p),1))
        _, t = geometry.trace(np.repeat(p,6,axis=0)+axes,-axes)
        pending = (flags < 0) | (abs(t-1) <= .01).reshape(-1,6).any(1)
        if pending.any():
            keep[pending], records[pending] = self.reference(space,geometry,p[pending])
        # Validate an independent subset of both fast exits in every block.
        check = np.flatnonzero(~pending)[::257]
        if len(check):
            expected, positions = self.reference(space,geometry,p[check])
            np.testing.assert_array_equal(expected,keep[check])
            np.testing.assert_array_equal(positions,records[check])
        self.checked += len(check)
        self.count += len(p)
        self.slow += int(pending.sum())
        return keep, records


def fast(payload):
    name, args, _ = payload
    dest = args.output/name
    dll = Path("build/classify.dll")
    classifier = Classifier(dll)
    with patch.object(gp,"place", classifier):
        result = full_base.bake(payload)
    if classifier.count:
        write(dest/"classifier.json",cpu.encode(dict(dll=digest(dll), points=classifier.count,
                                                    contacts=classifier.slow, checked=classifier.checked)))
    return result


if __name__ == "__main__":
    dispatch(fast, full_base.options())
