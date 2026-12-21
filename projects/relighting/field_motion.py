"""Rerank accepted SH1 cores by short training moves and compare fixed-stencil halos."""
from collections import defaultdict
import json
import sys

import numpy as np

from .field_grid import ROOT, MAPS, TIERS, H, ag, bg, cpu, cp
from .field_audit import table
from .field_motion_cache import OUT, LENGTH


def halo(distance, width=16, shape="smooth"):
    # Distance is L-infinity from the closest selected centre. No new probes:
    # for widths above 16 move the plateau inwards, never extend beyond radius 24.
    if not 0 < width <= 24:
        raise ValueError("transition outside stencil")
    x = np.clip((min(8+width,24)-distance)/width, 0, 1)
    if shape == "linear":
        return x
    if shape == "rounded":
        # Piecewise parabolic ends, constant slope in the middle. C1 at both joins.
        t = np.minimum(x,1-x)
        u = np.where(t<.125, 4*t*t, t-.0625)/.875
        return np.where(x<.5,u,1-u)
    if shape == "smooth":
        return x*x*(3-2*x)
    if shape == "quintic":
        return x**3*(10+x*(6*x-15))
    raise ValueError(shape)


def training(base, fine, ramp, truth, scores):
    """Use six half-unit pairs per candidate, excluding independently resolved sunlight."""
    b,f,t = [v.reshape(-1,6,2) for v in (base,fine,truth)]
    r = ramp.reshape(b.shape)
    d = np.abs(np.array([-16,0,16])[:,None]+[-.25,.25])
    error = b-t
    proposed = error+r*np.tile(halo(d),(2,1))*(f-b)
    valid = np.isfinite(error).all(axis=2)
    count = valid.sum(1)
    def mean(v):
        return np.where(valid,v,0).sum(1)/np.maximum(1,count)
    gain = mean((abs(error)-abs(proposed)).mean(2))
    change = abs(np.diff(proposed,axis=2))-abs(np.diff(error,axis=2))
    risk = mean(np.maximum(0,change[:,:,0]))
    # Preserve a contribution from colour and direction, but discount cells
    # whose newly introduced step error consumes the static gain.
    priority = (gain+.25*scores)/(1+risk/.0015)**2
    return np.where((count>=3) & (gain>0),priority,-np.inf), gain, risk, count


def plan(d, name):
    k = int(d["trained"])
    ranking,gain,risk,count = training(*(d[key][:k,1] for key in ("base","fine")),d["ramp"][:k],
                                       d["reference"][:k,1],d["scores"])
    cells = d["cells"]
    order = np.argsort(-ranking,kind="stable")
    costs = json.loads((ROOT/(name+".cost")).read_bytes())["tiers"]
    rows = json.loads((OUT/(name+".nodes")).read_bytes())
    sizes = {tuple(row[:3]):len(cpu.encode(row))+1+216 for row in rows}
    result = {}
    for tier, cost in zip(TIERS,costs):
        # Charge compact JSON separators and OD02 rows. Reserve 32 bytes for settings.
        size = 0
        chosen, nodes = [], set()
        for i in order:
            if not np.isfinite(ranking[i]) or len(chosen)>=cost["cells"]:
                break
            new = {tuple(q) for q in cells[i]+H*ag.STENCIL if tuple(q) in sizes}-nodes
            price = len(cpu.encode(cells[i].tolist()))+1+sum(sizes[q] for q in new)
            if size+price+32 > sum(cost["bytes"].values()):
                continue
            size += price
            nodes.update(new)
            chosen.append(int(i))
        cpu.require(chosen)
        result[tier] = chosen
    return result, [dict(map=name, index=i, x=x,y=y,z=z, pairs=count[i], gain=gain[i], risk=risk[i],
                         score=ranking[i], small=int(i in result[24]), large=int(i in result[96]))
                    for i,(x,y,z) in enumerate(cells)]


def delta(v):
    return np.diff(v,axis=-1)


def mid(v):
    return (v[...,1:]+v[...,:-1])*.5


def parts(parent, fine, geometry, ramp):
    # Exact midpoint product rule for e = parent + geometry*ramp*(fine-parent).
    weight = geometry*ramp
    return np.stack([(1-mid(weight))*delta(parent),mid(weight)*delta(fine),
                     mid(fine-parent)*mid(ramp)*delta(geometry),
                     mid(fine-parent)*mid(geometry)*delta(ramp)])


def stats(v):
    a = abs(v[np.isfinite(v)])
    return [len(a), *[round(float(x),9) for x in (a.mean(),*np.percentile(a,[95,99,100]))]]


def describe(prefix, v):
    return dict(zip((prefix+s for s in ("N","MAE","95","99","Max")),stats(v)))


def explain(name, d):
    k = int(d["tested"])
    def old(key):
        return d[key][k:,0].reshape(-1,101)
    truth = old("reference")
    b,f = old("base")-truth, old("fine")-truth
    ramp = d["ramp"][k:].reshape(b.shape)
    tree = bg.cKDTree(d["cells"][:int(d["count"])]+8)
    g = halo(tree.query(d["points"][k:], p=np.inf)[0].reshape(b.shape))
    e = b+g*ramp*(f-b)
    known = d["original"].reshape(b.shape)-truth
    ok = np.isfinite(b)
    np.testing.assert_allclose(e[ok],known[ok],atol=1e-8)
    terms = parts(b,f,g,ramp)
    np.testing.assert_allclose(terms.sum(0),delta(e),atol=1e-10)
    good = np.isfinite(delta(e))
    switching = good & (abs(delta(g))>1e-10)
    plateau = good & (mid(g)==1)
    def mean(a,mask=good):
        return abs(a[mask]).mean() if mask.any() else np.nan
    return dict(map=name, pairs=int(good.sum()), changing=int(switching.sum()), core=int(plateau.sum()),
                old=mean(delta(b)), new=mean(delta(e)), parent=mean(terms[0]),fine=mean(terms[1]),
                geometry=mean(terms[2]), support=mean(terms[3]), frozen=mean(delta(e)-terms[2]),
                gap=mean(mid(f-b),switching), coreOld=mean(delta(b),plateau),coreNew=mean(delta(e),plateau),
                haloOld=mean(delta(b),switching),haloNew=mean(delta(e),switching))


def evaluate(name,d,plans,pooled):
    k = slice(int(d["trained"]),int(d["tested"]))
    routes = (-1,LENGTH)
    points = d["points"][k]
    ramp = d["ramp"][k].reshape(routes)
    b,f,t = [d[key][k,0].reshape(routes) for key in ("base","fine","reference")]
    old = b-t
    for tier in TIERS:
        for mode,ids in [("static",range(min(tier,int(d["count"])))),("motion",plans[tier])]:
            tree = bg.cKDTree(d["cells"][list(ids)]+8)
            dist = tree.query(points,p=np.inf)[0].reshape(routes)
            for width,shape in [(0,"parent"),(8,"smooth"),(16,"smooth"),(16,"linear"),(16,"quintic"),
                                (16,"rounded"),(22,"smooth"),(22,"rounded")]:
                mix = ramp*halo(dist,width,shape) if width else np.zeros_like(b)
                e = old+mix*(f-b)
                if name != "academy1":
                    # Inverse inclusion probabilities of the three strata.
                    n = int(d["count"])
                    weights = np.where(d["ids"]<24,24,np.where(d["ids"]<n,n-24,len(d["cells"])-n))/8
                    for channel in (0,1):
                        ec = (d["base"][k,channel]-d["reference"][k,channel]).reshape(routes)
                        shift = (d["fine"][k,channel]-d["base"][k,channel]).reshape(routes)
                        pooled[tier,mode,width,shape,channel].append((ec,ec+mix*shift,weights[:,None]))
                step = delta(e)
                np.testing.assert_allclose(step,-delta(e[:,::-1])[:,::-1],atol=1e-12)
                for group,sel in [("all",np.ones(len(b),bool)),("first",d["ids"]<24),
                                  ("middle",(d["ids"]>=24)&(d["ids"]<int(d["count"]))),
                                  ("reserve",d["ids"]>=int(d["count"]))]:
                    change = abs(e[sel])-abs(old[sel])
                    yield dict(map=name, tier=tier, ranking=mode, cells=len(ids), width=width,
                               shape=shape, group=group, affected=int((abs(change)>1e-8).sum()),
                               worse=int((change>.025).sum()),better=int((change<-.025).sum()),
                               **describe("dc",e[sel]),**describe("step",step[sel]))


def aggregate(pooled):
    for (tier,mode,width,shape,channel),samples in pooled.items():
        b,e,w = map(np.vstack,zip(*samples))
        diff = abs(e)-abs(b)
        step = delta(e)
        # Route is the unit for this comparison. Exclude unaffected ties.
        change = np.nanmean(abs(step)-abs(delta(b)),axis=1)
        def weighted(a):
            return np.nansum(w*abs(a))/np.sum(w*np.isfinite(a))
        yield dict(tier=tier, ranking=mode, width=width, shape=shape,
                   weightedDC=weighted(e),weightedStep=weighted(step),
                   channel=("full","residual")[channel], better=int((diff<-.025).sum()),
                   worse=int((diff>.025).sum()), routesImproved=int((change< -1e-10).sum()),
                   routesWorse=int((change>1e-10).sum()), **describe("dc",e), **describe("step",step))


def main(names):
    pooled = defaultdict(list)
    summary, causes, training_rows = [], [], []
    for n in names:
        with np.load(OUT/(n+".npz")) as arrays:
            d = dict(arrays)
        plans, rows = plan(d,n)
        training_rows.extend(rows)
        cp.write(OUT/(n+".plan"),cpu.encode({str(t):d["cells"][ids].tolist() for t,ids in plans.items()}))
        causes.append(explain(n,d))
        summary.extend(evaluate(n,d,plans,pooled))
        print(n, [len(v) for v in plans.values()], flush=True)
    table(OUT/"results.csv",summary)
    table(OUT/"pooled.csv",list(aggregate(pooled)))
    table(OUT/"decomposition.csv",causes)
    table(OUT/"training.csv",training_rows)


if __name__ == "__main__":
    main(sys.argv[1:] or MAPS)
