"""Create a separate, hash-pinned offline experiment. Never edit the artist archive."""
import csv
import json
from pathlib import Path

from . import bake_grid as bg, tube_surface

ROOT = Path("build/relighting")
NAME = "t1_fatal"
FILE = NAME+".lightscene.json"
SCENE = "95fb6bdf80b69d812577eead20a5852445440d525a639aa1abe4a75430b4c644"
CSV = "8266859e03fbc1c23f4315b894be7cab7a5fc9d092b4d01695c7add9411353cc"


def migrate():
    src = ROOT/"rooms8"
    raw = (src/"maps"/FILE).read_bytes()
    data = (src/"migration.csv").read_bytes()
    if bg.sha(raw) != SCENE or bg.sha(data) != CSV:
        raise ValueError("unreviewed migration inputs")
    doc = bg.load_scene(raw)
    bg.check(doc)
    sources = {s["id"]: s for s in doc["sources"]}
    originals, removed = [], []
    for row in csv.DictReader(data.decode().splitlines()):
        s = sources[row["tube"]]
        face = int(row["face"])
        flags = json.loads(row["originalChannels"])
        if (row["map"] != NAME or s["origin"]["surface"] != face or
                s["emitter"]["kind"] != "tube" or not flags["specular"] or
                s["channels"] != dict(flags, direct=False, indirect=False)):
            raise ValueError(row)
        s["channels"].update(direct=flags["direct"], indirect=flags["indirect"])
        originals.append(s["id"])
        for key in row["replacements"].split():
            if sources[key]["origin"]["surface"] != face or sources[key]["channels"]["specular"]:
                raise ValueError(key)
            removed.append(key)
    if (len(set(originals)) != 35 or len(set(removed)) != 190 or
            set(removed) != {k for k in sources if k.startswith(("r7-coolant-", "r8-pipe-"))}):
        raise ValueError("unexpected temporary geometry")
    doc["sources"] = [s for k, s in sources.items() if k not in removed]
    bg.check(doc)
    return doc, originals, removed


def policy(files):
    shader = bg.bsp.read_member(files, "shaders/common.shader")
    image = bg.bsp.read_member(files, "textures/common/sglass2.png")
    if (bg.sha(shader) != "580c4a4db7a021578afc0483a6115b529a7e2896f1495eb406ba2946671a67da" or
            bg.sha(image) != "a68a8b573acb5bf890807ee58cc83bb18a59ee1e8f3c4bd178066228e861dd49"):
        raise ValueError("review glass stages before migrating")
    alpha = bg.np.asarray(bg.Image.open(bg.io.BytesIO(image)))[:, :, 3]
    return dict(shader="textures/common/glass_security_chain", shaderHash=bg.sha(shader),
                textureHash=bg.sha(image), transmission=float(1-alpha.mean()/255))


def main():
    doc, ids, removed = migrate()
    files = bg.bsp.archive_view()
    if bg.sha(bg.bsp.read_member(files, "maps/"+NAME+".bsp")) != doc["bspSha256"]:
        raise ValueError("BSP mismatch")
    config = tube_surface.settings(ids, policy(files))
    g = bg.Geometry(bg.bsp.Bsp(NAME, files), bg.np.zeros((32, 3)))
    tube_surface.configure(g, doc, config)
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    item = dict(base=SCENE, migration=CSV, sha256=bg.sha(raw), bytes=len(raw),
                sources=len(doc["sources"]), tuned=ids, removed=removed, tubeTransport=config)
    dest = ROOT/"tube11"/"input"
    (dest/"maps").mkdir(parents=True, exist_ok=True)
    (dest/"maps"/FILE).write_bytes(raw)
    (dest/"manifest.json").write_text(json.dumps({NAME: item}, indent=2))
    print(dest, item["sha256"], len(ids), len(removed))


if __name__ == "__main__":
    main()
