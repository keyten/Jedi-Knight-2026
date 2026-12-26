"""Build the Korriban indirect-only pilot from the pinned rooms17 release."""
import argparse
from copy import deepcopy
import json
from contextlib import ExitStack
from pathlib import Path

from . import sh17
from .proxy_roles import compile_scene
from .sh8_styles import indexed_grid

BASE = Path("build/relighting/rooms17/after")
OUT = Path("build/relighting/rooms18")
GAME = Path("../OpenJK/build-rend2/base").resolve()
COUNTS = {"kor2": 30, "kor1": 292}


def author(files):
    require = sh17.cpu.require
    require(sh17.digest(BASE / "manifest.json") == sh17.PROFILES["rooms17"])
    manifest = sh17.ag.verify(BASE, files)
    root = OUT / "after"
    (root / "maps").mkdir(exist_ok=True, parents=True)
    edits = []
    for name, row in manifest.items():
        path = Path("maps") / (name + ".lightscene.json")
        raw = (BASE / path).read_bytes()
        added = []
        if name in COUNTS:
            bsp = f"maps/{name}.bsp"
            require(files[bsp][0].name == "assets0.pk3")
            entities = indexed_grid(files.read(bsp))[2]
            scene = json.loads(raw)
            seen = set()
            for light in list(scene["sources"]):
                origin = light["origin"]
                if not light.get("efx") or origin.get("effect") != "env/small_fire":
                    continue
                idx = origin["fxEntity"]
                fx = entities[idx]
                require(idx not in seen and fx["classname"] == "fx_runner"
                        and fx["fxFile"].lower() == "env/small_fire"
                        and fx.get("spawnflags") == "4" and not fx.get("targetname"))
                seen.add(idx)
                channels = light["channels"]
                require(not any(channels.values()) and light["emitter"]["kind"] == "tube")
                # Static transport has no live FX owner. Keep the dynamic record intact.
                bounce = deepcopy(light)
                bounce["id"] = "gi-" + light["id"]
                bounce["origin"] = {k: v for k, v in origin.items() if k not in ("fxEntity", "effect")}
                bounce.pop("authoredChannels")
                bounce.pop("efx")
                bounce["efxBounce"] = dict(effect=origin["effect"], entities=[idx])
                bounce["channels"].update(indirect=True, objects=True)
                scene["sources"].append(bounce)
                added.append(bounce["id"])
                edits.append(dict(map=name, id=bounce["id"], parent=light["id"], after=bounce))
            require(len(added) == COUNTS[name])
            sh17.bg.check(scene)
            compile_scene(scene)
            raw = json.dumps(scene, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        (root / path).write_bytes(raw)
        row.update(base=row["sha256"], sha256=sh17.bg.sha(raw), bytes=len(raw),
                   added=sorted(added), removed=[], tuned=[], sources=row["sources"] + len(added))
    (root / "manifest.json").write_bytes(sh17.cpu.encode(manifest))
    (OUT / "edits.json").write_bytes(sh17.cpu.encode(edits))
    require(sh17.ag.verify(root, files) == manifest)
    return root, manifest


def main():
    with ExitStack() as stack:
        files = sh17.Resources(GAME, stack)
        root, manifest = author(files)
        args = argparse.Namespace(profile="rooms18", alpha="point", game_base=GAME,
                                  strip_direct=True, spot_pair=True, full=True,
                                  pilots=False, restore=None)
        stages = []
        for name in COUNTS:
            print("Building", name, flush=True)
            stages.append(sh17.build(name, root, OUT, files, manifest, args))
        sh17.package(OUT / "zz_rooms18_korriban.pk3", root, stages)


if __name__ == "__main__":
    main()
