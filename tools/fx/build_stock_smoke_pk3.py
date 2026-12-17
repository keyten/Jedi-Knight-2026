"""Build a local PK3 that upgrades smoke and steam in the installed JA effects."""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from audit_stock_fx import Corpus, TOKEN, canonical, fields, parse, shader_path
from build_modern_fx_pk3 import GRID, TILE, bake, tga


ROOT = "gfx/rend2/stock_smoke"
PACK = "zzzzz_rend2_stock_smoke.pk3"
SHADER = "shaders/rend2_stock_smoke.shader"
STOCK = tuple(f"assets{i}.pk3" for i in range(4))

SETTINGS = """// Optional quality settings for the stock smoke and steam pack.
set fx_modernMotion 1
set r_fxFlipbook 1
set r_fxSixWay 1
set r_volumetricFog 2
set r_particleLighting 1
set r_volumetricParticles 1
set r_volumetricSelfShadow 2
echo "Rend2 smoke enabled. Run vid_restart to apply the lighting changes."
"""


@dataclass(frozen=True)
class Recipe:
    kind: str
    source: str
    count: int
    flow: str
    speed: str
    opacity: str
    size: str
    name: str = ""
    blast_alpha: str = ""


BLAST_OPACITY = "0 .06 .13 .92 .38 1 .72 .74 1 .12"
STEAM_OPACITY = "0 .42 .17 .7 .55 .63 .85 .34 1 0"
BLAST_SIZE = "0 1 .3 1.06 .66 1.12 1 1.18"
STEAM_SIZE = "0 .88 .32 .89 .74 .95 1 1.03"
# Extinction at full sprite alpha and world-aligned proxy shape. Dense jets
# spawn more overlapping puffs than the short steam effects near water.
MEDIA = {
    "rocket/explosion": (".015 .025", "", ".9", "1 1 .8", ".6", ""),
    "thermal/explosion": (".036 .052", ".25 .23 .21", ".94", "1 1 .87", ".65", ".12"),
    "volumetric/steam": (".017 .024", ".82 .87 .91", ".9", "1 1 .88", ".72", ".26"),
    "volumetric/large_steam": (".022 .032", ".82 .87 .91", ".92", "1 1 .92", ".72", ".26"),
    "volumetric/pressurized_steam": (".022 .031", ".82 .87 .91", ".9", "1 1 .9", ".72", ".26"),
    "volumetric/large_fast_steam2": (".024 .034", ".82 .87 .91", ".92", "1 1 .94", ".72", ".26"),
    "volumetric/steam_jet": (".024 .035", ".82 .87 .91", ".92", "1 1 .9", ".72", ".26"),
    "volumetric/t3_rift_steam1": (".015 .022", ".82 .87 .91", ".88", "1 1 .9", ".72", ".26"),
    "env/water_steam2": (".02 .029", ".82 .87 .91", ".92", "1 1 .83", ".75", ".29"),
    "env/water_steam3": (".02 .029", ".82 .87 .91", ".92", "1 1 .83", ".75", ".29"),
}
MEDIA_KEYS = ("extinction", "albedo", "radiusScale", "aspect", "softness", "anisotropy")
RECIPES = {
    "rocket/explosion": Recipe("soot", "gfx/misc/steam", 1, ".68 97 51 .42", "1 .16",
                               BLAST_OPACITY, BLAST_SIZE, "LingeringSmoke", ".82"),
    "thermal/explosion": Recipe("soot", "gfx/misc/steam", 1, ".77 114 63 .40", "1.06 .15",
                                BLAST_OPACITY, BLAST_SIZE, "LingeringSmoke", ".76"),
    "volumetric/steam": Recipe("vapor", "gfx/misc/steam", 2, ".35 90 36 .20", "1 .22", STEAM_OPACITY, STEAM_SIZE),
    "volumetric/large_steam": Recipe("vapor", "gfx/misc/steam", 1, ".31 77 35 .27", "1 .23", STEAM_OPACITY, STEAM_SIZE),
    "volumetric/pressurized_steam": Recipe("vapor", "gfx/misc/steam", 1, ".24 116 29 .15", "1.07 .23", STEAM_OPACITY, STEAM_SIZE),
    "volumetric/large_fast_steam2": Recipe("vapor", "gfx/misc/steam", 1, ".32 103 38 .24", "1.05 .21", STEAM_OPACITY, STEAM_SIZE),
    "volumetric/steam_jet": Recipe("vapor", "gfx/effects/snowpuff2", 1, ".22 165 38 .12", "1.04 .16",
                                  STEAM_OPACITY, STEAM_SIZE, "HeadFlare"),
    "volumetric/t3_rift_steam1": Recipe("vapor", "gfx/misc/steam", 1, ".22 225 38 .14", "1.08 .28", STEAM_OPACITY, STEAM_SIZE),
    "env/water_steam2": Recipe("vapor", "gfx/misc/steam", 1, ".55 54 38 .23", "1 .22", STEAM_OPACITY, STEAM_SIZE),
    "env/water_steam3": Recipe("vapor", "gfx/misc/steam", 1, ".48 87 40 .21", "1.03 .23", STEAM_OPACITY, STEAM_SIZE),
}


def group_spans(text):
    """Yield top-level groups and lists with exact source offsets."""
    prior = None
    stack = []
    root_key = None
    for match in TOKEN.finditer(text):
        token = match.group()
        if token.startswith(("//", "/*")) or token == "\n":
            continue
        if token in ("{", "["):
            if not stack:
                root_key = prior
                if root_key is None:
                    raise ValueError("unnamed EFX group")
                opening = match.end()
            stack.append("}" if token == "{" else "]")
        elif token in ("}", "]"):
            if not stack or stack.pop() != token:
                raise ValueError("unbalanced EFX delimiters")
            if not stack:
                yield canonical(root_key.group()), root_key.start(), opening, match.start(), match.end()
        prior = match
    if stack:
        raise ValueError("unterminated EFX group")


def splice(text, changes):
    for start, end, replacement in sorted(changes, reverse=True):
        text = text[:start] + replacement + text[end:]
    return text


def profile_particle(body, recipe, medium, newline):
    nodes = parse(body)
    props = [canonical(node["key"]) for node in nodes]
    if set(props) & {"flow", "atlasrate", "lifesize", "lifealpha", "lifeintensity"}:
        raise ValueError("already has newer authored motion or material")
    pieces = {key: (start, opening, closing, end) for key, start, opening, closing, end in group_spans(body)}
    shaders = pieces[next(key for key in ("shader", "shaders") if key in pieces)]
    edits = [(shaders[1], shaders[2], newline + "\t\t" + ROOT + "/" + recipe.kind + newline + "\t")]
    if recipe.blast_alpha:
        alpha = pieces["alpha"]
        edits.append((alpha[1], alpha[2], f"{newline}\t\tstart {recipe.blast_alpha}{newline}\t\tend 0{newline}\t\tflags linear{newline}\t"))
        if "rgb" in pieces:
            rgb = pieces["rgb"]
            # Neutral warm ash settles toward a cooler gray as the puff ages.
            edits.append((rgb[1], rgb[2], f"{newline}\t\tstart .79 .76 .73 .87 .83 .79{newline}"
                                          f"\t\tend .71 .73 .76{newline}\t\tflags linear{newline}\t"))
    authored = [f"flow {recipe.flow}", f"atlasRate {recipe.speed}",
                f"lifeSize {recipe.size}", f"lifeAlpha {recipe.opacity}"]
    all_flags = [flag.lower() for n in nodes if canonical(n["key"]) in ("flags", "flag")
                 for flag in n.get("values", ())]
    if "usealpha" not in all_flags:
        # Flag lines OR their bits in both the SP and MP parsers.
        authored.insert(0, "flags useAlpha")
    payload = splice(body, edits)
    wrapped = newline + "".join(f"\t{line}{newline}" for line in authored)
    if "volumetricmedia" not in pieces:
        wrapped += "\tvolumetricMedia" + newline + "\t{" + newline
        wrapped += "".join(f"\t\t{key} {value}{newline}" for key, value in zip(MEDIA_KEYS, medium) if value)
        wrapped += "\t}" + newline
    return wrapped + payload


def patch_effect(name, data, recipe):
    text = data.decode("cp1252")
    newline = "\r\n" if "\r\n" in text else "\n"
    changes, targets = [], []
    groups = list(group_spans(text))
    for ordinal, (key, _, start, end, _) in enumerate(groups):
        if key != "particle":
            continue
        body = text[start:end]
        nodes = parse(body)
        props = fields(nodes)
        if recipe.name and " ".join(props.get("name", ())).lower() != recipe.name.lower():
            continue
        media = [shader_path(value) for node in nodes if canonical(node["key"]) in ("shader", "shaders")
                 for value in node.get("values", ())]
        if media != [recipe.source]:
            continue
        changes.append((start, end, profile_particle(body, recipe, MEDIA[name], newline)))
        targets.append(ordinal)
    if len(changes) != recipe.count:
        raise ValueError(f"{name}: expected {recipe.count} matching smoke layers, found {len(changes)}")
    result = splice(text, changes)
    after = list(group_spans(result))
    if len(after) != len(groups) or parse(result)[0]["key"] != parse(text)[0]["key"]:
        raise ValueError(f"{name}: top-level EFX structure changed")
    for index, (before, updated) in enumerate(zip(groups, after)):
        if index not in targets and text[before[1]:before[4]] != result[updated[1]:updated[4]]:
            raise ValueError(f"{name}: unrelated primitive changed")
    return result.encode("cp1252"), targets


def materials():
    return "".join(f"""{ROOT}/{kind}
{{
    cull none
    sort blend0
    particleLighting on
    fxFlipbook {ROOT}/{kind}_atlas.tga {GRID} {GRID} {warp}
    fxSixWay {ROOT}/{kind}_pos.tga {ROOT}/{kind}_neg.tga
    {{
        clampmap {ROOT}/{kind}_still.tga
        blendFunc GL_SRC_ALPHA GL_ONE_MINUS_SRC_ALPHA
        rgbGen vertex
        alphaGen vertex
    }}
}}
""" for kind, warp in (("soot", ".078"), ("vapor", ".055")))


def archive_paths(base, output, stock_only):
    files = [base / name for name in STOCK]
    for f in files:
        if not f.is_file():
            raise FileNotFoundError(f)
    if output.resolve() in {f.resolve() for f in files}:
        raise ValueError("output must be separate from the stock PK3s")
    if not stock_only:
        # Run the authored-layer generator first when using both packs so this
        # one can preserve its Shockwave, GpuEmbers and medium declarations.
        files = sorted((p for p in base.glob("*.pk3") if p.name.lower() != PACK and
                        p.resolve() != output.resolve()), key=lambda p: p.name.lower())
    return files


def build(base, output, stock_only=False, baseline=None):
    paths = archive_paths(base, output, stock_only)
    if baseline and (baseline.resolve() == output.resolve() or baseline.resolve() in {p.resolve() for p in paths}):
        raise ValueError("baseline must be a separate file outside the input archives")
    corpus = Corpus(paths)
    original, entries, manifest = {}, {}, {}
    try:
        for name, recipe in RECIPES.items():
            path = f"effects/{name}.efx"
            source = corpus.read(path)
            updated, ordinals = patch_effect(name, source, recipe)
            original[path] = source
            entries[path] = updated
            manifest[path] = dict(source=corpus.source(path), updated_primitives=ordinals, material=recipe.kind)
    finally:
        corpus.close()
    for kind in ("soot", "vapor"):
        atlas, positive, negative = bake(kind)
        # Midlife preview frame for builds without the atlas renderer.
        frame = 5 if kind == "soot" else 6
        x, y = frame % GRID * TILE, frame // GRID * TILE
        fallback = atlas.crop((x, y, x + TILE, y + TILE))
        for part, image in (("atlas", atlas), ("pos", positive), ("neg", negative), ("still", fallback)):
            entries[f"{ROOT}/{kind}_{part}.tga"] = tga(image)
    entries[SHADER] = materials().encode("ascii")
    entries["rend2_stock_smoke.cfg"] = SETTINGS.encode("ascii")
    entries["docs/rend2_stock_smoke_manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode("ascii")
    write_pack(output, entries)
    if baseline:
        write_pack(baseline, original)
    return manifest


def write_pack(output, entries):
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, delete=False) as file:
        staged = Path(file.name)
    try:
        with ZipFile(staged, "w") as archive:
            for name in sorted(entries):
                archive.writestr(ZipInfo(name), entries[name], ZIP_DEFLATED, compresslevel=9)
        staged.replace(output)
    finally:
        if staged.exists():
            staged.unlink()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--base", required=True, type=Path, help="Jedi Academy base directory")
    cli.add_argument("--output", type=Path, default=Path("build/stock-smoke") / PACK)
    cli.add_argument("--stock-only", action="store_true", help="Ignore add-on PK3 overrides")
    cli.add_argument("--baseline", type=Path, help="Private, unmodified EFX reference pack for A/B capture")
    args = cli.parse_args()
    manifest = build(args.base, args.output, args.stock_only, args.baseline)
    print(f"{args.output}: {len(manifest)} effects, "
          f"{sum(len(row['updated_primitives']) for row in manifest.values())} upgraded layers")
    for name, row in manifest.items():
        print(f"{name}: {row['source']['archive']} {row['updated_primitives']}")


if __name__ == "__main__":
    main()
