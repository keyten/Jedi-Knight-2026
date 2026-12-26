"""Package authored 27Z zones separately from LightScene and accent data."""
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .fog_families import LIB


def validate_shafts(doc):
    """Check the SP 27K7 contract before writing any archive."""
    version = doc["version"]
    if version not in (1, 2) or ("BspShaftGroups" in doc if version == 1 else "BspShafts" in doc):
        raise ValueError("incompatible shaft group version")
    groups = doc.get("BspShaftGroups", [])
    if len(groups) > 8 or len(doc["zones"]) > 64 or len(doc["profiles"]) > 64:
        raise ValueError("atmosphere limits exceeded")
    used, names, surfaces = set(), set(), set()
    for group in groups:
        name = group["id"]
        if not name or name in names or not group["material"] or not 1 <= len(group["surfaces"]) <= 1024:
            raise ValueError("invalid shaft group")
        names.add(name)
        for idx in group["surfaces"]:
            if type(idx) is not int or idx < 0 or idx in surfaces:
                raise ValueError("invalid or shared BSP face")
            surfaces.add(idx)
    vectors = 0
    for zone in doc["zones"]:
        if "shaftGroup" in zone:
            name = zone["shaftGroup"]
            if name not in names or "Shaft" not in zone:
                raise ValueError("unbound shaft")
            used.add(name)
        if "Shaft" in zone:
            planes = len(zone["Shaft"]["planes"])
            if not 4 <= planes <= 12:
                raise ValueError("invalid shaft plane count")
            vectors += planes + 1
    # Version 2 enforces the vector budget per view in the renderer.
    if used != names or (version == 1 and vectors > 152):
        raise ValueError("unused group or legacy shaft budget exceeded")


def main():
    members = {}
    for source in sorted((LIB / "atmosphere").glob("*.json")):
        raw = source.read_bytes().replace(b"\r\n", b"\n")
        doc = json.loads(raw)
        if len(raw) > 256 * 1024 or doc["map"] != source.stem or len(bytes.fromhex(doc["bspSha256"])) != 32:
            raise ValueError(source)
        try:
            validate_shafts(doc)
        except (KeyError, ValueError) as exc:
            raise ValueError(f"{source}: {exc}") from exc
        for key in ("profiles", "zones"):
            items = doc.get(key, [])
            if len({item["id"] for item in items}) != len(items):
                raise ValueError(f"duplicate ID in {source} {key}")
            for item in items:
                if item.get("Noise", 0) not in (0, 1):
                    raise ValueError(f"Noise must be 0 or 1 in {source}")
        members["lighting/atmosphere/" + source.name] = raw
    if not members:
        raise ValueError("Missing atmosphere sources")
    path = Path("build/air11/air-27z-v10.pk3")
    path.parent.mkdir(exist_ok=True, parents=True)
    with ZipFile(path, "w") as archive:
        for key, raw in members.items():
            archive.writestr(ZipInfo(key), raw, compress_type=ZIP_DEFLATED)
    with ZipFile(path) as archive:
        if archive.testzip() or {key: archive.read(key) for key in archive.namelist()} != members:
            raise ValueError(path)
    print(path, len(members), hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
