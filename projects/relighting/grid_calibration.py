"""Compatibility entry point for the physical SH1 bake.

The old LP is preserved for historical comparisons only. Production generation
does not consume probe records, old errors or fitted radiance.
"""
import argparse
from pathlib import Path
import warnings

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import csr_matrix, eye, hstack, vstack

from .campaign_points import cpu, dispatch
from .physical_grid import build


def solve(rows, energy, extended=False, guards=()):
    # Bound each vertex's change in non-solar DC. Minimize field displacement
    # and penalize interval violations before energy changes.
    keys = sorted({k for w, e, lim in rows if abs(e) > lim for k in w})
    if not keys:
        return {}
    affected = set(keys)
    if extended:
        keys = sorted(affected | {k for w,_,_ in rows if affected.intersection(w) for k in w})
    index = {k:i for i, k in enumerate(keys)}
    rr, cc, vv, bounds = [], [], [], []
    penalty = []
    for j, (w, err, lim) in enumerate([*rows, *guards]):
        if not np.isfinite(err+lim):
            continue
        for k, a in w.items():
            if k in index:
                rr.append(len(bounds))
                cc.append(index[k])
                vv.append(a*energy[k])
        if rr and rr[-1] == len(bounds):
            bounds.append([lim-err, lim+err])
            penalty.append(1e7 if j < len(rows) else 8.)
    m, n = len(bounds), len(keys)
    matrix = csr_matrix((vv, (rr, cc)), shape=(m, n))
    # Penalize changes in the reconstructed field, including cancellations
    # on shared corners. Minimize integrated absolute displacement, not just
    # relative gain (which favours bright vertices with broad support).
    cost = np.maximum(.0003, energy[keys])
    weights = np.r_[np.tile(cost, 2), penalty, np.where(np.asarray(penalty)>8., 4., .25)]
    limit = np.array(bounds).T.ravel()
    A = vstack([hstack([matrix,-matrix,-eye(m),csr_matrix((m,m))]),
                hstack([-matrix,matrix,-eye(m),csr_matrix((m,m))]),
                hstack([matrix,-matrix,csr_matrix((m,m)),-eye(m)]),
                hstack([-matrix,matrix,csr_matrix((m,m)),-eye(m)])])
    result = linprog(weights, A_ub=A, b_ub=np.r_[limit,np.zeros(2*m)],
                     bounds=[(0.,max(.45,.01/max(1e-9,energy[k]))) for k in keys]
                            +[(0.,1.)]*n+[(0.,None)]*(2*m),
                     options={"primal_feasibility_tolerance":1e-9})
    cpu.require(result.success)
    return dict(zip(keys, result.x[:n]-result.x[n:2*n]))


def positions(d):
    labels, spike, worse = d["labels"], d["peak"], d["worse"]
    affected = np.isin(labels[:, 2], labels[spike, 2])
    crossing = (labels[:, 0] == 5) & (abs(d["new"][:, 0]-d["truth"][:, 0]) > .009)
    return np.unique(d["p"][spike | worse | (crossing & (affected | (spike.sum() >= 3)))], axis=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("source","root","fixture","output"):
        parser.add_argument("--"+k,type=Path,required=True)
    legacy = ("original","sp","dense","reference")
    for k in legacy:
        parser.add_argument("--"+k,type=Path,help="Deprecated, ignored by physical bake")
    parser.add_argument("--workers",type=int,default=3)
    parser.add_argument("--maps",nargs="+",required=True)
    args = parser.parse_args()
    if any(getattr(args,k) for k in legacy):
        warnings.warn("Physical SH1 uses only the source footprint, base and scene. Run physical_audit separately.")
    cpu.require(Path("build").resolve() in args.output.resolve().parents and len(set(args.maps))==len(args.maps))
    dispatch(build,args)
