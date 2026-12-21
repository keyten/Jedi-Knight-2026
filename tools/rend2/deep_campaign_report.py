"""Check all release hashes, join SP receipts and separate old and new routes."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from projects.relighting.campaign_points import digest
from .interior_replay import read_logs,require,solid,dc


def validate(release,previous,play,output,update=None):
    require(Path("build").resolve() in output.resolve().parents,"output outside build")
    hashes=(release/"SHA256SUMS").read_text().splitlines()
    require(len(hashes)==380,"incomplete manifest")
    for line in hashes:
        sha,path=line.split("  ",1)
        require(digest(release/path)==sha,path)
    table=json.loads((release/"receipts/campaign.json").read_bytes())["maps"]
    old=read_logs(previous)
    now=read_logs(play)
    replace=read_logs(update) if update else {}
    now.update(replace)
    require(len(table)==34 and table.keys()==old.keys()==now.keys(),"incomplete campaign")
    rows=[]
    shared=[]
    for name,record in sorted(table.items()):
        root=update if name in replace else play
        row=json.loads((root/(name+".json")).read_bytes())
        require(row["sha256"]==record["occlusion"] and row["map"]==name,"geometry")
        require(len(now[name])==row["queries"] and row["controls"]==len(old[name]),"query count")
        # A/B/A return checks and identical control positions are enforced by interior_replay.
        n,m=len(old[name])//3,len(now[name])//3
        delta=[]
        for j in range(3):
            for i in range(n):
                a,b=old[name][j*n+i],now[name][j*m+i]
                require(solid(a)==solid(b) and a.splitlines()[0].split()[-3:]==b.splitlines()[0].split()[-3:],"changed control")
                if np.isfinite(dc(a)) and np.isfinite(dc(b)):
                    delta.append(abs(dc(a)-dc(b)))
        require(row["accepted"]==len(delta)+row["gained"]+row["additional"]-
                row["additionalSolid"]-row["additionalRejected"],"inconsistent coverage")
        for j in range(3):
            for b in now[name][j*m+n:(j+1)*m]:
                if not (solid(b) or np.isfinite(dc(b))):
                    print("unsupported",name,b.splitlines()[0])
        shared.extend(delta)
        row.update(shared=len(delta),maxChange=max(delta,default=0))
        rows.append(row)
    with output.open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for keys,data in (("queries accepted refined controls solid rejected gained lost additional additionalSolid additionalRejected retries shared",rows),
                      ("childCandidates childBlocks base extra native bytes shBytes bakeSeconds seconds",table.values())):
        print({k:round(sum(row[k] for row in data),3) for k in keys.split()})
    print("DC change",np.percentile(shared,[50,95,100]))
    print("manifest",digest(release/"SHA256SUMS"))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("release","previous","play","output"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--update",type=Path)
    validate(**vars(parser.parse_args()))
