"""Export the portable offline 08C atlas and CSV review queues."""
import argparse
import json
from pathlib import Path
import zipfile

import numpy as np

from . import sh_review as sr
from .campaign_points import cpu, digest, write


def reduced(data):
    zones = []
    for z in data["zones"]:
        xyz = [round(float(x),2) for x in z["xyz"].split()]
        zones.append([z["zone"],sr.FLAGS.index(z["kind"]),z["priority"],z["count"],*xyz,
                      z["base"],z["fine"],z["ref"],z["old"],z["lm"],z["step"],z["directID"],
                      z["nearestID"],z["directDC"],z["fx"]])
    points = [z[4:6] for z in zones]+[v[:2] for v in data["plan"]]
    x,y = zip(*points)
    return dict(plan=data["plan"],box=[min(x),min(y),max(x),max(y)],zones=zones,
                cover=data["cover"],n=data["meta"]["rows"],step=data["meta"]["step"],
                ready=data["meta"]["state"]=="SH1")


def statistics(root, maps):
    """Common-support errors, kept separate from different-denominator estimates."""
    rows, campaign = [], []
    for m, overview in maps.items():
        dest = root/m
        data = sr.load_rows(dest)
        info = json.loads((root/"maps"/m/"lighting/grid.json").read_bytes())
        origin, step, dims = (np.array(info[k]) for k in ("origin","step","dimensions"))
        inside = ((data["points"] >= origin) & (data["points"] <= origin+step*(dims-1))).all(1)
        base, fine = (sr.ag.metrics(data["grid"][:,j])[:,:10] for j in range(2))
        ref = sr.ag.metrics(data["ref"])[:,:10]
        fail = ~np.isfinite(fine[:,0])
        base_error, fine_error = abs(base-ref),abs(fine-ref)
        both = np.isfinite(base[:,0]) & ~fail
        active = data["level"] > 0
        measure = np.column_stack([base_error[:,0],fine_error[:,0],base_error[:,1:4].max(1),
                                   fine_error[:,1:4].max(1),base_error[:,4:].max(1),fine_error[:,4:].max(1)])
        campaign.append((measure,both,active,fail,inside))
    for m,(a,both,active,fail,inside) in list(zip(maps,campaign))+[
            ("campaign",tuple(np.concatenate(v) for v in zip(*campaign)))]:
        row = dict(map=m, outside=int((fail & ~inside).sum()), insideFailed=int((fail & inside).sum()))
        for label,index in (("common",both),("active",both & active)):
            row[label] = int(index.sum())
            for j,key in enumerate(("baseDC","fineDC","baseRGB","fineRGB","baseN","fineN")):
                row.update({label+key+q:v for q,v in zip(("50","95","Max"),sr.quant(a[index,j]))})
        rows.append(row)
    return rows


def publish(root):
    all_maps, manifests, summaries, routes, zones, effects = {}, [], [], [], [], []
    for path in sorted(root.glob("*/review.json")):
        data = json.loads(path.read_bytes())
        meta = data["meta"]
        dest = path.parent
        repeat = json.loads((dest/"repeat.json").read_bytes())
        if (repeat["audit"] != digest(dest/"audit.json") or meta["csv"] != digest(dest/"positions.csv.gz")
                or meta["reportCode"] != digest(Path(sr.__file__))):
            raise ValueError("stale result "+dest.name)
        all_maps[dest.name] = reduced(data)
        manifests.append(dict(meta,repeatSeconds=repeat["seconds"], independentMax=max(repeat["errors"].values()),
                              chunks=repeat["audit"]))
        summaries.extend(data["summary"])
        routes.extend(data["routes"])
        zones.extend(data["zones"])
        effects.extend(data["fx"])
    if len(all_maps) != 34 or len(effects) != 357:
        raise ValueError((len(all_maps),len(effects)))
    out = root/"report"
    out.mkdir(exist_ok=True)
    zones.sort(key=lambda z:(z["priority"],-z["count"],-z["score"],z["map"],z["zone"]))
    artist = [z for z in zones if z["kind"] in ("design","source")]
    featured = [z for z in artist if str(z["zone"]) in all_maps[z["map"]]["cover"]]
    pairs = []
    for m in all_maps:
        a,b = [next(row for row in summaries if row["map"]==m and row["sample"]==k)
               for k in ("regular","shift")]
        pairs.append(dict(map=m,primary=a["n"],shifted=b["n"],
                          **{key:round(b[key]-a[key],7) if None not in (a[key],b[key]) else None
                             for key in ("supportRate","interpolationRate","sourceRate","designRate","fineDC95")}))
    files = []
    for key,rows in (("matched",statistics(root,all_maps)),("inputs",manifests),("maps",[r for r in summaries if r["sample"]=="all"]),
                     ("samples",summaries),("routes",routes),("zones",zones),("artist",artist),
                     ("shortlist",featured),("fx",effects),("shift",pairs)):
        path = out/(key+".csv")
        write(path,sr.csv_bytes(rows))
        files.append(path)
    template = Path(__file__).with_name("sh_atlas.html").read_bytes()
    html = template.replace(b"__CAMPAIGN__",cpu.encode(all_maps).replace(b"<",b"\\u003c"))
    write(out/"atlas.html",html)
    files.append(out/"atlas.html")
    write(out/"sha256.json",cpu.encode({f.name:digest(f) for f in files}))
    with zipfile.ZipFile(root/"review.zip","w",compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files+[out/"sha256.json"]:
            item = zipfile.ZipInfo(path.name)
            archive.writestr(item,path.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    print("probes",sum(v["n"] for v in all_maps.values()),"zones",len(zones),
          "artist",len(artist),"shortlist",len(featured),"routes",len(routes)//3,
          "archive",digest(root/"review.zip"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    publish(parser.parse_args().output)
