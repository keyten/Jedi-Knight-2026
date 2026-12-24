"""Write the 27F test sidecars without modifying game assets or scenes."""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .fog_families import OUT, RC, main as expand


def main(rc_path=RC, out=OUT):
    expand(rc_path, out)
    groups = defaultdict(list)
    with (out / "accents.csv").open(encoding="utf8", newline="") as f:
        for lamp in csv.DictReader(f):
            if float(lamp["weight"]) and lamp["state"] in {"pilot", "family"}:
                groups[lamp["map"]].append(dict(id=lamp["id"], weight=float(lamp["weight"]),
                                                reachWorld=float(lamp["reachWorld"])))
    name = out / "fog-accents-test.pk3"
    with TemporaryDirectory(dir=out) as directory:
        temp_pack = Path(directory) / name.name
        with ZipFile(rc_path) as rc, ZipFile(temp_pack, "w") as archive:
            for level, items in sorted(groups.items()):
                scene = rc.read(f"maps/{level}.lightscene.json")
                doc = dict(version=1, map=level, sceneSha256=hashlib.sha256(scene).hexdigest(),
                           accents=sorted(items, key=lambda i: i["id"]))
                archive.writestr(ZipInfo(f"lighting/accents/{level}.json"),
                                 json.dumps(doc, indent=1, allow_nan=False), compress_type=ZIP_DEFLATED)
        with ZipFile(temp_pack) as z:
            if z.testzip() or len(z.namelist()) != len(groups):
                raise ValueError("Invalid test archive")
            for path in z.namelist():
                d = json.loads(z.read(path))
                if d["accents"] != sorted(groups[d["map"]], key=lambda i: i["id"]):
                    raise ValueError(path)
        temp_pack.replace(name)
    print(name, len(groups), sum(map(len, groups.values())), hashlib.sha256(name.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rc", type=Path, default=RC)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    main(args.rc, args.out)
