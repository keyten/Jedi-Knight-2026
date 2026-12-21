"""Summarize and check the hidden SP replay of the SH8 style audit."""

import argparse
import json
from collections import Counter, defaultdict
import re
from pathlib import Path
from statistics import mean, median
from struct import unpack_from

from projects.relighting.sh8_styles import MAPS, require, write_json
from .sh8_styles_sp import RECEIVERS


PROBE = re.compile(r"Grid probe \(([^)]*)\).*?L2=(\S+).*?support=(\S+).*?status=(\S+)")
LEGACY = re.compile(r"GridLegacy ([ \d.e+-]+)")
FIT = re.compile(r"GridPlayerFit (\d+) (\d+) (\S+)")


def section(log, start, end):
    require(start in log and end in log, f"missing log markers {start}, {end}")
    return log.split(start, 1)[1].split(end, 1)[0]


def probes(log):
    matches = list(PROBE.finditer(log))
    rows = []
    for match in matches:
        start = log.rfind("GridLegacy ", 0, match.start())
        details = log[start:match.start()]
        rays = [line.split() for line in re.findall(r"GridRay ([^\r\n]+)", details)]
        rows.append(dict(xyz=list(map(float, match[1].split())), dc=float(match[2]),
                         support=float(match[3]), status=match[4],
                         fit=list(map(float, FIT.search(details).groups())),
                         blocked=[list(map(float, ray[1:4])) for ray in rays
                                  if float(ray[5]) < 1 or int(ray[6]) or int(ray[7])]))
    return rows


def cpu_time(log):
    frames = defaultdict(float)
    for frame, us in re.findall(r"GridCpu (\d+) ([\d.]+)", log):
        frames[int(frame)] += float(us)
    return dict(frames=len(frames), medianUs=median(frames.values()) if frames else None)


def meter(log, limit=None):
    values = [float(v) for v in re.findall(r"SceneMeter \d+ \d+ (\S+)", log)]
    if limit is not None:
        values = values[:limit]
    return dict(frames=len(values), median=median(values) if values else None, zero=values.count(0))


def report(work, case):
    name = "sp-stock" if case == "stock" else case
    folder = work/(name + "-receivers")
    if not folder.exists():
        folder = work/name
    log = (folder/"home/base/qconsole.log").read_text(errors="replace")
    result = {}
    items = json.loads((work/"probes.json").read_bytes())
    for name in MAPS:
        text = section(log, "BEGIN_"+name, "END_"+name)
        startup = log.split("BEGIN_"+name, 1)[0].rsplit("Server Initialization", 1)[-1]
        require(("ObjectDirect split loaded" in startup) == (case == "od2"), (case, name, "OD02"))
        require(("GridRefine ready" in startup) == (case in ("sh", "od2")),
                (case, name, "SH1"))
        profile = [section(text, f"PROFILE_{i}_BEGIN", f"PROFILE_{i}_END") for i in (0, 1)]
        meters = [section(text, f"METER_{i}_BEGIN", f"METER_{i}_END") for i in (0, 1)]
        curve = section(text, "CURVE_BEGIN", "CURVE_END")
        curves = [list(map(float, s.split())) for s in LEGACY.findall(curve)]
        require(len(curves) == (24 if name.startswith("kor") else 3), (case, name, len(curves)))
        row = dict(cpu=list(map(cpu_time, profile)), meter=list(map(meter, meters)),
                   legacyCurve=curves, legacyUnique=len({tuple(x) for x in curves}))
        if case == "stock":
            result[name] = row
            continue
        before, after = [probes(section(text, f"FIELD_{i}_BEGIN", f"FIELD_{i}_END")) for i in (0,1)]
        expected = [(list(map(float, k.split(","))), trace)
                    for k,(live, trace) in items[name]["points"].items() if not live]
        require(len(before) == len(after) == len(expected), (case, name, "paired field length"))
        require(all(a["xyz"] == b["xyz"] and a["status"] == "style"
                    for a,b in zip(before, after)), (case, name, "field pairing"))
        controls = [probes(section(text, f"PROBES_{i}_BEGIN", f"FIELD_{i}_BEGIN")) for i in (0,1)]
        first_live = int(name == "kor1")
        require(all(c[first_live]["status"] == "style" for c in controls), (case, name, "live style"))
        require(all(x["dc"] >= .001 for x in after if x["status"] == "accepted"),
                (case, name, "black accepted field"))
        for sample, (position, trace) in zip(after, expected):
            require(all(abs(x-y) <= max(1e-5, abs(y)*5.1e-6) for x,y in zip(sample["xyz"], position)),
                    (case, name, sample["xyz"], position))
            sample["xyz"] = position
            sample["trace"] = trace
        accepted = [x for x in after if x["status"] == "accepted"]
        row.update(field=dict(Counter(x["status"] for x in after)), fieldNodes=after, controls=controls,
                   acceptedTraceZero=sum(x["trace"] == 0 for x in accepted),
                   acceptedFits=sum(not x["fit"][0] for x in accepted),
                   acceptedMAE=mean(abs(x["trace"]-x["dc"]) for x in accepted) if accepted else None)
        result[name] = row
    return result


def frame_pixels(path):
    """Measure the same 7x7 patch as SceneMeter after the final backbuffer mapping."""
    if not path.is_file():
        return None
    raw = path.read_bytes()
    width, height, bits, flags = unpack_from("<HHBB", raw, 12)
    require(raw[2] == 2 and bits == 24 and not flags & 16, (path, "TGA layout"))
    y = height*35//100
    if flags & 32:
        y = height-1-y
    offset = 18 + raw[0]
    pixels = []
    for row in range(y-3, y+4):
        for col in range(width//2-3, width//2+4):
            idx = offset + (row*width+col)*3
            pixels.append(raw[idx:idx+3])
    return dict(mean=mean(sum(rgb)/3 for rgb in pixels), black=sum(not any(rgb) for rgb in pixels))


def receiver_report(work, case):
    folder = ("sp-stock" if case == "stock" else case) + "-receivers"
    log = (work/folder/"home/base/qconsole.log").read_text(errors="replace")
    result = {}
    for name, targets in RECEIVERS.items():
        text = section(log, "BEGIN_"+name, "END_"+name)
        rows = []
        for i, position in enumerate(targets):
            modes = []
            for opt in (0, 1):
                payload = section(text, f"RECEIVER_{i}_{opt}_BEGIN", f"RECEIVER_{i}_{opt}_END")
                configuration = [meter(section(payload, f"DYNAMIC_{i}_{opt}_{dynamic}_BEGIN",
                                               f"DYNAMIC_{i}_{opt}_{dynamic}_END")) for dynamic in (0, 1)]
                actor = re.findall(r"GridStart \d+ [0-9a-fA-Fx]+ \d+ ([^\r\n]+)", payload)
                frames = [frame_pixels(work/folder/"home/base/screenshots"/
                                       f"{name}_r{i}_{opt}_{dynamic}.tga") for dynamic in (0,1)]
                motion = []
                if "MOTION_BEGIN" in payload:
                    moves = section(payload, "MOTION_BEGIN", "MOTION_END")
                    motion = [meter(chunk, limit=5) for chunk in re.split(r"MOTION_STEP_\d+", moves)[1:]]
                vals = probes(payload)
                branch = re.findall(r"GridEnd \d+ (\d+ \d+ \d+ \S+ \S+ \S+ \d+)", payload)
                modes.append(dict(meter=configuration, pixels=frames, motion=motion, actors=actor[:40], branches=branch[:40],
                                  spot=vals[0] if vals else None, paths=vals[1:]))
            rows.append(dict(position=position, modes=modes))
        result[name] = rows
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--cases", nargs="+", default=("sh", "od2", "base", "stock"))
    parser.add_argument("--receivers", action="store_true")
    args = parser.parse_args()
    if args.receivers:
        write_json(args.work/"receivers.json", {case: receiver_report(args.work, case) for case in args.cases})
        return
    results = {case: report(args.work, case) for case in args.cases}
    if "sh" in results and "od2" in results:
        for n in MAPS:
            a,b = [results[c][n] for c in ("sh", "od2")]
            require(a["fieldNodes"] == b["fieldNodes"] and a["controls"] == b["controls"],
                    (n, "OD02 changed full SH or support"))
    write_json(args.work/"runtime.json", results)
    for case, maps in results.items():
        for n, row in maps.items():
            print(case, n, row.get("field", {}), "legacy phases", row["legacyUnique"],
                  "CPU", row["cpu"], "meter", row["meter"])


if __name__ == "__main__":
    main()
