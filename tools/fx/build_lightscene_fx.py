"""Build map-scoped P1/P2 LightScene EFX and the three fire mapcfg overrides."""
import argparse
from collections import Counter
from math import dist
from pathlib import Path
import re
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.fx.audit_stock_fx import Corpus, effect_path, fields, parse
from tools.fx.build_lightscene_07f import fill
from tools.rend2.stock_lights.extract import bsp_lumps, entities


PACK = "~~~rend2_lightscene_fx.pk3"
MAPS = """
    t1_danger t1_fatal t1_rail t1_sour t1_surprise t2_rogue t2_wedge t3_bounty
    t3_byss t3_hevil taspir1 taspir2 vjun2 vjun3
""".split()
FIRE_FILTER = {
    "kor1": "env/small_fire,env/small_fire_kor1",
    "kor2": "env/small_fire",
    "yavin2": "env/small_fire",
}
TRACED_BOLTS = {"env/hevil_bolt", "env/lbolt1", "env/tasbolt", "env/tasbolt1"}
IMPACT = "env/btend_07f_lit"
DENSE_SPARKS = {"sparks/bluesparks", "sparks/bluesparks_w_sound"}
SPARK_BURSTS = {
    "t1_danger": {204, 217, 220},
    "t1_fatal": {641, 658},
    "t1_rail": {50, 52},
    "t1_sour": {1224},
    "t2_rogue": {92, 95},
    "t2_wedge": {34, 42, 129},
    "t3_bounty": {209, 211},
    "vjun2": {613, 614},
}
GENERIC_SPARKS = {"sparks/spark", "sparks/spark_nosnd"}
TARGET_LIGHTS = {
    "cinematics/tiny_tractor_beam": ("beam_contact", 360, 72, 55, "0.21 0.08 0.40"),
    "env/tractor_beam": ("beam_contact", 275, 101, 76, "0.18 0.38 0.67"),
    "force/lightning": ("lightning_target", 95, 91, 45, "0.13 0.35 0.82"),
}


def local_light(name, life, cull, size, rgb, offset="0 0 0", **kwargs):
    return fill(name, life=life, cull=cull, origin=offset, size=size, rgb=rgb, **kwargs)


EXTRAS = {
    "misc/genrings": local_light("ring_pulse", 250, 440, (94, 61), "0.09 0.29 0.62", "42 0 0"),
    "env/vbolt": local_light("bolt_source", 155, 480, (126, 58), "0.34 0.19 0.78"),
    "env/lava_splurt": local_light("hot_ejection", 290, 480, (127, 68), "0.88 0.32 0.075",
                                   "24 0 0", delay=35),
    "env/tractor_beam": local_light("beam_source", 275, 520, (92, 75), "0.16 0.33 0.68"),
    "cinematics/takeoff": local_light("ground_wash", 380, 420, (137, 62), "0.43 0.29 0.16",
                                      "0 0 -14", spawn_flags="cheapOrgCalc"),
    **{n: local_light("blue_burst", 128, 375, (94, 47), "0.23 0.40 0.77", "8 0 0")
       for n in sorted(DENSE_SPARKS)},
    **{n: local_light("spark_burst", 95, 280, (58, 28), "0.66 0.43 0.18", "4 0 0")
       for n in sorted(GENERIC_SPARKS)},
}


def map_entities(corpus, map_name):
    ent = f"maps/{map_name}.ent"
    if ent in corpus.index:
        return corpus.read(ent)
    return bytes(bsp_lumps(corpus.read(f"maps/{map_name}.bsp"))[0])


def mapcfg(original, effect_list):
    # Preserve the effective campaign profile, including its line endings.
    # A package with the same VFS path replaces the complete cfg.
    separator = b"\r\n" if b"\r\n" in original else b"\n"
    return original.rstrip(b"\r\n") + separator * 2 + (
        f'set r_removeLightsFromFx "{effect_list}"'.encode("ascii") + separator
    )


def bolt_with_contact(original):
    # The first line already traces. The offset-only line keeps the stock
    # child and never acquires its own light.
    result, replacements = re.subn(rb"(?im)^([ \t]*impactFx\s+(?:\[\s*)?)env/btend\b",
                                   lambda m: m[1] + IMPACT.encode("ascii"), original, count=1)
    nodes = parse(result.decode("cp1252"))
    lines = [fields(n["group"]) for n in nodes if n["key"].lower() == "line"]
    traced = [p for p in lines if "org2fromtrace" in [f.lower() for f in p.get("spawnflags", [])]]
    if replacements != 1 or len(traced) != 1 or traced[0].get("impactfx") != [IMPACT]:
        raise ValueError("Expected one traced stock bolt line with env/btend")
    return result


def target_offset(keys, destinations, map_name, index):
    target = keys.get("target", "").lower()
    matches = destinations.get(target, [])
    if len(matches) != 1:
        raise ValueError(f"{map_name} entity {index} has no unique target {target!r}")
    start = tuple(map(float, keys["origin"].split()))
    end = tuple(map(float, matches[0].split()))
    return max(0.0, dist(start, end) - 4.0)


def rewrite_map(corpus, map_name, payload, counts):
    raw = map_entities(corpus, map_name)
    text = raw.decode("latin1")
    records = entities(raw)
    keys = [{k.lower(): v for k, v in ent["keys"].items()} for ent in records]
    destinations = {}
    for ent in keys:
        if ent.get("targetname") and ent.get("origin"):
            destinations.setdefault(ent["targetname"].lower(), []).append(ent["origin"])
    selected = SPARK_BURSTS.get(map_name, set())
    seen = set()
    chunks, start = [], 0
    for index, (record, ent) in enumerate(zip(records, keys)):
        if ent.get("classname", "").lower() != "fx_runner" or not ent.get("fxfile"):
            continue
        source_path = effect_path(ent["fxfile"])
        name = source_path[8:-4]
        if index in selected and name in GENERIC_SPARKS:
            seen.add(index)
        if name in GENERIC_SPARKS and index not in selected:
            continue
        if name not in EXTRAS and name not in TRACED_BOLTS and name not in TARGET_LIGHTS:
            continue
        suffix = f"07f_{map_name}_{index}" if name in TARGET_LIGHTS else "07f_lit"
        alias = f"{name}_{suffix}"
        member = effect_path(alias)
        if member not in payload:
            original = corpus.read(source_path)
            extra = EXTRAS.get(name, b"")
            if name in TARGET_LIGHTS:
                role, life, size, end_size, rgb = TARGET_LIGHTS[name]
                x = target_offset(ent, destinations, map_name, index)
                extra += local_light(role, life, 600, (size, end_size), rgb, f"{x:.2f} 0 0")
            payload[member] = (bolt_with_contact(original) if name in TRACED_BOLTS
                               else original + b"\n" + extra)
        old = record["raw"]
        at = text.index(old, start)
        new, hits = re.subn(r'(?i)("fxfile"\s*")' + re.escape(ent["fxfile"]) + r'(")',
                            lambda m: m[1] + alias + m[2], old, count=1)
        if hits != 1:
            raise ValueError(f"{map_name} entity {index} missing fxFile token")
        chunks.extend((text[start:at], new))
        start = at + len(old)
        counts[name] += 1
    if selected != seen:
        raise ValueError(f"{map_name} spark placement IDs changed: {sorted(selected - seen)}")
    if not chunks:
        raise ValueError(f"No supported fx_runner placements in {map_name}")
    return ("".join(chunks) + text[start:]).encode("latin1")


def build(base, output):
    archives = sorted((p for p in base.glob("*.pk3") if p.name.lower() != PACK.lower()),
                      key=lambda p: p.name.upper())
    corpus = Corpus(archives)
    try:
        payload = {}
        for map_name, name_filter in FIRE_FILTER.items():
            path = f"mapcfg/{map_name}.cfg"
            payload[path] = mapcfg(corpus.read(path) if path in corpus.index else b"", name_filter)
        payload[effect_path(IMPACT)] = corpus.read(effect_path("env/btend")) + b"\n" + local_light(
            "bolt_contact", 145, 530, (134, 49), "0.37 0.26 0.83", "5 0 0"
        )
        counts = Counter()
        for map_name in MAPS:
            payload[f"maps/{map_name}.ent"] = rewrite_map(corpus, map_name, payload, counts)
        expected = EXTRAS.keys() | TRACED_BOLTS | TARGET_LIGHTS.keys()
        if counts.keys() != expected:
            raise ValueError(f"Missing effect placements: {sorted(expected - counts.keys())}")
    finally:
        corpus.close()
    output.mkdir(parents=True, exist_ok=True)
    pack = output / PACK
    with ZipFile(pack, "w", compression=ZIP_DEFLATED) as archive:
        for path, data in sorted(payload.items()):
            archive.writestr(ZipInfo(path), data, compress_type=ZIP_DEFLATED)
    for name, count in sorted(counts.items()):
        print(f"{name}: {count}")
    return pack


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(build(args.base, args.output))
