"""Audit the original positions separately from collision-free replacements."""
import argparse
import csv
import json
from pathlib import Path
import re
from zipfile import ZipFile

from .coverage_routes import candidates, choose
from .occlusion_campaign import points
from .occlusion_report import check, probes, solid, require


def read_logs(root):
    routes = {}
    for path in sorted(root.glob("oc*.log")):
        log = path.read_text(encoding="utf8")
        for m in re.findall(r"BEGIN_(\w+)\n",log):
            require(m not in routes,"duplicate map "+m)
            routes[m] = probes(log,m)
    return routes


def result(row):
    level = re.search(r"RefineSelected (\S+)",row)
    weight = re.search(r"GridSum (\S+)",row)
    return (level[1] if level else "",weight[1] if weight else "")


def report(previous,current,base,rift,output,local=None,maps=None):
    old,now = read_logs(previous),read_logs(current)
    require(len(old)==34 and old.keys()==now.keys(),"incomplete replay")
    expanded = read_logs(local) if local else {}
    require(expanded.keys()<=now.keys() and (not local or expanded),"invalid local run")
    now.update(expanded)
    changes,stats = [],[]
    for name in sorted(now):
        ref,rows = old[name],now[name]
        count,n = len(ref)//3,len(rows)//3
        with ZipFile(rift if name=="t3_rift" else base) as source:
            layer = json.loads(source.read("maps/"+name+"/lighting/grid.sh1"))
        neighbors = 26 if name in expanded else 8
        p = candidates(layer,points(layer),neighbors)
        meta = json.loads(((local if name in expanded else current)/(name+".json")).read_bytes())
        skipped,blocked = check(rows)
        require(len(rows)==meta["queries"]==meta["accepted"]+skipped,name)
        meta.update(startSolid=blocked,otherRejected=skipped-blocked,neighbors=neighbors)
        stats.append(meta)
        selected = choose(p,rows,count)
        for i,original in enumerate(ref):
            block,slot = divmod(i,count)
            j = n*block+slot
            k = n*block+selected[slot]
            require(original.splitlines()[0].split()[-3:]==rows[j].splitlines()[0].split()[-3:],
                    "changed control position "+name)
            require(solid(original)==solid(rows[j]),"different collision "+name)
            if "GridSH 0 " in original:
                require("GridSH 0 " in rows[j],"lost support "+name)
                continue
            require("GridSH 0 " in rows[k] and not solid(rows[k]),"unsupported route "+name)
            category = "solid" if solid(original) else "support"
            changes.append([name,i,category,*p[j],*result(original),*result(rows[j]),*p[k],*result(rows[k])])
    with output.open("x",newline="") as stream:
        writer = csv.writer(stream,lineterminator="\n")
        writer.writerow("map index reason x y z oldStep oldWeight currentStep currentWeight liveX liveY liveZ liveStep liveWeight".split())
        writer.writerows(changes)
    if maps:
        with maps.open("x",newline="") as stream:
            writer = csv.DictWriter(stream,fieldnames=stats[0],lineterminator="\n")
            writer.writeheader()
            writer.writerows(stats)
    for key in ("queries","accepted","refined","startSolid","otherRejected","liveAccepted","liveRefined"):
        print(key,sum(r[key] for r in stats))
    print("maxMove",max(r["maxMove"] for r in stats))
    print(len(changes),"original rejections checked")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("previous","current","base","rift","output"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--local",type=Path)
    parser.add_argument("--maps",type=Path)
    report(**vars(parser.parse_args()))
