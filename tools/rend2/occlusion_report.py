"""Check repeated coverage and all 27 printed SH and residual components."""
import argparse
import csv
from pathlib import Path
import re

from .rect_crowd_report import require


def probes(log,name):
    block = log.split("BEGIN_"+name+"\n",1)[1].split("END_"+name+"\n",1)[0]
    return block.split("START_PROBES")[1].split("STOP_PROBES")[0].split("GridStart ")[1:]


def signature(row):
    return re.findall(r"(?:GridSum|GridSH|GridResidualSH|RefineSelected|RefineRay|GridRay) [^\n]+",row)


def solid(row):
    rays = re.findall("GridRay [^\n]+",row)
    return bool(rays) and all(x.split()[7]=="1" or x.split()[8]=="1" for x in rays)


def check(rows):
    n = len(rows)//3
    require(n and len(rows)==3*n,"incomplete route")
    for a,b in zip(rows[:n],rows[2*n:]):
        require(signature(a)==signature(b),"visibility, support or SH changed on replay")
    skipped = [row for row in rows if "GridSH 0 " not in row]
    return len(skipped),sum(map(solid,skipped))


def compare_actors(folder):
    from .rect_crowd import NAME, POINTS
    from .grid_runtime_check import read
    reference = None
    for case in ("cold1","c1","c2","cold2"):
        log = read(folder,case)
        queries = probes(log,NAME)
        require(len(queries)==547,"missing control probe")
        values = [signature(row) for row in queries]
        for section in log.split("TRACE_BEGIN")[1:]:
            frames = {}
            for row in section.split("TRACE_END")[0].split("GridStart ")[1:]:
                frame,_,_,*xyz = row.splitlines()[0].split()
                position = tuple(map(float,xyz))
                if position in POINTS:
                    frames.setdefault(frame,{})[position] = signature(row)
            require(len(frames)==3 and all(len(f)==24 for f in frames.values()),"missing actor")
            values.extend(frames.values())
        require(len(values)==553,"incomplete trace")
        if reference is None:
            reference = values
        require(values==reference,"renderer replay differs from baseline")
    print("matched control and actor traces")


def run(root,output):
    with (root/"campaign.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    require(len(rows)==len(set(row["map"] for row in rows))==34,"incomplete campaign")
    logs = [path.read_text(encoding="utf8") for path in sorted(root.glob("oc*.log"))]
    for row in rows:
        name = row["map"]
        log, = [log for log in logs if "BEGIN_"+name+"\n" in log]
        records = probes(log,name)
        skipped,blocked = check(records)
        require(len(records)==int(row["queries"])==int(row["accepted"])+skipped,name)
        row.update(startSolid=blocked,otherRejected=skipped-blocked)
    with output.open("x",newline="") as stream:
        writer = csv.DictWriter(stream,fieldnames=rows[0],lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for k in ("queries","accepted","refined","startSolid","otherRejected"):
        print(k,sum(int(r[k]) for r in rows))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--crowd",type=Path)
    args = parser.parse_args()
    if args.crowd:
        compare_actors(args.crowd)
    run(args.root,args.output)
