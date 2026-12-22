"""Collect paired technical traces, artistic observations, and screenshots from SP runs."""
import argparse
import csv
from pathlib import Path
import re
import statistics

from PIL import Image, ImageDraw


def fields(line):
    return dict(word.split("=", 1) for word in line.split() if "=" in word)


def read(run):
    text = (run/"home/base/qconsole.log").read_text(errors="replace")
    blocks = {}
    for m in re.finditer(r"GRID24_(\w+)_BEGIN\s*\n(.*?)GRID24_\1_END", text, re.S):
        label, chunk = m.groups()
        chunks = re.split(r"GridStart (\d+) ([\da-fA-F]+) (\d+) ([-\d.e+]+) ([-\d.e+]+) ([-\d.e+]+)\s*", chunk)
        queries = []
        for i in range(1, len(chunks), 7):
            frame, actor, _, x, y, z, result = chunks[i:i+7]
            decision = re.search(r"GridResult (\S+) (.*)", result)
            if decision is None:
                continue
            audit = re.search(r"GridAudit (.*)", result)
            bsp = re.search(r"GridLegacy ([-\d.e+ ]+)\n", result)
            queries.append(dict(actor=actor, frame=int(frame), xyz=(float(x), float(y), float(z)),
                                status=decision[1], **fields(decision[2]),
                                **({f"audit_{k}":v for k,v in fields(audit[1]).items()} if audit else {}),
                                **({"bspBytes": bsp[1]} if bsp else {})))
        if label == "PERF":
            last_hero = blocks.get("kor2_turn", (None, None))[1]
            rows = re.findall(r"GridActor \d+ ([\d.]+) \d+ ([\da-fA-F]+)", chunk)
            stats = []
            for receiver, values in (
                ("all", [float(v) for v, _ in rows]),
                ("hero", [float(v) for v, a in rows if last_hero and a == last_hero["actor"]]),
            ):
                if len(values) >= 2:
                    stats.append(dict(receiver=receiver, count=len(values), median=statistics.median(values),
                                      p95=statistics.quantiles(values, n=20, method="inclusive")[18]))
            blocks[label] = stats
        elif queries:
            coordinate = next((q for q in queries if int(q["actor"], 16) == 0), None)
            if coordinate:
                model = min((q for q in queries if int(q["actor"], 16)),
                            key=lambda q: sum((a-b)**2 for a,b in zip(q["xyz"],coordinate["xyz"])), default=None)
                bsp = re.search(r"GridLegacy ([-\d.e+ ]+)\n", chunk)
                if bsp:
                    coordinate["bspBytes"] = bsp[1]
            else:
                model = next((q for q in queries if q["xyz"][:2] == (3240., 3032.)), None)
            blocks[label] = (coordinate, model)
    return blocks


def report(out, runs, dark, bright, delta, jump):
    out.mkdir(parents=True, exist_ok=True)
    labels = {}
    traces, flags, performance = [], [], []
    for run in runs:
        data = read(run)
        previous = {}
        for label, sample in data.items():
            if label == "PERF":
                performance.extend(dict(run=run.name, **row) for row in sample)
                continue
            labels.setdefault(label, []).append(run)
            for receiver, row in zip(("coordinate", "hero"), sample):
                if row is None:
                    continue
                traces.append(dict(run=run.name, label=label, receiver=receiver,
                                   **{k:v for k,v in row.items() if k != "actor"}))
                dc = float(row["dc"])
                bsp = float(row.get("audit_legacy", -1))
                if label.startswith("kor2_route_"):
                    earlier = previous.get(receiver)
                    if earlier and earlier["path"] != row["path"]:
                        flags.append((run.name, label, receiver, "changed lighting path", row["path"]))
                    if earlier and dc >= 0 and earlier["dc"] >= 0 and abs(dc-earlier["dc"]) >= jump:
                        flags.append((run.name, label, receiver, "SH change along route", dc-earlier["dc"]))
                    previous[receiver] = dict(dc=dc, path=row["path"])
                if row["status"] != "accepted":
                    continue
                for condition, name, value in (
                    (0 <= dc < dark, "dark", dc), (dc > bright, "bright", dc),
                    (bsp >= 0 and abs(dc-bsp) >= delta, "different from BSP", dc-bsp),
                ):
                    if condition:
                        flags.append((run.name, label, receiver, name, value))
    for name, rows in (("trace", traces), ("performance", performance)):
        if rows:
            columns = list(dict.fromkeys(k for row in rows for k in row))
            with (out/f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, columns)
                writer.writeheader()
                writer.writerows(rows)
    with (out/"artistic.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(("run", "label", "receiver", "reviewFlag", "linearValue"))
        writer.writerows(flags)
    for label, sources in labels.items():
        panels = []
        for run in sources:
            path = run/"home/base/screenshots"/f"{label}.tga"
            if path.is_file():
                panels.append((run.name, Image.open(path).convert("RGB")))
        if not panels:
            continue
        width, height = panels[0][1].size
        framed = Image.new("RGB", (width*len(panels), height+24), "#151515")
        draw = ImageDraw.Draw(framed)
        for i, (name, panel) in enumerate(panels):
            framed.paste(panel, (i*width, 24))
            draw.text((i*width+8, 6), name, fill="white")
        framed.save(out/f"{label}.jpg", quality=94)


def check_hall(run):
    data = read(run)
    before, hero_before = data["hall_before"]
    after, hero_after = data["hall_after"]
    for row in (before, after):
        if row["status"] != "live-style":
            raise ValueError(f"{run.name}: Hall_Firelight lost its live style")
    for row in (hero_before, hero_after):
        if row is None or row["path"] != "bsp-live-style" or row["xyz"] != before["xyz"]:
            raise ValueError(f"{run.name}: Hall_Firelight hero did not use live BSP light")
    a, b = [tuple(map(float, r["bspBytes"].split())) for r in (before, after)]
    if not all(x-y > 10 for x,y in zip(a,b)):
        raise ValueError(f"{run.name}: the stock Hall_Firelight trigger did not dim the hall: {a} -> {b}")
    print(f"{run.name}: Hall_Firelight {a} -> {b}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--dark", type=float, default=.001)
    parser.add_argument("--bright", type=float, default=.5)
    parser.add_argument("--delta", type=float, default=.05)
    parser.add_argument("--jump", type=float, default=.01)
    parser.add_argument("--check-hall", type=Path, help="SP run with the authoritative policy enabled")
    args = parser.parse_args()
    report(args.out, args.runs, args.dark, args.bright, args.delta, args.jump)
    if args.check_hall:
        check_hall(args.check_hall)


if __name__ == "__main__":
    main()
