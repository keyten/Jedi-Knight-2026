"""Build the full accent library separately from the 27F pilot."""
import csv
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .fog_families import LIB, RC, expand

DEST = Path("build/hoth3-atmos")


def read_table(name, key, expected):
    with (LIB / name).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    table = {item[key]: item for item in rows}
    if len(rows) != expected or len(table) != expected:
        raise ValueError(name)
    return table


def main():
    profiles = read_table("fog-families.csv", "asset", 65)
    manual = read_table("hoth3-fog-manual.csv", "id", 112)
    overrides = {}
    with ZipFile(RC) as pack:
        for lamp in json.loads(pack.read("maps/hoth3.lightscene.json"))["sources"]:
            key = lamp["id"]
            if key in manual:
                row = manual[key]
                if ([float(row[a]) for a in "xyz"] != lamp["emitter"]["center"]
                        or float(row["reachWorld"]) > lamp["rangeWorld"]):
                    raise ValueError(key)
                overrides["hoth3", key] = dict(row, asset=lamp["origin"].get("shader"))
        lamps = list(expand(pack, profiles, overrides))
        if len(overrides) != len(manual) or any(l["state"] == "pending" for l in lamps):
            raise ValueError("Unreviewed lamps")
        groups = {}
        for lamp in lamps:
            if lamp["state"] == "pilot":
                lamp["state"] = "manual"
            if lamp["weight"]:
                groups.setdefault(lamp["map"], []).append(
                    {k: lamp[k] for k in ("id", "weight", "reachWorld")})
        docs = {}
        for level, items in sorted(groups.items()):
            scene = pack.read(f"maps/{level}.lightscene.json")
            docs[f"lighting/accents/{level}.json"] = dict(
                version=1, map=level, sceneSha256=hashlib.sha256(scene).hexdigest(),
                accents=sorted(items, key=lambda i: i["id"]))
    DEST.mkdir(exist_ok=True, parents=True)
    with (DEST / "accents-v2.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=lamps[0])
        writer.writeheader()
        writer.writerows(lamps)
    name = DEST / "fog-accents-v2.pk3"
    with ZipFile(name, "w") as archive:
        for path, doc in docs.items():
            archive.writestr(ZipInfo(path), json.dumps(doc, indent=1, allow_nan=False),
                             compress_type=ZIP_DEFLATED)
    with ZipFile(name) as archive:
        if archive.testzip() or {p: json.loads(archive.read(p)) for p in archive.namelist()} != docs:
            raise ValueError(name)
    print(name, len(lamps), len(groups), sum(map(len, groups.values())))


if __name__ == "__main__":
    main()
