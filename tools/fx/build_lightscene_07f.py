"""Build the optional LightScene 07F overlay from the installed EFX."""
import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if __package__:
    from .audit_stock_fx import Corpus, fields, parse
else:
    from audit_stock_fx import Corpus, fields, parse


FIRE = "effects/env/small_fire_kor1.efx"
LAVA = "effects/env/lava_flow2.efx"
RINGS = "effects/misc/genrings.efx"
RAIL = "effects/misc/genrings_07f_rail.efx"
PACK = "~~rend2_lightscene_07f.pk3"


def fill(name, *, life, cull, origin, size, rgb, delay=0, spawn_flags=None, fire=False):
    # Keep position and color constant between plays so adjacent lifetimes
    # coalesce. Animate radius, which the renderer merges using the maximum.
    fire_role = "    fireResponse light\n" if fire else ""
    flags = f"    spawnFlags {spawn_flags}\n" if spawn_flags else ""
    return f"""
FillLight
{{
    name {name}
    count 1
    delay {delay}
    life {life}
    cullrange {cull}
    origin {origin}
{flags}{fire_role}    shadows 0
    size
    {{
        start {size[0]}
        end {size[1]}
        flags linear
    }}
    rgb
    {{
        start {rgb}
    }}
}}
""".encode("ascii")


LIGHTS = {
    FIRE: fill("torch_core", life=256, cull=460, origin="0 0 10",
               spawn_flags="cheapOrgCalc", size=(104, 91), rgb="1 0.59 0.34", fire=True),
    LAVA: (
        fill("stream_head", life=256, cull=620, origin="-28 0 0",
             size=(96, 74), rgb="0.82 0.28 0.06")
        + fill("stream_core", life=256, cull=620, origin="-134 0 0", delay=64,
               size=(82, 66), rgb="0.57 0.16 0.035")
    ),
    RINGS: fill("ring_pulse", life=250, cull=480, origin="42 0 0",
                size=(96, 62), rgb="0.09 0.29 0.62"),
}


def append_lights(corpus, path):
    original = corpus.read(path)
    nodes = parse(original.decode("cp1252"))
    for node in nodes:
        kind = node["key"].lower()
        properties = fields(node.get("group", []))
        refs = {"playfx", "emitfx", "impactfx", "deathfx"}
        if kind in {"light", "filllight", "fxrunner"} or refs.intersection(properties):
            raise ValueError(f"{path} already has light or delegates to another EFX")
    return original + b"\n// LightScene 07F\n" + LIGHTS[path]


def build(base, output):
    corpus = Corpus(sorted(base.glob("*.pk3"), key=lambda path: path.name.upper()))
    try:
        payload = {path: append_lights(corpus, path) for path in (FIRE, LAVA)}
        for path in payload:
            print(f"{path} <- {corpus.source(path)}")
    finally:
        corpus.close()
    output.mkdir(parents=True, exist_ok=True)
    pack = output / PACK
    with ZipFile(pack, "w", compression=ZIP_DEFLATED) as archive:
        for path, data in payload.items():
            info = ZipInfo(path, (2026, 12, 20, 0, 0, 0))
            archive.writestr(info, data, compress_type=ZIP_DEFLATED)
    return pack


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(build(args.base, args.output))
