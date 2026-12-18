"""Offline disk visibility and guard attribution on the two recorded hevil walks."""
import csv
from pathlib import Path

import numpy as np

from grid_halo import (CORNERS, ROOT, TARGETS, Y, Pilot, axis_error, bg, guard,
                       merge, place, rows)

OUT = ROOT / "disk"
DISK, DOME, LOCAL, BOUNCE = range(4)
PARTS = ("disk", "dome", "local", "bounce")


def visibility(pilot, p):
    # Same four directions and normal-illuminance convention as bake_grid.
    sun = pilot.disk["environment"]["directional"]
    axis = bg.unit(np.array(sun["toEmitter"]))
    u = bg.unit(np.cross(axis, [1, 0, 0] if abs(axis[0]) < .9 else [0, 1, 0]))
    v = np.cross(axis, u)
    radius = np.tan(np.radians(sun["diameterDegrees"]*.5))/np.sqrt(2)
    rays = bg.unit(axis + radius*np.array([u, -u, v, -v]))
    mask = np.column_stack([pilot.g.sky[pilot.g.trace(p, np.broadcast_to(d, p.shape))[0]]
                            for d in rays])
    flux = sun["directNormalLux"] / (4*(rays @ axis))
    rgb = flux[:, None]*sun["colorY1"]
    kernel = (bg.kernel(rays)[:, :9, None]*rgb[:, None, :]).reshape(4, 27)*1e-4
    np.testing.assert_allclose(mask @ kernel, components(pilot, p, True), atol=1e-10)
    return mask, kernel


def components(pilot, p, disk_only=False):
    """Keep the four directional samples in the disk's own RGB SH contribution."""
    def direct(scene):
        return bg.illuminate(pilot.g, scene, {}, p)[:, :9]

    disk = direct(pilot.disk)
    if disk_only:
        return disk.reshape(len(p), 27) * 1e-4
    sky = direct(dict(pilot.scene, sources=[]))
    total = direct(pilot.scene)
    full = bg.bake(pilot.g, pilot.scene, {}, p)[:, :9]
    return np.stack([disk, sky-disk, total-sky, full-total], axis=1).reshape(len(p), -1) * 1e-4


def sample(pilot, p, step, disk_only):
    # Only materialize nodes touched by this experiment. Reuse BSP style
    # exclusions even on the nested lattices. No new valid coarse samples.
    cell = np.floor((p-pilot.origin)/step)
    coords = pilot.origin + (cell[:, None] + CORNERS)*step
    xyz = np.unique(coords.reshape(-1, 3), axis=0)
    keep, records = place(pilot.space, pilot.g, xyz)
    q = xyz + records["delta"]
    bad = np.zeros(len(xyz), bool)
    standard = ((xyz-pilot.origin) % pilot.step == 0).all(axis=1)
    index = ((xyz[standard]-pilot.origin)/pilot.step).astype(int)
    style = pilot.styles[np.ravel_multi_index(index.T[::-1], pilot.dims[::-1])]
    static = (style == [0, 255, 255, 255]).all(axis=1)
    keep[standard] &= static
    bad[standard] = ~static & (style[:, 0] != 255)
    light = np.zeros((len(q), 4 if disk_only else 108))
    if disk_only:
        light[keep], kernel = visibility(pilot, q[keep])
    else:
        light[keep] = components(pilot, q[keep])
    lookup = {tuple(v): i for i, v in enumerate(xyz)}
    value, support = pilot.interpolate(p, step, lookup, q, keep, bad, light)
    if disk_only:
        value = value @ kernel
    return value, support, int(keep.sum())


def dc(parts):
    return parts.reshape(len(parts), 4, 27)[:, :, :3] @ Y * .282094792


def axes(parts):
    return np.column_stack([np.zeros((len(parts), 2)), parts.reshape(-1, 4, 27).sum(1)])


def replace(base, finer, indices):
    result = base.copy().reshape(-1, 4, 27)
    source = finer.reshape(len(base), -1, 27)
    for i in indices:
        new = source[:, i]
        result[:, i] = merge(result[:, i], new, np.ones(len(base)))
    return result.reshape(len(base), -1)


def inputs(pilot, zone):
    route = [r for r in rows(ROOT/"matched.csv") if r["zone"] == f"t3_hevil{zone}"]
    controls = [r for r in rows(Path("docs/grid-motion/refined.csv"))
                if int(r["zone"]) == zone and r["kind"] == "hold"]
    p = np.array([[float(r[k]) for k in "xyz"] for r in route + controls] + [TARGETS[zone].tolist()])
    n = len(route)
    assert n == (150, 151)[zone] and len({r["key"] for r in route}) == 1
    assert np.all(np.diff([int(r["frame"]) for r in route]) == 1)
    assert np.all(np.linalg.norm(np.diff(p[:n], axis=0), axis=1) < 128)
    # ring64 is at full weight throughout these two cells.
    base = np.floor(TARGETS[zone]/pilot.step)*pilot.step
    assert np.all(p >= base-[256, 0, 0]) and np.all(p <= base+pilot.step)
    coarse, _, _ = sample(pilot, p, 256, False)
    fine, support, count = sample(pilot, p, 64, False)
    valid = np.isfinite(coarse[:, 0])
    assert valid[:n].all() and valid[-1] and np.isfinite(fine[valid]).all()
    p = p[valid]
    truth = components(pilot, p)
    return route, p, coarse[valid], fine[valid], support[valid], count, truth


def compare(pilot, zone, summary, frames):
    route, p, coarse, base, support, count, truth = inputs(pilot, zone)
    n = len(route)
    legacy = np.array([float(r["legacy"]) for r in route])
    ref = dc(truth)
    expected = guard(legacy, ref[:n].sum(1))
    assert expected.sum() == (127, 151)[zone]

    def test(name, estimate, nodes=0, weights=None):
        part = dc(estimate)
        signal = part.sum(1)
        error = abs(signal-ref.sum(1))
        angular = axis_error(axes(estimate), axes(truth))
        state = guard(legacy, signal[:n])
        transitions = np.flatnonzero(np.diff(state))+1
        ev = abs(np.diff(np.log2(np.where(state, signal[:n], legacy))))
        raw = abs(np.diff(np.log2(signal[:n])))
        if name == "ring64":
            assert state.sum() == (73, 151)[zone]
            assert np.isclose(error[:n].mean(), (.016393, .089848)[zone], atol=1e-5)
        record = dict(zone=zone, case=name, nodes=nodes, accepted=int(state.sum()),
                      switches=len(transitions), aba=int((np.diff(transitions) == 1).sum()),
                      disagree=int((state != expected).sum()),
                      events=" ".join(route[j]["frame"] for j in transitions),
                      p95EV=np.percentile(ev, 95), maxEV=ev.max(),
                      rawP95=np.percentile(raw, 95), rawMax=raw.max())
        for group, sel in (("walk", slice(n)), ("hold", slice(n, -1)), ("target", slice(-1, None))):
            diff = abs(part[sel]-ref[sel])
            metadata = record if group == "walk" else dict(zone=zone, case=name)
            summary.append(dict(metadata, group=group, n=len(diff),
                                misses=int(np.sum(weights[sel] < .25)) if weights is not None else 0,
                                mae=error[sel].mean(), p95=np.percentile(error[sel], 95),
                                peak=error[sel].max(), axisMAE=angular[sel].mean(),
                                directMAE=abs((part[sel]-ref[sel])[:, :3].sum(1)).mean(),
                                **dict(zip(PARTS, diff.mean(0)))))
        for j, r in enumerate(route):
            ratio = signal[j]/legacy[j]
            t = np.clip(2-abs(np.log2(ratio)), 0, 1)
            frames.append(dict(zone=zone, case=name, frame=r["frame"], key=r["key"],
                               x=r["x"], y=r["y"], z=r["z"], legacy=legacy[j],
                               support64=support[j], support=weights[j] if weights is not None else "",
                               **dict(zip(PARTS, part[j])), sh=signal[j], ratio=ratio,
                               confidence=t*t*(3-2*t), selected=int(state[j]),
                               refSH=ref[j].sum(), refSelected=int(expected[j])))

    test("reference", truth)
    test("ordinary", coarse)
    test("ring64", base, count, support)
    if zone:
        mask64, w64, nodes64 = sample(pilot, p, 64, True)
        same = replace(base, mask64, [DISK])
        np.testing.assert_allclose(same, base, atol=1e-10)
        test("disk64", same, nodes64, w64)
        test("pointDisk", replace(base, truth, [DISK]))
    else:
        for i, label in enumerate(PARTS):
            test("point"+label.title(), replace(base, truth, [i]))
        test("pointLocalBounce", replace(base, truth, [LOCAL, BOUNCE]))
        test("pointDirect", replace(base, truth, [DISK, DOME, LOCAL]))
    for step in (32, 16, 8):
        values, w, nodes = sample(pilot, p, step, bool(zone))
        if zone:
            test(f"disk{step}", replace(base, values, [DISK]), nodes, w)
        else:
            test(f"full{step}", replace(base, values, range(4)), nodes, w)
            for i in (LOCAL, BOUNCE, DOME):
                test(f"{PARTS[i]}{step}", replace(base, values, [i]), nodes, w)
    print("finished", zone, flush=True)


def main():
    pilot = Pilot()
    summary, frames = [], []
    for zone in range(2):
        compare(pilot, zone, summary, frames)
    OUT.mkdir(exist_ok=True, parents=True)
    selected = [r for r in frames if r["case"] in ("reference", "ring64", "disk8", "full8")]
    for name, data in (("summary", summary), ("frames", frames), ("comparison", selected)):
        with (OUT/(name+".csv")).open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=data[0])
            writer.writeheader()
            writer.writerows(data)


if __name__ == "__main__":
    main()
