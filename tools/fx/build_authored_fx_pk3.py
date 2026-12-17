#!/usr/bin/env python3
"""Build a Jedi Academy FX override from the player's installed base PK3s."""

import argparse
import json
from pathlib import Path
import re
import struct
import tempfile
import zipfile

from audit_stock_fx import Corpus, parse


APPEND_MARKER = b'\n// Rend2 authored FX layers (append-only)\n'
DEFAULT_NAME = 'zzzz_rend2_authored_fx.pk3'
MAX_PRIMITIVES = 24
LIGHT_GROUPS = {'light', 'filllight'}
KOR1_BSP = 'maps/kor1.bsp'
KOR1_ENTITIES = 'maps/kor1.ent'
KOR1_FIRE = 'env/small_fire_kor1'
ENTITY_FIELDS = re.compile(rb'"([^"\r\n]*)"\s*"([^"\r\n]*)"')


def light(radius, rgb, life, origin, *, fill=False, fade=True, shadows=False, world_offset=False):
    kind = 'FillLight' if fill else 'Light'
    shadow_prop = '    shadows 1\n' if shadows else ''
    offset = '    spawnFlags cheapOrgCalc\n' if world_offset else ''
    end = '        end 0\n        flags linear\n' if fade else ''
    return (
        f'{kind}\n{{\n    life {life}\n    origin {origin}\n{offset}{shadow_prop}'
        f'    size\n    {{\n        start {radius}\n{end}    }}\n'
        f'    rgb\n    {{\n        start {rgb}\n    }}\n}}'
    )


def field(kind, radius, strength, life, origin='0 0 0', world_offset=False):
    offset = '    spawnFlags cheapOrgCalc\n' if world_offset else ''
    return (
        f'{kind}\n{{\n    life {life}\n    radius {radius}\n'
        f'    intensity {strength}\n    origin {origin}\n{offset}}}'
    )


def burst(kind, count, strength=None, delay=0):
    intensity = '' if strength is None else f'    intensity {strength}\n'
    return f'{kind}\n{{\n    delay {delay}\n    density {count}\n{intensity}}}'


def fire(radius, rgb, distortion, life=290):
    return (
        light(radius, rgb, life, '0 0 10', fill=True, fade=False, shadows=True, world_offset=True),
        field('Haze', distortion, 0.42, life, '0 0 18', world_offset=True),
    )


def flash(radius):
    return light(radius, '1 0.57 0.29', 190, '0 0 0')


# Each path is reviewed independently of its spelling. For repeated map fires,
# the light and the heat outlive the default 200 ms fx_runner interval.
RECIPES = {
    'env/fire': fire(165, '1 0.57 0.30', 46) + (burst('GpuEmbers', 1),),
    'env/fire_wall': fire(142, '1 0.54 0.27', 65, life=370),
    'env/small_fire': fire(104, '1 0.59 0.34', 32),
    'env/small_fire_lod': fire(104, '1 0.59 0.34', 32),
    'env/small_fire_blue': fire(100, '0.26 0.50 1', 31),
    'env/small_fire_green': fire(100, '0.31 1 0.45', 31),
    'env/small_fire_red': fire(100, '1 0.27 0.16', 31),
    'env/flame_jet': (light(118, '0.48 0.56 1', 540, '24 0 0', fill=True, shadows=True),
                      field('Haze', 52, 0.48, 470, '18 0 0')),
    'env/mini_flamejet': (light(73, '1 0.57 0.32', 440, '16 0 0', fill=True),
                         field('Haze', 30, 0.30, 280, '12 0 0')),
    'bespin/flamejet': (light(96, '1 0.55 0.30', 410, '22 0 0', fill=True, shadows=True),
                       field('Haze', 40, 0.43, 360, '14 0 0')),
    # The particles grow along the negative X axis relative to Boba's bolt.
    'boba/fthrw': (light(99, '1 0.55 0.32', 680, '-22 0 0', fill=True),
                   field('Haze', 46, 0.45, 185, '-18 0 0')),
    'boba/jetsp': (field('Haze', 22, 0.25, 135, '8 0 0'),),
    'rockettrooper/flamenew': (field('Haze', 20, 0.23, 135, '8 0 0'),),
    'ships/fire': fire(122, '1 0.57 0.30', 44),
    # Authored EFX lights and contact decals already present on most blasts.
    'rocket/explosion': (field('Shockwave', 144, 0.53, 270), burst('GpuEmbers', 8)),
    'thermal/explosion': (burst('GpuEmbers', 6),),
    'thermal/shockwave': (field('Shockwave', 154, 0.51, 260),),
    'tripmine/explosion': (field('Shockwave', 106, 0.43, 220), burst('GpuEmbers', 5)),
    'detpack/explosion': (field('Shockwave', 138, 0.49, 255), burst('GpuEmbers', 7)),
    'flechette/alt_blow': (field('Shockwave', 92, 0.35, 225), burst('GpuEmbers', 4)),
    'bowcaster/explosion': (light(104, '0.46 1 0.49', 130, '5 0 0'),),
    'concussion/explosion': (flash(172), field('Shockwave', 112, 0.35, 220)),
    'repeater/concussion': (field('Shockwave', 104, 0.38, 235),),
    'env/ion_cannon_explosion': (field('Shockwave', 248, 0.57, 385), burst('GpuEmbers', 12)),
    'env/small_explode': (flash(91), burst('GpuSparks', 5, 0.65)),
    'env/med_explode': (flash(122), burst('GpuEmbers', 5)),
    'env/med_explode2': (flash(132), burst('GpuEmbers', 6)),
    'explosions/explosion1': (field('Shockwave', 152, 0.53, 280), burst('GpuEmbers', 8)),
    'explosions/explosion1_console': (field('Haze', 57, 0.35, 240), burst('GpuEmbers', 4)),
    'explosions/explosion2': (field('Shockwave', 162, 0.52, 310), burst('GpuEmbers', 9)),
    'explosions/hugeexplosion1': (flash(234), field('Shockwave', 218, 0.55, 355), burst('GpuEmbers', 12)),
    'explosions/hugeexplosion3': (field('Shockwave', 226, 0.55, 360), burst('GpuEmbers', 12)),
    'explosions/fighter_explosion2': (flash(231), burst('GpuEmbers', 10)),
    'explosions/droidexplosion1': (field('Haze', 64, 0.28, 220), burst('GpuEmbers', 4)),
    'explosions/probeexplosion1': (field('Haze', 69, 0.30, 230), burst('GpuEmbers', 5)),
    'explosions/wall_break': (burst('GpuDust', 8, delay=35),),
    'emplaced/explode': (field('Haze', 62, 0.36, 270), burst('GpuEmbers', 7)),
    'turret/explode': (field('Haze', 69, 0.34, 285), burst('GpuEmbers', 7)),
    'atst/side_alt_explosion': (field('Shockwave', 145, 0.45, 275), burst('GpuEmbers', 8)),
    'ships/ship_explosion2': (field('Shockwave', 195, 0.5, 340), burst('GpuEmbers', 12)),
    'ships/swoop_explosion': (field('Shockwave', 114, 0.36, 230), burst('GpuEmbers', 6)),
    'ships/tiebomber_explosion2': (light(200, '0.48 0.62 1', 250, '0 0 0', fill=True, shadows=True),),
    # One local source for the bright part of each arc, without per-spark lights.
    'env/electricity': (light(87, '0.42 0.61 1', 145, '0 0 0', fill=True),),
    'env/small_electricity': (light(71, '0.54 0.51 1', 200, '0 0 0', fill=True),),
    'env/small_electricity2': (light(76, '0.59 0.62 1', 200, '34 0 0', fill=True),),
    'env/veryelectric': (light(157, '0.34 0.87 0.55', 320, '0 0 34', fill=True),),
    'env/powerbolt': (light(108, '0.65 0.62 1', 315, '28 0 0', fill=True),),
    'env/powerbolt_long': (light(118, '0.65 0.62 1', 355, '32 0 0', fill=True),),
    # These effects are replayed while the projectile moves. Short, budgeted
    # lights stay near the head even where the visual tail is hundreds of units.
    'atst/side_main_shot': (light(102, '1 0.60 0.23', 34, '0 0 0', fill=True),),
    'blaster/npcshot': (light(75, '1 0.18 0.13', 30, '0 0 0', fill=True),),
    'turret/shot': (light(78, '1 0.71 0.22', 32, '0 0 0', fill=True),),
    'turret/hoth_shot': (light(105, '1 0.29 0.14', 34, '0 0 0', fill=True),),
    'turret/turb_shot': (light(122, '0.24 1 0.38', 34, '0 0 0', fill=True),),
    # Both walls already call the stock spark sub-effect and have a decal.
    'blaster/wall_impact': (light(56, '1 0.47 0.26', 85, '4 0 0'),),
    'bryar/wall_impact': (light(54, '1 0.53 0.30', 80, '4 0 0'),),
    'repeater/wall_impact': (burst('GpuSparks', 5, 0.68),),
    'flechette/wall_impact': (burst('GpuSparks', 5, 0.62),),
    'sparks/spark': (burst('GpuSparks', 4, 0.65),),
    'sparks/spark_nosnd': (burst('GpuSparks', 4, 0.65),),
    # Muzzle haze is short and uses each existing muzzle's position and axis.
    'blaster/muzzle_flash': (field('Haze', 17, 0.19, 95, '7 0 0'),),
    'bryar/muzzle_flash': (field('Haze', 15, 0.18, 90, '7 0 0'),),
    'repeater/muzzle_flash': (field('Haze', 18, 0.23, 110, '7 0 0'),),
    'rocket/muzzle_flash': (field('Haze', 24, 0.28, 135, '10 0 0'),),
}


def is_light(layer):
    return layer.splitlines()[0].lower() in LIGHT_GROUPS


def append_layers(name, original, layers):
    prefix = parse(original.decode('cp1252'))
    if any(item['key'].lower() in LIGHT_GROUPS for item in prefix if 'group' in item):
        layers = tuple(layer for layer in layers if not is_light(layer))
    if not layers:
        return original

    combined = original + APPEND_MARKER + ('\n\n'.join(layers) + '\n').encode('ascii')
    full = parse(combined.decode('cp1252'))
    groups = [item for item in full[len(prefix):] if 'group' in item]
    if full[:len(prefix)] != prefix or len(groups) != len(layers) or sum(
        'group' in item for item in full
    ) > MAX_PRIMITIVES:
        raise ValueError(f'invalid or excessive primitive groups in {name}')
    return combined


def kor1_baked_entities(corpus):
    sources_name = 'maps/kor1/lighting/sources.json'
    hdr_name = 'maps/kor1/lm_0000.hdr'
    required = (KOR1_BSP, sources_name, hdr_name)
    if not all(name in corpus.index for name in required):
        return None
    if len({corpus.source(name)['archive'] for name in required}) != 1:
        return None

    baked_sources = json.loads(corpus.read(sources_name))
    if baked_sources.get('schema') != 'org.openjk.cycles-sources/1':
        return None
    scale = baked_sources['metres_per_game_unit']
    positions = [source['position_metres'] for source in baked_sources['sources']
                 if source.get('source_role') == 'flame_volume_proxy'
                 and source.get('direct_in_compatibility_bake')]
    if not positions:
        return None

    if KOR1_ENTITIES in corpus.index:
        entities = corpus.read(KOR1_ENTITIES)
    else:
        archive, info = corpus.index[KOR1_BSP]
        with archive.open(info) as bsp:
            magic, _, offset, length = struct.unpack('<4siii', bsp.read(16))
            if magic != b'RBSP' or offset < 16 or length <= 0 or offset + length > info.file_size:
                raise ValueError(f'invalid entity lump in {KOR1_BSP}')
            bsp.seek(offset)
            entities = bsp.read(length)

    # The baked point is at the textured flame centre, up to six game units
    # horizontally from the runner's origin. Only match each source once.
    matched = set()

    def replace(match):
        entity = match[0]
        fields = {pair[1].lower(): pair for pair in ENTITY_FIELDS.finditer(entity)}
        effect = fields.get(b'fxfile')
        if (fields.get(b'classname') is None or fields[b'classname'][2].lower() != b'fx_runner' or
                effect is None or effect[2].lower().replace(b'\\', b'/') != b'env/small_fire'):
            return entity
        x, y, z = (float(v) * scale for v in fields[b'origin'][2].split())
        distance, index = min(((x - sx) ** 2 + (y - sy) ** 2 + (z - sz) ** 2, i)
                              for i, (sx, sy, sz) in enumerate(positions))
        if distance > (6 * scale) ** 2:
            return entity
        if index in matched:
            raise ValueError('multiple kor1 fire runners match one baked source')
        matched.add(index)
        return entity[:effect.start(2)] + KOR1_FIRE.encode('ascii') + entity[effect.end(2):]

    updated = re.sub(rb'\{[^{}]*\}', replace, entities.rstrip(b'\0'))
    if len(matched) != len(positions):
        raise ValueError(f'{KOR1_ENTITIES}: found {len(matched)} of {len(positions)} baked fire sources')
    return updated


def build(base, destination):
    stock = [base / f'assets{index}.pk3' for index in range(4)]
    target = destination.resolve()
    if target in (archive.resolve() for archive in stock):
        raise ValueError('output must be separate from the stock PK3s')
    for archive in stock:
        if not archive.is_file():
            raise FileNotFoundError(archive)
    archives = sorted((archive for archive in base.iterdir()
                       if archive.suffix.lower() == '.pk3' and archive.name.lower() != DEFAULT_NAME
                       and archive.resolve() != target), key=lambda archive: archive.name.lower())

    corpus = Corpus(archives)
    try:
        entries = {}
        for path, layers in sorted(RECIPES.items()):
            name = f'effects/{path}.efx'
            original = corpus.read(name)
            combined = append_layers(name, original, layers)
            if combined != original:
                entries[name] = combined

        baked_entities = kor1_baked_entities(corpus)
        if baked_entities is not None:
            alias = f'effects/{KOR1_FIRE}.efx'
            haze = tuple(layer for layer in RECIPES['env/small_fire'] if not is_light(layer))
            entries[alias] = append_layers(alias, corpus.read('effects/env/small_fire.efx'), haze)
            entries[KOR1_ENTITIES] = baked_entities
    finally:
        corpus.close()

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as temporary:
        staged = Path(temporary.name)
    try:
        with zipfile.ZipFile(staged, 'w') as archive:
            for name, data in entries.items():
                info = zipfile.ZipInfo(name)
                archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        staged.replace(destination)
    finally:
        if staged.exists():
            staged.unlink()
    return len(entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, required=True, help='Game base with assets0–3.pk3 and installed asset packs')
    parser.add_argument('--out', type=Path, default=Path('build') / 'authored-fx' / DEFAULT_NAME)
    args = parser.parse_args()
    try:
        count = build(args.base, args.out)
    except (OSError, KeyError, ValueError, struct.error, zipfile.BadZipFile) as exc:
        parser.exit(1, f'{exc}\n')
    print(f'{count} entries written to {args.out}')


if __name__ == '__main__':
    main()
