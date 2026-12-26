"""Merge the installed SP FX packs and the LightScene map overrides."""
import argparse
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.fx import build_lightscene_fx as scene
from tools.fx.audit_stock_fx import parse

PACK = "~~~~rend2_fx.pk3"
STOCK = "~rend2_stock_fx.pk3"
GG = "GGDynamicWeapons.pk3"
MEDIA = "zz_volumetric_media_test.pk3"
P0 = "~~rend2_lightscene_07f.pk3"
RAIN = "z_wind_rain.pk3"
ALIAS = b"env/small_fire_kor1"
LIGHTNING = {"effects/force/lightning.efx", "effects/force/lightningwide.efx"}


def read(path):
    with ZipFile(path) as archive:
        return {n.lower(): archive.read(n) for n in archive.namelist() if not n.endswith("/")}


def tokens(data):
    return re.sub(rb"//[^\r\n]*", b"", data).split()


def require(condition, path):
    if not condition:
        raise ValueError(f"Unexpected input, review merge for {path}")


def merge(base, output):
    output.mkdir(parents=True, exist_ok=True)
    require(base.resolve() != output.resolve(), output)
    sources = set()
    for path in base.glob("*.pk3"):
        if path.stem.lower() in {"assets0", "assets1", "assets2", "assets3"}:
            continue
        with ZipFile(path) as archive:
            if any(n.lower().endswith(".efx") for n in archive.namelist()):
                sources.add(path.name)
    require(sources - {scene.PACK, PACK} == {GG, MEDIA, STOCK, P0}, sources)
    require(PACK not in sources, "use the original base without the merged output")
    data = read(base / STOCK)
    for name, old in read(base / GG).items():
        if name not in data:
            data[name] = old
        elif name in LIGHTNING:
            # bounce and intensity map to the same parser field. Keep Rend2's
            # per-variant intensity and arc atlas, restore GG's timing and flash.
            gg = old.replace(b"\r", b"")
            require(gg.startswith(b"repeatDelay") and gg.count(b"\nLight\n") == 1
                    and b"arc_flash" in data[name] and b"\nLight\n" not in data[name], name)
            data[name] = gg.splitlines()[0] + b"\n" + data[name] + gg[gg.index(b"\nLight\n"):]
        else:
            require(tokens(data[name])[:len(tokens(old))] == tokens(old), name)
    for name, old in read(base / MEDIA).items():
        if name in data:
            block = re.search(rb"volumetricMedia\s*\{[^}]+\}", old)
            require(name == "effects/rocket/explosion.efx" and block
                    and block[0].replace(b"\r", b"") in data[name]
                    and b"stock_smoke/soot" in data[name], name)
        else:
            data[name] = old

    alias_path = "effects/env/small_fire_kor1.efx"
    data.pop(alias_path)
    p0 = read(base / P0)
    p0.pop(alias_path)
    require(not data.keys() & p0.keys(), P0)
    data.update(p0)
    manifest = "docs/rend2_stock_fx_manifest.json"
    entries = json.loads(data[manifest])
    entries.pop(alias_path)
    data[manifest] = (json.dumps(entries, indent=2) + "\n").encode()
    ent = "maps/kor1.ent"
    require(data[ent].count(ALIAS) == 292, ent)
    data[ent] = data[ent].replace(ALIAS, b"env/small_fire")

    # Rebuild the scene variants from the effective input assets. The two
    # cinematic bolts only get the target light, not the weapon's hand flash.
    with TemporaryDirectory(dir=output) as tmp:
        extra = read(scene.build(base, Path(tmp)))
    for level in scene.FIRE_FILTER:
        cfg = f"mapcfg/{level}.cfg"
        extra[cfg] = extra[cfg].replace(b"env/small_fire," + ALIAS, b"env/small_fire")
        require(extra[cfg].count(b'set r_removeLightsFromFx "env/small_fire"') == 1, cfg)
    require(not data.keys() & extra.keys(), scene.PACK)
    data.update(extra)

    profiles = read(base / "zz_campaign_look.pk3")
    for name, value in read(base / RAIN).items():
        if name.startswith("mapcfg/"):
            require(profiles[name].splitlines().count(value.strip()) == 1, name)
            value = profiles[name]
        require(name not in data, name)
        data[name] = value

    for name, value in data.items():
        require(ALIAS not in name.encode() and ALIAS not in value, name)
        if name.endswith(".efx"):
            parse(value.decode("latin1"))
    fire = data["effects/env/small_fire.efx"]
    require(set(re.findall(rb"fireResponse\s+(\w+)", fire)) ==
            {b"base", b"flame", b"smoke", b"spark", b"light"}
            and fire.count(b"FillLight") == 1, "small_fire")
    for name in LIGHTNING:
        require(data[name].count(b"\nLight\n") == 1, name)
    for name in ("volumetric/black_smoke", "volumetric/droid_smoke", "rocket/explosion"):
        require(data[f"effects/{name}.efx"].count(b"volumetricMedia") == 1, name)
    pack = output / PACK
    with ZipFile(pack, "w") as archive:
        for name, value in sorted(data.items()):
            archive.writestr(ZipInfo(name), value, compress_type=ZIP_DEFLATED)
    require(read(pack) == data, pack)
    return pack


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(merge(args.base, args.output))
