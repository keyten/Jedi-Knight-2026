"""Rank connected SH1 proposals by local step loss on held-in pairs only."""
from dataclasses import dataclass
import json
import sys

import numpy as np

from .field_blocks import Block, choose, proposals
from .field_motion import halo
from .field_grid import ROOT, MAPS, TIERS, cpu, cp
from .field_tail_cache import PRIOR, OUT
from .field_audit import table


@dataclass
class Candidate(Block):
    benefit: float
    drift: float
    tail: float
    peak: float

    def merit(self, strategy):
        base = super().merit("bridge")
        if not np.isfinite(base) or self.benefit<=0:
            return -np.inf
        # Relative edge attenuation as before. Use both heights and the centre
        # for DC and prevent a negative average hiding local regressions.
        ratio = self.edge/max(.005,self.center)
        value = self.benefit*(1-ratio)**2/(len(self.cells)+3)
        penalty = 1+max(0,self.drift)/.0002+max(0,self.coarse)/.0005
        if strategy=="planes":
            return value/penalty
        if strategy=="peak":
            return value/(penalty+(self.peak/.004)**2)
        if strategy=="soft":
            # Only charge excess above a 0.005 DC tolerance.
            return value/(penalty+max(0,self.tail/.005-1)**2)
        if strategy=="tail":
            return value/(penalty+(self.tail/.001)**2)
        if strategy=="strict":
            if self.drift>0 or self.coarse>0:
                return -np.inf
            return value/(penalty+(self.tail/.001)**2)
        raise ValueError(strategy)


def losses(old,new):
    # Last dimension is a 0.5 pair. Only finite pairs enter. Upper decile
    # of positive growth, with zeros for stable/improved pairs.
    a,b = (abs(np.diff(x,axis=-1)).ravel() for x in (old,new))
    ids = np.isfinite(a+b)
    diff = b[ids]-a[ids]
    n = (len(diff)+9)//10
    upper = np.partition(diff.clip(min=0),-n)[-n:]
    return diff.mean(),upper.mean(),upper.max()


def candidates(d,extra):
    def stack(k):
        a = []
        for data in (d,extra):
            x = data[k]
            if k in ("b","f","t"):
                x = x[:,1]  # discount separately reconstructed disk
            a.append(x.reshape(len(d["ids"]),49,2,2,*x.shape[1:]))
        return np.concatenate(a,axis=2)

    p,r,b,f,t = map(stack,("p","r","b","f","t"))
    lookup = {seed:i for i,seed in enumerate(d["ids"])}
    for block in proposals(d):
        if not np.isfinite(block.merit("bridge")):
            continue
        i = lookup[block.seed]
        center = np.array(block.cells)+8
        dist = np.maximum(center.min(0)-p[i],p[i]-center.max(0)).max(-1)
        g = halo(dist)
        old = b[i]-t[i]
        new = old+g*r[i]*(f[i]-b[i])
        active = g.max(-1)>0
        gain = np.nansum(abs(old)-abs(new))/8
        if gain<=0:
            continue
        yield Candidate(**vars(block),benefit=gain,**dict(zip(
            ("drift","tail","peak"),losses(old[active],new[active]))))


def run(name):
    with np.load(PRIOR/(name+".npz")) as d,np.load(OUT/(name+".npz")) as extra:
        blocks = list(candidates(dict(d),dict(extra)))
    costs = json.loads((ROOT/(name+".cost")).read_bytes())["tiers"]
    nodes = json.loads((PRIOR/(name+".nodes")).read_bytes())
    sizes = {tuple(row[:3]):len(cpu.encode(row))+217 for row in nodes}
    plans,rows = {},[]
    for tier,cost in zip(TIERS,costs):
        plans[str(tier)] = {}
        for mode in ("planes","peak","tail","strict","soft"):
            chosen = choose(blocks,mode,cost,sizes)
            cells = [c for block in chosen for c in block.cells]
            plans[str(tier)][mode] = cells
            for b in chosen:
                rows.append(dict(map=name,tier=tier,method=mode,seed=b.seed,cells=len(b.cells),
                                 gain=b.benefit,drift=b.drift,tail=b.tail,peak=b.peak))
    cp.write(OUT/(name+".plan"),cpu.encode(plans))
    table(OUT/(name+".plan.csv"),rows)
    print(name,[[len(c) for c in modes.values()] for modes in plans.values()],flush=True)


if __name__=="__main__":
    for name in sys.argv[1:] or MAPS:
        if name not in MAPS:
            raise ValueError(name)
        run(name)
