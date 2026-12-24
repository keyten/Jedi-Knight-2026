"""Expand proposed fog accents for offline review. No engine files are written."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

LIB = Path(__file__).with_name("lightscene")
RC = Path("build/lighting-rc/improv_20_lightscene.pk3")
OUT = Path("build/fog-families")


def expand(pack, profiles, overrides):
    seen, used, matched = set(), set(), set()
    for path in sorted(pack.namelist()):
        if not path.endswith(".lightscene.json"):
            continue
        scene = json.loads(pack.read(path))
        for lamp in scene["sources"]:
            scale = lamp.get("fogScale", 1)
            if not lamp["channels"]["fog"] or scale <= 0:
                continue
            key = scene["map"], lamp["id"]
            if key in seen:
                raise ValueError(key)
            seen.add(key)
            origin = lamp["origin"]
            family = origin.get(origin["kind"]) if origin["kind"] in ("model", "shader") else None
            shape = lamp["emitter"]["kind"]
            if key in overrides:
                row = overrides[key]
                if origin.get("shader") != row["asset"] or origin["kind"] != "manual":
                    raise ValueError(key)
                matched.add(key)
                state = "pilot"
            elif family:
                row = profiles[family]
                used.add(family)
                state = "family"
            else:
                row = {}
                state = "pending"
            weight = float(row.get("weight", 0))
            reach = min(float(row.get("reachWorld", 0)), lamp["rangeWorld"])
            if not (0 <= weight <= 1 and reach >= 0 and bool(weight) == bool(reach)):
                raise ValueError(key)
            yield dict(map=key[0], id=key[1], shape=shape, state=state,
                       asset=row.get("asset", ""), weight=weight, reachWorld=reach,
                       fogScale=scale, combinedWeight=round(scale * weight, 7),
                       reviewLegacyCone=row.get("reviewLegacyCone", 0))
    if used != set(profiles) or matched != set(overrides):
        raise ValueError("RC no longer matches fog family inventory")


def main(rc=RC, out=OUT):
    with (LIB / "fog-families.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    profiles = {r["asset"]: r for r in rows}
    if len(profiles) != len(rows) or len(rows) != 65:
        raise ValueError("Expected 65 unique families")
    # These two manual placements are visible in the gallery. No blanket alias by shader.
    overrides = {
        ("hoth3", "bay-ltc-39dc9f4d4f901784"):
            dict(asset="textures/hoth/lights_tube", weight=.24, reachWorld=115),
        ("hoth3", "recess-ltc-1e472b5bc3cc9e51"):
            dict(asset="textures/hoth/light_01b", weight=.18, reachWorld=68),
    }
    with ZipFile(rc) as pack:
        lamps = list(expand(pack, profiles, overrides))
    out.mkdir(exist_ok=True, parents=True)
    with (out / "accents.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=lamps[0])
        writer.writeheader()
        writer.writerows(lamps)
    with rc.open("rb") as f:
        digest = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    print(digest.hexdigest(), Counter((l["state"], bool(l["weight"])) for l in lamps))


if __name__ == "__main__":
    main()
