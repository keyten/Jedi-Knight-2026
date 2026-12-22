"""Verify and export a complete motion-corrected rooms5 campaign."""
import argparse
import csv
import json
from pathlib import Path
import zipfile

import numpy as np

from .campaign_points import ag, bg, cpu, digest, write
from .motion_repair import peaks


def inspect(folder, name, manifest, files):
    dest = folder/name
    grid = folder/"maps"/name/"lighting"
    base = json.loads((dest/"full-base.json").read_bytes())
    record = json.loads((dest/"full.json").read_bytes())
    cpu.require(record["scope"] == "full-motion" and record["map"] == name
                and base["identity"]["scope"] == "full-v2"
                and record["source"] == digest(dest/"full-base.json")
                and base["inputs"]["bsp"] == bg.sha(bg.bsp.read_member(files, "maps/"+name+".bsp"))
                and base["inputs"]["scene"] == manifest[name]["sha256"]
                == digest(folder/"maps"/(name+".lightscene.json")))
    for ext in ("json", "bin", "pos", "rho"):
        cpu.require(base["files"][ext] == digest(grid/("grid."+ext)))
    cpu.require(record["layer"] == digest(grid/"grid.sh1"))
    data = json.loads((grid/"grid.sh1").read_bytes())
    ag.verify_alpha(grid,base,data)
    checksum = data.pop("sha256")
    cpu.require(checksum == cpu.sha(cpu.encode(data)) and data["inputs"] == base["inputs"]
                and cpu.sha(cpu.encode(data["settings"])) == record["settings"]
                and data["settings"]["motion"]["audit"] == record["audit"]
                and data["settings"]["motion"]["previous"] == record["previous"])
    probes = np.load(dest/"probes.npz")
    final = np.load(dest/"result.npz")["final"]
    error = final[:, 0]-probes["truth"][:, 0]
    baseline = probes["base"][:, 0]-probes["truth"][:, 0]
    cpu.require(not peaks(probes["labels"], error).any()
                and not (abs(error) > abs(baseline)+1e-6).any()
                and not (np.isfinite(probes["new"][:, 0]) & ~np.isfinite(error)).any())
    return dict(map=name, **record["motion"], **record["stats"][-1], **record["native"],
                seconds=round(record["seconds"], 2), holdout=record["holdout"],
                previous=record["previous"], layer=record["layer"])


def main(folder, root):
    files = bg.bsp.archive_view()
    manifest = ag.verify(root, files)
    cpu.require(len(manifest) == 34)
    records = [inspect(folder, name, manifest, files) for name in sorted(manifest)]
    with (folder/"motion.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, sorted(set().union(*(r.keys() for r in records))))
        writer.writeheader()
        writer.writerows(records)
    print({k:sum(r[k] for r in records) for k in
           ("n", "oldPeaks", "oldWorse", "peaks", "worse", "better", "checked", "selected",
            "seconds", "nodes", "bytes", "sunCells", "holdout")}, flush=True)
    print("maxSH", max(r["maxSH"] for r in records))
    hold = np.vstack([np.load(folder/name/"hold.npz")["errors"] for name in sorted(manifest)])
    stats = np.stack((hold[:, :, 0], hold[:, :, 1:4].max(2), hold[:, :, 4:].max(2)), axis=2)
    print("holdout", stats.mean(0), np.percentile(stats, [50, 95, 100], axis=0), flush=True)
    receipt = dict(scope="full-motion", manifest=digest(root/"manifest.json"),
                   maps={name:digest(folder/name/"full.json") for name in sorted(manifest)})
    write(folder/"campaign.json", cpu.encode(receipt))
    target = folder/"rooms5-motion.zip"
    if target.exists():
        raise FileExistsError(target)
    alpha_count = 0
    temp = target.with_suffix(".partial")
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
        for name in sorted(manifest):
            scene = "maps/"+name+".lightscene.json"
            archive.write(folder/scene, scene)
            for ext in ("bin", "pos", "rho", "json", "sh1"):
                rel = "maps/"+name+"/lighting/grid."+ext
                archive.write(folder/rel, rel)
            proof = "maps/"+name+"/lighting/grid.alpha.json"
            if (folder/proof).is_file():
                archive.write(folder/proof, proof)
                alpha_count += 1
            for file in ("full.json", "full-base.json"):
                archive.write(folder/name/file, "receipts/"+name+"/"+file)
        archive.write(root/"manifest.json", "manifest.json")
        archive.write(folder/"campaign.json", "receipts/campaign.json")
    with zipfile.ZipFile(temp) as archive:
        cpu.require(len(archive.namelist()) == 274+alpha_count and archive.testzip() is None)
    temp.replace(target)
    print(target, target.stat().st_size, digest(target))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    cpu.require(Path("build").resolve() in args.folder.resolve().parents
                and not args.folder.resolve().is_relative_to(args.root.resolve()))
    main(args.folder, args.root)
