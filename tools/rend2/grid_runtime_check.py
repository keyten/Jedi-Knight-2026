"""Verify delayed timings, negative cases and both directions of the 08B SP replay."""
import json
from pathlib import Path
import re
import sys

import numpy as np


def check(ok, why):
    if not ok:
        raise RuntimeError(why)


def percentiles(v):
    return np.percentile(v, [50, 95, 99, 100]).round(8).tolist() if len(v) else None


def read(root, case):
    text = (root/case/"home/base/qconsole.log").read_text(errors="replace")
    check("SH_DONE" in text and "PARTICLE_PROFILE_BUFFER_OVERFLOW" not in text, case)
    return text


def traced_reader(pilots, name):
    from projects.relighting import adaptive_reader as cpu
    folder = pilots/name/"lighting"
    meta = json.loads((folder/"build.json").read_bytes())
    layout, base, identity = cpu.base(folder, meta["inputs"]["bsp"], meta["inputs"]["scene"])
    layer = cpu.load(folder/"grid.sh1", identity, layout, base, meta["settings"])
    check(layer is not None, name+" unreadable sidecar")
    # The engine rejects styled queries before interpolation. Isolate the
    # arithmetic on these static pilots, with the actual segment outcomes.
    return cpu.Reader(layout, base, np.ones(np.prod(layout[2])), lambda p: True, None, layer)


def traced_sample(reader, block, xyz):
    ends, visible = [], []
    for line in re.findall(r"GridRay (.*)", block):
        _, x, y, z, _, fraction, start, solid, _, _ = line.split()
        ends.append([float(x), float(y), float(z)])
        visible.append(float(fraction) == 1 and start == solid == "0")
    for line in re.findall(r"RefineRay (.*)", block):
        _, _, x, y, z, _, status = line.split()
        ends.append([float(x), float(y), float(z)])
        visible.append(status == "blocked=0")

    def actual(p, q):
        dist = np.max(abs(ends-q), axis=1)
        i = dist.argmin()
        check(dist[i] < .01, "missing trace at "+str(q))
        return visible[i]

    reader.visible = actual
    v = reader.sample(xyz)
    return None if v is None else v[:27]


def replay(root, pilots):
    oracle = json.loads((root/"oracle.json").read_bytes())
    text = read(root, "routes")
    result = {}
    for name, expected in oracle.items():
        body = text.split("BEGIN_"+name)[1].split("END_"+name)[0]
        check("GridRefine ready" in body and "GridRefine ready" in body.split("Grid probe")[-1], name)
        blocks = body.split("GridStart ")[1:]
        check(len(blocks) == 2*len(expected), name+" incomplete")
        reader = traced_reader(pilots, name)
        values = []
        for block in blocks:
            rows = re.findall(r"GridSH \d (.*)", block)
            check(len(rows) in (0, 9), name+" incomplete SH")
            values.append(np.fromstring(" ".join(rows), sep=" ").tolist() if rows else None)
        check(values == values[::-1], name+" forward/reverse mismatch")
        for kind in ("control", "seam"):
            diffs, mismatch, count, matched = [], [], 0, []
            for (tag, xyz, ref), actual, block in zip(expected, values, blocks):
                if tag != kind:
                    continue
                count += 1
                traced = traced_sample(reader, block, xyz)
                check((actual is None) == (traced is None), name+" visibility support "+str(xyz))
                if actual is not None:
                    matched.append(np.max(abs(traced-actual))*1e-4)
                if (actual is None) != (ref is None):
                    mismatch.append(xyz)
                elif actual is not None:
                    diffs.append(np.max(abs(np.subtract(actual, ref)))*1e-4)
            check(matched and max(matched) < 1e-5, name+" SH mismatch with engine visibility")
            result[name+"_"+kind] = dict(points=count, common=len(diffs), supportMismatch=mismatch,
                                         sh=percentiles(diffs), tracedSH=percentiles(matched), above1em5=sum(float(d)>1e-5 for d in diffs))
        check(result[name+"_control"]["common"] > 0, name+" no control data")
    return result


def fallback(root):
    text = read(root, "bad")
    expected = dict(t3_hevil="missing", vjun2="grid.sh1 dependency", t3_rift="malformed", t3_stamp="malformed")
    for name, reason in expected.items():
        body = text.split("BEGIN_"+name)[1].split("END_"+name)[0]
        check("GridRefine "+reason in body and "nodes=0 bytes=0" in body and
              "status=accepted" in body and "RefineSelected" not in body, name+" fallback")


def profile(root, case):
    text = read(root, case)
    body = text.split("PERF_BEGIN")[1].split("PERF_END")[0]
    times = re.findall(r"GridCpu (\d+) ([\d.]+) (\d+)", body)
    gpu = [float(t) for t in re.findall(r"Main View \d+: ([\d.]+)ms", body)]
    check(len(gpu) >= 100, case+" missing GPU samples")
    check((0 < len(times) < 8192) == (case != "off"), case+" CPU samples")
    frames, refined, us = {}, [], []
    for frame, elapsed, active in times:
        us.append(float(elapsed))
        frames[frame] = frames.get(frame, 0)+float(elapsed)
        if active == "1":
            refined.append(float(elapsed))
    cloth = []
    for section in text.split("CLOTH_t3_hevil")[1:]:
        y = np.array([float(t) for t in re.findall(r"SceneMeter \d+ \d+ (\S+)", section.split("END_CLOTH")[0])])
        check(len(y) > 20, case+" missing HDR samples")
        cloth.append(dict(n=len(y), first=percentiles(y[:10]), last=percentiles(y[-10:]),
                          jumpEV=percentiles(abs(np.diff(np.log2(np.maximum(y, 1e-8)))))))
    check(len(cloth) == 2, "missing cloth zone")
    check(("RefineSelected 8" in text) == (case in ("fine", "edge", "area")), "unexpected mode "+case)
    return dict(meanUs=round(float(np.mean(us)), 4) if us else None, queries=len(times), frames=len(frames), active=len(refined), allUs=percentiles(us),
                refinedUs=percentiles(refined), frameUs=percentiles(list(frames.values())),
                gpuMs=percentiles(gpu), gpuFrames=len(gpu), cloth=cloth)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    result = replay(root, Path(sys.argv[2]))
    fallback(root)
    for case in ("off", "base", "fine"):
        result[case] = profile(root, case)
    check(result["fine"]["active"] >= 2*result["fine"]["frames"], "missing multi-model sampling")
    check(result["base"]["active"] == 0, "unexpected base refinement")
    (root/"results.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))
