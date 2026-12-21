"""Select complete connected XY cores with a low-contrast exterior ring."""
from dataclasses import dataclass
from itertools import product
import json
import sys

import numpy as np

from .field_blocks_cache import OUT, GRID
from .field_grid import MAPS, ROOT, H, TIERS, ag, cpu, cp
from .field_motion import halo
from .field_audit import table


@dataclass
class Block:
    seed: int
    cells: tuple
    gain: float
    edge: float
    center: float
    step: float
    coarse: float
    faces: int
    square: bool

    def merit(self, strategy):
        if strategy=="square":
            return self.gain if self.square else -np.inf
        if strategy=="gain":
            return self.gain/len(self.cells)
        # Score integrated DC benefit, not just the peak. The first penalty
        # discourages cutting through a large correction. The second rejects
        # edges which look quiet but have poor support or high step error.
        price = len(self.cells)+3
        ratio = self.edge/max(.005,self.center)
        if strategy=="bridge":
            # Reward moving the seam relative to the correction being kept.
            # Penalise positive step changes on both scales, without an
            # absolute DC penalty that simply favours dark rooms.
            if ratio>=1:
                return -np.inf
            drift = max(self.step,self.coarse,0.)
            return self.gain*(1-ratio)**2/(price*(1+drift/.0005))
        penalty = 1+(self.edge/.025)**2+ratio**2
        if strategy=="safe" and (self.step>0 or self.coarse>0):
            return -np.inf
        if strategy not in ("edge","safe"):
            raise ValueError(strategy)
        return self.gain/(price*penalty*(1+max(0,self.step)/.001))


def rectangles():
    # Inclusive bounds relative to the seed. Each side can move independently.
    for left,right,down,up in product(range(3),repeat=4):
        if (left+right+1)*(down+up+1)<2:
            continue
        yield np.array([-left,-down,0]),np.array([right,up,0])


def excess(error, after, axis):
    a = abs(np.diff(after,axis=axis))-abs(np.diff(error,axis=axis))
    return np.nansum(a)


def proposals(d):
    keys = set(map(tuple,d["keys"]))
    # Two orthogonal 0.5 moves at every position of a 7x7 window.
    b,f,t = (d[k][:,1].reshape(-1,len(GRID),2,2) for k in ("b","f","t"))
    r = d["r"].reshape(b.shape)
    points = d["p"].reshape(*b.shape,3)
    for i,seed in enumerate(d["ids"]):
        origin = d["cells"][seed]
        cells = origin+H*GRID
        possible = np.array([tuple(c) in keys for c in cells])
        mid = len(GRID)//2
        if not possible[mid]:
            continue
        e = b[i]-t[i]
        fine = f[i]-b[i]
        valid = np.isfinite(e).all(axis=(1,2))
        if not valid[mid]:
            continue
        # A ring centre immediately across an exposed face is where cubic
        # blending has maximum slope. Diagonal ring cells still enter the
        # integrated loss. Ignore inaccessible faces, not dark ones.
        for lo,hi in rectangles():
            outside = np.maximum(lo-GRID,GRID-hi).clip(min=0)
            core = outside.max(1)==0
            if not possible[core].all() or not valid[core].all():
                continue
            face = outside.sum(1)==1
            available = face & valid
            if available.sum()*2 < face.sum():
                continue
            edge = float(abs(fine[available]).mean())
            center = float(abs(fine[core]).mean())
            a = origin+H*lo+8
            z = origin+H*hi+8
            # For a filled rectangle the L-infinity distance to its nearest
            # centre is exact outside the core after clamping below at 8.
            dist = np.maximum(a-points[i],points[i]-z).max(axis=-1)
            w = halo(dist)*r[i]
            after = e+w*fine
            gain = np.nansum(abs(e)-abs(after))/4
            if gain <= 0:
                continue
            n = int((core|face).sum())
            short = excess(e,after,2)/(2*n)
            # Also check long differences across adjacent cells so that
            # nearly constant centre samples cannot hide a sign change.
            errors = [v.mean((1,2)).reshape(7,7) for v in (e,after)]
            long = sum(excess(*errors,axis) for axis in (0,1))/(2*n*32)
            yield Block(int(seed),tuple(map(tuple,cells[core].tolist())),float(gain),edge,
                        center,float(short),float(long),int(available.sum()),
                        bool(np.all((hi-lo)[:2]==1)))


def choose(blocks, strategy, cost, sizes):
    # Non-overlap includes both halos, so individual training estimates
    # are additive. Account for shared nodes on the outside of the stencil.
    ranked = sorted(((b.merit(strategy),b) for b in blocks),
                    key=lambda item:(-item[0],item[1].seed,item[1].cells))
    selected, occupied, used = [],set(),set()
    spent, count = 32,0
    cap = sum(cost["bytes"].values())
    for score,block in ranked:
        if not np.isfinite(score) or count>=cost["cells"]:
            break
        if count+len(block.cells)>cost["cells"]:
            continue
        ring = {tuple(q) for c in block.cells for q in c+H*cpu.RING}
        if occupied.intersection(ring):
            continue
        extra = {tuple(q) for c in block.cells for q in c+H*ag.STENCIL if tuple(q) in sizes}-used
        charge = sum(len(cpu.encode(c))+1 for c in block.cells)+sum(sizes[q] for q in extra)
        if spent+charge>cap:
            continue
        spent += charge
        count += len(block.cells)
        used.update(extra)
        occupied.update(ring)
        selected.append(block)
    return selected


def run(name):
    with np.load(OUT/(name+".npz")) as archive:
        d = dict(archive)
    blocks = list(proposals(d))
    costs = json.loads((ROOT/(name+".cost")).read_bytes())["tiers"]
    nodes = json.loads((OUT/(name+".nodes")).read_bytes())
    sizes = {tuple(row[:3]):len(cpu.encode(row))+217 for row in nodes}
    plans,rows = {},[]
    for tier,cost in zip(TIERS,costs):
        plans[str(tier)] = {}
        for mode in ("square","gain","edge","safe","bridge"):
            chosen = choose(blocks,mode,cost,sizes)
            cells = [c for block in chosen for c in block.cells]
            plans[str(tier)][mode] = cells
            if mode=="bridge":
                # Paired counterfactual: same seed positions without extending the cores.
                plans[str(tier)]["seedsOnly"] = [d["cells"][b.seed].tolist() for b in chosen]
            faces = sum(b.faces for b in chosen)
            gap = sum(b.faces*b.edge for b in chosen)/max(faces,1)
            center = sum(len(b.cells)*b.center for b in chosen)/max(len(cells),1)
            rows.append(dict(map=name,tier=tier,method=mode,blocks=len(chosen),cells=len(cells),
                             faces=faces,edge=gap,core=center,trainGain=sum(b.gain for b in chosen)))
    cp.write(OUT/(name+".plan"),cpu.encode(plans))
    table(OUT/(name+".plan.csv"),rows)
    print(name,len(blocks),[r["cells"] for r in rows],flush=True)


if __name__=="__main__":
    for name in sys.argv[1:] or MAPS:
        if name not in MAPS:
            raise ValueError(name)
        run(name)
