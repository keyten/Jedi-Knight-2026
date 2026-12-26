"""Compare two receiver campaigns at matched positions and inspect t2_dpred HDR."""
import argparse
import csv
import gzip
import hashlib
from pathlib import Path
import re

import numpy as np
from PIL import Image

from projects.relighting.motion_repair import peaks


def compare(old, new):
    rows = []
    with (new/"regression.csv").open() as stream:
        for record in csv.DictReader(stream):
            name = record["map"]
            data = np.load(new/(name+".npz"))
            previous = np.load(old/(name+".npz"))
            for k in ("p","target","labels"):
                np.testing.assert_array_equal(data[k],previous[k])
            a = np.load(old/(name+".sp.npz"))
            b = np.load(new/(name+".sp.npz"))
            valid = np.isfinite(a["after"]) & np.isfinite(b["after"])
            n = int(data["route"])
            row = dict(map=name,common=int(valid.sum()),
                       gained=int((~np.isfinite(a["after"]) & np.isfinite(b["after"])).sum()),
                       lost=int((np.isfinite(a["after"]) & ~np.isfinite(b["after"])).sum()))
            flags = []
            for key,v in (("base",b["before"]),("previous",a["after"]),("current",b["after"])):
                e = np.where(valid,v-data["target"],np.nan)
                row[key+"MAE"] = np.nanmean(abs(e))
                flags.append(peaks(data["labels"],e[:n]))
                row[key+"Peaks"] = int(flags[-1].sum())
            row["newVsPrevious"] = int((flags[2] & ~flags[1]).sum())
            row["newVsBase"] = int((flags[2] & ~flags[0]).sum())
            row["frames"] = len(b["receiverUs"])
            for k in ("receiverUs50","receiverUs95","cpuUs50","gpuMs50"):
                row[k] = record[k]
            rows.append(row)
    with (new/"comparison.csv").open("w",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=rows[0],lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def capture(root,j):
    with (root/f"exposure-{j+1:06d}.pfm").open("rb") as f:
        if f.readline()!=b"PF\n" or f.readline()!=b"416 234\n" or float(f.readline())!=-1.:
            raise ValueError("Expected little-endian 416x234 RGB PFM")
        hdr = np.fromfile(f,"<f4").reshape(234,416,3)[::-1]
    if not np.isfinite(hdr).all():
        raise ValueError("Invalid HDR samples")
    return hdr,*(np.asarray(Image.open(root/f"{name}_{j:02d}.png")) for name in ("filmic","t2_dpred"))


def exposure(control,new):
    # Fixed interior of the upper head, excluding the silhouette and bright wall.
    region = np.s_[32:54,202:231]
    rows = []
    for j in range(16):
        row = dict(frame=j)
        for label,root in (("old",control),("new",new)):
            hdr,filmic,rolloff = capture(root,j)
            row[label+"Y"] = np.mean(hdr[region]@[.2126,.7152,.0722])
            for key,frame in (("Filmic",filmic),("Rolloff",rolloff)):
                rgb = frame[region]
                row[label+key+"White"] = np.mean(rgb.min(axis=2)>=250)
                row[label+key+"Clip"] = np.mean(rgb==255)
        rows.append(row)
    with (new/"exposure.csv").open("w",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=rows[0],lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def benchmark(folders,output):
    """ABBA timings with identical scene, lighting rule and camera commands."""
    rows = []
    reference = None
    samples = {"control":[],"optimized":[]}
    for root,mode in zip(folders,("control","optimized","optimized","control")):
        with np.load(root/"t2_dpred.sp.npz") as sp:
            times = sp["receiverUs"]
            row = dict(run=root.name,mode=mode,frames=len(times),meanUs=times.mean(),
                       p50Us=np.median(times),p95Us=np.percentile(times,95),
                       grid50Us=np.median(sp["cpuUs"]))
            samples[mode].append(times)
            values = {k:sp[k] for k in ("before","after","level","active")}
        with gzip.open(root/"t2_dpred.log.gz","rt",encoding="utf8") as stream:
            log = stream.read()
        coeffs = re.findall(r"Grid(?:Residual)?SH \d+ .*",log.split("STOP_PROBES")[0])
        if not coeffs:
            raise ValueError("No SH trace")
        row["sh"] = hashlib.sha256("\n".join(coeffs).encode()).hexdigest()
        for key,pattern in (("hdr","exposure-*.pfm"),("regular","filmic_*.png"),("rolloff","t2_dpred_*.png")):
            files = sorted(root.glob(pattern))
            if len(files)!=16:
                raise ValueError(f"Incomplete {pattern} in {root}")
            digest = hashlib.sha256()
            for path in files:
                digest.update(path.read_bytes())
            row[key] = digest.hexdigest()
        if reference is None:
            reference = values
        for key in values:
            np.testing.assert_array_equal(reference[key],values[key])
        if rows and any(row[key]!=rows[0][key] for key in ("sh","hdr","regular","rolloff")):
            raise ValueError(f"Lighting changed in {root}")
        rows.append(row)
    with (output/"benchmark.csv").open("w",newline="") as stream:
        writer = csv.DictWriter(stream,fieldnames=rows[0],lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for mode,arrays in samples.items():
        print(mode,"p50/p95 us",np.percentile(np.concatenate(arrays),[50,95]))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("old","new","control"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--abba",type=Path,nargs=4,help="four t2_dpred runs in control, optimized, optimized, control order")
    args = parser.parse_args()
    compare(args.old,args.new)
    exposure(args.control,args.new)
    if args.abba:
        benchmark(args.abba,args.new)
