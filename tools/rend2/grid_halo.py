"""Offline t3_hevil SH refinement. No VFS output, no grid format changes."""
import csv
import json
import time
from functools import partial
from itertools import product
from pathlib import Path
from unittest.mock import patch

import numpy as np

from projects.relighting import bake_grid as bg
from projects.relighting.grid_positions import Space, open_segment, place

ROOT = Path("build/relighting/motion")
OUT = ROOT/"halo"
# Legacy probe readings in docs/rend2-grid-motion.md, in target order.
LEGACY = (.385914, .233888)
TARGETS = np.array([[512, -704, -758], [512, 448, 1802]], float)
CORNERS = np.array(list(product(range(2), repeat=3)))
Y = np.array([.2126, .7152, .0722])
# Step, extension on six sides (x-, y-, z-, x+, y+, z+), transition width.
CASES = {
    "original": (256, (0,)*6, 64),
    "core": (64, (0,)*6, 64),
    "below": (64, (0, 0, 64, 0, 0, 0), 64),
    "vertical": (64, (0, 0, 64, 0, 0, 64), 64),
    "ring64": (64, (64,)*6, 64),
    "ring128": (64, (128,)*6, 128),
    "ring256": (64, (256,)*6, 256),
    "ring256short": (64, (256,)*6, 64),
    "step128near": (128, (128,)*6, 128),
    "step128": (128, (256,)*6, 256),
}


def rows(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def save(name, records):
    with (OUT/name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=records[0])
        writer.writeheader()
        writer.writerows(records)


def bounds(base, step, extension):
    return base-step*[1, 0, 0]-extension[:3], base+step+extension[3:]


def weight(p, lo, hi, width):
    margin = np.minimum(p-lo, hi-p).min(axis=-1)
    t = np.clip(margin/width, 0, 1)
    return t*t*(3-2*t)


class Pilot:
    def __init__(self):
        files = bg.bsp.archive_view()
        raw = bg.bsp.read_member(files, "maps/t3_hevil.bsp")
        folder = ROOT/"maps/t3_hevil/lighting"
        meta = json.loads((folder/"grid.json").read_bytes())
        scene = (ROOT/"maps/t3_hevil.lightscene.json").read_bytes()
        rho = (folder/"grid.rho").read_bytes()
        assert meta["version"] == 2 and bg.sha(scene) == meta["sceneSha256"]
        assert bg.sha(raw) == meta["bspSha256"] and bg.sha(rho) == meta["materialSha256"]
        for ext,key in (("bin","arraySha256"), ("pos","placementSha256")):
            assert bg.sha((folder/("grid."+ext)).read_bytes()) == meta[key]
        self.scene = json.loads(scene)
        assert self.scene["bspSha256"] == bg.sha(raw)
        assert not any("cookie" in s["emitter"] for s in self.scene["sources"])
        self.disk = dict(self.scene, sources=[], environment=dict(self.scene["environment"], dome=None))
        world = bg.bsp.Bsp("t3_hevil", files)
        lumps = bg.bsp.bsp_lumps(raw)
        self.space = Space(lumps, world.shader_cflags)
        self.g = bg.Geometry(world, np.frombuffer(rho, "<f4").reshape(32, 3).astype(float))
        self.step = np.array(world.worldspawn["gridsize"].split(), float)
        self.origin = np.ceil(world.models[0]["mins"]/self.step)*self.step
        self.dims = (np.floor(world.models[0]["maxs"]/self.step)-self.origin/self.step+1).astype(int)
        assert np.all(self.step == 256) and np.array_equal(self.step, meta["step"])
        assert np.array_equal(self.origin, meta["origin"]) and np.array_equal(self.dims, meta["dimensions"])
        self.styles = np.frombuffer(lumps[15],"u1").reshape(-1,30)[np.frombuffer(lumps[17],"<u2"),24:28]

    def valid(self, p):
        return (min(self.space.leaf(p)[:2]) >= 0 and
                all(d.max() > .125 for _,d in self.space.nearby(p,1)))

    def light(self, p):
        # Direct and disk reproduce the earlier 8x8 study. The remaining
        # 27 columns are unmodified v2 (2x2 + one 32-ray bounce) in scene units.
        with patch.object(bg, "samples", partial(bg.samples, rect_steps=8)):
            direct = [bg.illuminate(self.g, s, {}, p)[:,0] @ Y*.282094792
                      for s in (self.scene, self.disk)]
        full = bg.bake(self.g, self.scene, {}, p)[:,:9].reshape(len(p),27)
        return np.column_stack([*direct, full])*1e-4

    def points(self, zone, base):
        # Reuse exactly the historical split, including both original targets.
        pts, tags = [], []
        for r in rows(Path("docs/grid-motion/refined.csv")):
            if int(r["zone"]) == zone and r["kind"] != "seam":
                pts.append([float(r[k]) for k in "xyz"])
                tags.append(r["kind"])
        # Same blind sample in all 34 surrounding cells, independent of brightness.
        rng = np.random.default_rng(2517+zone)
        for cell in product(range(-2,2), range(-1,2), range(-1,2)):
            if cell in ((-1,0,0), (0,0,0)):
                continue
            for frac in rng.uniform(.01,.99,(32,3)):
                q = base+(cell+frac)*self.step
                if self.valid(q):
                    pts.append(q)
                    tags.append("neighbor")
        route = [r for r in rows(ROOT/"matched.csv") if r["zone"]=="t3_hevil"+str(zone)]
        for r in route:
            pts.append([float(r[k]) for k in "xyz"])
            tags.append("walk")
        # Pair open points 0.0256 units inside/outside each external face.
        for ext in dict.fromkeys(v[1] for v in CASES.values()):
            lo,hi = bounds(base,self.step,ext)
            for axis,side in product(range(3),range(2)):
                for uv in product((.07,.23,.41,.63,.86),repeat=2):
                    q = lo+(hi-lo)*np.insert(uv,axis,side)
                    delta = np.eye(3)[axis]*.0256*(1-2*side)
                    if self.valid(q+delta) and self.valid(q-delta):
                        pts.extend([q+delta,q-delta])
                        tags.extend(["inside"+str(ext),"outside"+str(ext)])
        return np.asarray(pts),np.asarray(tags),route

    def nodes(self, base):
        lo,hi = bounds(base,self.step,(256,)*6)
        # A coarse guard cell outside the largest box supplies seam controls.
        axes = [np.arange(a-256,b+257,256) for a,b in zip(lo,hi)]
        outer = np.array(list(product(*axes)))
        inner = np.array(list(product(*(np.arange(a,b+1,64) for a,b in zip(lo,hi)))))
        xyz = np.unique(np.vstack([outer,inner]),axis=0)
        keep, delta = place(self.space,self.g,xyz)
        standard = ((xyz-self.origin)%self.step == 0).all(1)
        ids = np.ravel_multi_index(((xyz[standard]-self.origin)/self.step).astype(int).T[::-1],self.dims[::-1])
        types = self.styles[ids]
        style = (types == [0,255,255,255]).all(1)
        bad = np.zeros(len(xyz),bool)
        bad[standard] = (~style) & (types[:,0]!=255)
        keep[standard] &= style
        q = xyz+delta["delta"]
        return xyz,q,keep,bad,standard

    def interpolate(self, p, h, lookup, q, keep, bad, light):
        x = (p-self.origin)/h
        corners = np.floor(x).astype(int)[:,None]+CORNERS
        nodes,inv = np.unique(corners.reshape(-1,3),axis=0,return_inverse=True)
        ix = np.array([lookup[tuple(v)] for v in self.origin+nodes*h])[inv.reshape(-1,8)]
        w = np.prod(1-abs(corners-x[:,None]),axis=2)
        reject = (bad[ix] & (w>0)).any(1)
        d = q[ix]-p[:,None]
        _,t = self.g.trace(np.repeat(p,8,axis=0),bg.unit(d.reshape(-1,3)))
        w *= keep[ix] & (t.reshape(-1,8) >= np.linalg.norm(d,axis=2)-.01)
        for i in range(len(p)):
            active = np.flatnonzero(w[i])
            if not len(active):
                continue
            radius = np.linalg.norm(d[i,active],axis=1).max()+.01
            brushes = [(n,a) for n,a in self.space.nearby(p[i],radius) if a.max()<=radius]
            for j in active:
                if not open_segment(brushes,d[i,j]):
                    w[i,j] = 0
        support = w.sum(1)
        value = np.einsum("ij,ijk->ik",w,light[ix])/np.maximum(support[:,None],1e-12)
        value[reject | (support<.25)] = np.nan
        return value,support

    def sample(self, zone):
        start = time.perf_counter()
        base = self.origin+np.floor((TARGETS[zone]-self.origin)/self.step)*self.step
        p,tags,route = self.points(zone,base)
        xyz,q,keep,bad,standard = self.nodes(base)
        print(zone, "receivers",len(p),"nodes",keep.sum(),flush=True)
        # Compute the union once. No estimates are fitted on the test points.
        unique,inv = np.unique(np.vstack([p,q[keep]]),axis=0,return_inverse=True)
        values = self.light(unique)[inv.ravel()]
        truth = values[:len(p)]
        light = np.zeros((len(q),values.shape[1]))
        light[keep] = values[len(p):]
        print(zone, "light seconds",time.perf_counter()-start,flush=True)
        lookup = {tuple(v):i for i,v in enumerate(xyz)}
        grids = {}
        for h in (256,128,64):
            # Outside the fine volume the coarse estimate is used directly.
            lo,hi = bounds(base,self.step,(256,)*6)
            sel = ((p>=lo)&(p<hi)).all(1) if h!=256 else np.ones(len(p),bool)
            v,w = np.full_like(truth,np.nan),np.zeros(len(p))
            v[sel],w[sel] = self.interpolate(p[sel],h,lookup,q,keep,bad,light)
            grids[h] = v,w
            print(zone, h, "elapsed",time.perf_counter()-start,flush=True)
        return base,p,tags,route,xyz,keep,standard,truth,grids


def merge(coarse, fine, alpha):
    # A declined coarse sample remains a refusal. A missing fine sample
    # never takes away an otherwise usable ordinary interpolation.
    ok = np.isfinite(fine[:,0]) & np.isfinite(coarse[:,0]) & (alpha > 0)
    value = coarse.copy()
    value[ok] += alpha[ok,None]*(fine[ok]-coarse[ok])
    return value


def guard(legacy, dc):
    # Offline replay of tr_lightscene_grid.inc for one continuous identity.
    previous = False
    result = []
    for old,new in zip(legacy,dc):
        t = np.clip(2-abs(np.log2(new/old)),0,1) if old >= .001 and new > 0 else 0.
        confidence = t*t*(3-2*t)
        previous = confidence >= (.25 if previous else .75)
        result.append(previous)
    return np.array(result)


def dc(values):
    return values[:,2:5] @ Y*.282094792


def axis_error(estimate, truth):
    def project(data):
        rgb = data[:,2:].reshape(-1,9,3)
        light = np.einsum("ak,nkc->nac",bg.basis(bg.AXES),rgb)
        return np.maximum(light,0) @ Y
    return np.abs(project(estimate)-project(truth)).mean(axis=1)


def summarize(zone, data, results, samples, seam, decisions, events):
    base,p,tags,route,xyz,keep,standard,truth,grids = data
    coarse = grids[256][0]
    eligible = np.isfinite(coarse[:,0])
    # Check the selection on independent edge midpoints / centers before
    # comparing holdouts. No loss or support-count term in the trigger.
    for sign in (1,-1):
        train = (tags=="train") & ((p[:,0]-base[0])*sign>=0) & eligible
        assert abs(truth[train,0]-coarse[train,0]).max()>.05
    original = [r for r in rows(Path("docs/grid-motion/refined.csv"))
                if int(r["zone"])==zone and r["kind"]!="seam"]
    assert np.allclose(truth[:len(original),0], [float(r["direct"]) for r in original],atol=1e-6)
    hidden = np.zeros(len(tags),bool)
    hidden[:len(original)] = [int(r["occluded"]) for r in original]
    hold = tags=="hold"
    near = tags=="neighbor"
    walk = tags=="walk"
    legacy = np.array([float(r["legacy"]) for r in route])
    assert len(set(r["key"] for r in route)) == 1
    assert np.all(np.diff([int(r["frame"]) for r in route]) == 1)
    assert np.all(np.linalg.norm(np.diff(p[walk],axis=0),axis=1)<128)
    assert eligible[walk].all()
    target = np.flatnonzero(tags=="target").item()
    for case,(h,ext,width) in CASES.items():
        lo,hi = bounds(base,np.full(3,256.),ext)
        alpha = weight(p,lo,hi,width) if h!=256 else np.zeros(len(p))
        fine,support = grids[h]
        value = merge(coarse,fine,alpha)
        assert np.array_equal(eligible,np.isfinite(value[:,0]))
        in_box = ((xyz>=lo)&(xyz<=hi)&((xyz-base)%h==0)).all(axis=1)
        extra = int((in_box & keep & ~standard).sum())
        added = int((in_box & ~standard).sum())
        angular = axis_error(value,truth)
        delta = abs(value[:,0]-truth[:,0])
        dc_delta = abs(dc(value)-dc(truth))
        sun_delta = abs(value[:,1]-truth[:,1])
        for label,group in (("core",hold), ("neighbors",near),
                            ("dark",hold & (truth[:,0]<.01)), ("behind",hold & hidden),
                            ("neighborDark",near & (truth[:,0]<.01)), ("walk",walk)):
            ok = group & eligible
            if not ok.any():
                continue
            results.append(dict(zone=zone,case=case,group=label,total=int(group.sum()),
                accepted=int(ok.sum()),affected=int((ok & (alpha>0)).sum()),
                fineMiss=int((ok & (alpha>0) & ~np.isfinite(fine[:,0])).sum()),
                extraCandidates=added,extraNodes=extra,recordBytes=extra*128,
                directMAE=delta[ok].mean(),directP95=np.percentile(delta[ok],95),
                directMax=delta[ok].max(),sunMAE=sun_delta[ok].mean(),
                fullMAE=dc_delta[ok].mean(),axisMAE=angular[ok].mean(),
                worse=int((ok & (delta > abs(coarse[:,0]-truth[:,0])+1e-7)).sum())))
        i = target
        if case=="original":
            assert np.isclose(dc(value)[i], (.721166,.417280)[zone], atol=1e-6)
        samples.append(dict(zone=zone,case=case,legacy=LEGACY[zone],
                            guardCold=int(guard([LEGACY[zone]], [dc(value)[i]])[0]),alpha=alpha[i],support=support[i],
                            direct=value[i,0],refDirect=truth[i,0],sun=value[i,1],refSun=truth[i,1],
                            full=dc(value)[i],refFull=dc(truth)[i],axisMAE=angular[i]))
        a = np.flatnonzero(tags=="inside"+str(ext))
        b = a+1
        assert np.all(tags[b]=="outside"+str(ext))
        pairs = eligible[a]&eligible[b]
        j,k = a[pairs],b[pairs]
        seam.append(dict(zone=zone,case=case,open=len(a),pairs=len(j),
                         oneSide=int((eligible[a]!=eligible[b]).sum()),
                         directJump=abs(value[j,0]-value[k,0]).max(),
                         fullJump=abs(dc(value)[j]-dc(value)[k]).max(),
                         blendResidual=abs(value[j,0]-coarse[j,0]).max(),
                         hardResidual=np.nanmax(abs(fine[j,0]-coarse[j,0]))))
        sh = dc(value)[walk]
        chosen = guard(legacy,sh)
        changes = np.flatnonzero(np.diff(chosen))+1
        output = np.where(chosen,sh,legacy)
        if case in ("ring64","step128","original"):
            for source,signal in [(case,sh)]+([("reference",dc(truth)[walk])] if case=="original" else []):
                state = guard(legacy,signal)
                for n in np.flatnonzero(np.diff(state))+1:
                    events.append(dict(zone=zone,case=source,frame=route[n]["frame"],
                        x=route[n]["x"],y=route[n]["y"],z=route[n]["z"],toSH=int(state[n]),
                        oldRatio=signal[n-1]/legacy[n-1],ratio=signal[n]/legacy[n],
                        legacy=legacy[n],sh=signal[n],ref=dc(truth)[walk][n]))
        decisions.append(dict(zone=zone,case=case,n=len(sh),accepted=int(chosen.sum()),
                              onReference=int(guard(legacy,dc(truth)[walk]).sum()),
                              switches=len(changes),aba=int((np.diff(changes)==1).sum()),
                              maxEV=np.max(abs(np.diff(np.log2(output)))),
                              maxSH_EV=np.max(abs(np.diff(np.log2(sh)))),
                              peakVsRecorded=np.max(abs(sh-[float(r["L2"]) for r in route]))))
        if case=="original":
            print("recorded comparison",decisions[-1],flush=True)


def main():
    OUT.mkdir(exist_ok=True,parents=True)
    pilot = Pilot()
    tables = [[],[],[],[],[]]
    for zone in range(2):
        summarize(zone,pilot.sample(zone),*tables)
    for name,table in zip(("errors","targets","seams","guard","events"),tables):
        save(name+".csv",table)


if __name__=="__main__":
    main()
