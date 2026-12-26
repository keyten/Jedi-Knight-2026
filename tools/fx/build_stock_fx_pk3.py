"""Build an original stock FX upgrade against a local Jedi Academy installation."""
import argparse
from contextlib import ExitStack
import json
from math import cos, exp, hypot, pi, sin
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from PIL import Image

from audit_stock_fx import Corpus, TOKEN, fields, parse, shader_path
from build_modern_fx_pk3 import tga


ROOT = "gfx/rend2/stock_fx"
SMOKE = "gfx/rend2/stock_smoke"
GRID, TILE = 4, 64

TORCHES = [f"env/small_fire{suffix}" for suffix in ("", "_lod", "_kor1", "_blue", "_green", "_red")]
JETS = "env/flame_jet env/mini_flamejet bespin/flamejet boba/fthrw".split()
EXHAUST = ["rocket/shot", "boba/jet", "boba/jetsp"]
SHIP_EXHAUST = [f"ships/{ship}_exhaust{suffix}" for ship in ("tiefighter", "tiebomber", "xwing")
                for suffix in ("", "_turbo")]
SHIP_EXHAUST += ["ships/shuttle_exhaust", "ships/sd_exhaust", "ships/swoop_turbo_start"]
BLASTS = "rocket/explosion thermal/explosion detpack/explosion tripmine/explosion explosions/hugeexplosion1".split()
# Explosions whose lingering smoke was an additive steam sprite.
EXPLOSIONS = ("atst/side_alt_explosion atst/side_alt_explosion2 emplaced/explode turret/explode flechette/alt_blow "
              "env/ion_cannon_explosion env/med_explode env/med_explode2 env/small_explode "
              "explosions/droidexplosion1 explosions/explosion1 explosions/explosion1_console explosions/explosion2 "
              "explosions/fighter_explosion2 explosions/hugeexplosion3 explosions/probeexplosion1 explosions/wall_break "
              "ships/ship_explosion_mark ships/swoop_explosion "
              "chunks/grateexplode chunks/metalexplode chunks/sparkexplode").split()
WATER = ("env/water_impact env/water_splash env/spout env/water_drops env/waterspray env/waterfall_splash "
         "world/waterfall3 env/acid_splash saber/boil saber/fizz world/acid_fizz").split()
DUST = ("chunks/dustfall env/impact_dust env/impact_dustonly env/slide_dust env/rock_smash "
        "volumetric/byss_air").split()
LAVA = ["env/lava_splash", "env/lava_splurt"]
ENERGY = ("force/lightning force/lightningwide mp/drain mp/drainwide mp/drainwide_new "
          "mp/drainhit force/drain_hand disruptor/wall_impact disruptor/alt_miss").split()
SABER = "saber/saber_clash saber/saber_block saber/saber_cut".split()
ARCS = ["env/powerbolt", "env/powerbolt_long"]
SPARKS = ["sparks/bluesparks", "sparks/bluesparks_w_sound", "sparks/spark_explosion"]
FIRE = TORCHES + JETS + EXHAUST + ["env/fire", "env/fire_wall"]
EFFECTS = FIRE + SHIP_EXHAUST + BLASTS + EXPLOSIONS + WATER + DUST + LAVA + ENERGY + SABER + ARCS + SPARKS

FIRE_SPRITES = {f"gfx/effects/fire{i}" for i in range(2, 8)}
SMOKE_SPRITES = {"gfx/effects/alpha_smoke", "gfx/effects/alpha_smoke2", "gfx/misc/steam",
                 "gfx/misc/steam2", "gfx/misc/steam3", "gfx/misc/black_smoke2"}
VAPOR = SMOKE_SPRITES | {"gfx/effects/wcloud", "gfx/effects/snowpuff2"}


def spans(text):
    """Yield exact offsets so any unmodified primitive stays byte-identical."""
    previous = None
    stack = []
    for match in TOKEN.finditer(text):
        token = match.group()
        if token.startswith(("//", "/*")) or token == "\n":
            continue
        if token in ("{", "["):
            if not stack:
                if previous is None:
                    raise ValueError("unnamed EFX group")
                key, opening = previous, match.end()
            stack.append("}" if token == "{" else "]")
        elif token in ("}", "]"):
            if not stack or stack.pop() != token:
                raise ValueError("unbalanced EFX delimiters")
            if not stack:
                yield key.group().lower(), key.start(), opening, match.start(), match.end()
        previous = match
    if stack:
        raise ValueError("unterminated EFX group")


def replace(text, edits):
    for start, end, value in sorted(edits, reverse=True):
        text = text[:start] + value + text[end:]
    return text


class Primitive:
    def __init__(self, kind, text, newline):
        self.kind = kind
        self.text = text
        self.newline = newline
        self.nodes = parse(text)
        self.props = fields(self.nodes)
        groups = list(spans(text))
        self.groups = {name: (start, end) for name, _, start, end, _ in groups}
        self.nested = [(start, end) for _, start, _, _, end in groups]
        self.name = " ".join(self.props.get("name", [])).lower()
        self.edits = []
        self.extra = []

    def shaders(self):
        return {shader_path(value) for key in ("shader", "shaders") for value in self.props.get(key, [])}

    def group(self, name, values):
        start, end = self.groups[name]
        nl = self.newline
        self.edits.append((start, end, nl + "".join(f"\t\t{v}{nl}" for v in values) + "\t"))

    def shader(self, path):
        self.group(next(key for key in ("shader", "shaders") if key in self.groups), [path])

    def setting(self, key, value):
        matches = re.finditer(rf"(?im)^[ \t]*{key}[ \t]+[^\r\n]+", self.text)
        match = next((m for m in matches if all(not start <= m.start() < end for start, end in self.nested)), None)
        if match:
            self.edits.append((match.start(), match.end(), f"\t{key} {value}"))
        else:
            self.extra.append(f"{key} {value}")

    def flag(self, flag):
        flags = self.props.get("flags", [])
        if flag.lower() not in [f.lower() for f in flags]:
            self.setting("flags", " ".join([*flags, flag]))

    def sprite(self, path, *, atlas=None, flow=None, alpha=None, size=None):
        self.shader(path)
        if atlas:
            self.setting("atlasRate", atlas)
        if flow:
            self.setting("flow", flow)
        if alpha:
            self.setting("lifeAlpha", alpha)
        if size:
            self.setting("lifeSize", size)

    def render(self):
        if not self.extra:
            return replace(self.text, self.edits)
        nl = self.newline
        lines = nl.join(f"\t{line}" for line in self.extra)
        lines = re.sub(r"\{ ([^{}]+) \}", lambda m: nl + "\t{" + nl + "\t\t" + m.group(1) + nl + "\t}", lines)
        return nl + lines + nl + replace(self.text, self.edits)


def smoke(p, preset="vapor", rate="1 .24", flow=".42 82 42 .24", opacity=".72", fade=".12"):
    p.flag("useAlpha")
    p.sprite(f"{SMOKE}/{preset}", atlas=rate, flow=flow,
             alpha="0 .3 .16 1 .47 .77 .83 .32 1 0", size="0 .9 .36 1.04 1 1.13")
    if "alpha" in p.groups:
        p.group("alpha", [f"start {opacity}", f"end {fade}", "flags linear"])


def explosion_smoke(p):
    """Animated soot in place of the lingering smoke, leaving the glowing sprites alone."""
    shaders = p.shaders()
    if not shaders or not shaders <= SMOKE_SPRITES or p.name.startswith("orangeglow"):
        return
    rgb = p.text[slice(*p.groups["rgb"])] if "rgb" in p.groups else ""
    # The swirl moves whole puffs, so small ones need a slower flow to stay near the blast.
    size = p.text[slice(*p.groups["size"])] if "size" in p.groups else ""
    grow = min(1.0, max([float(v) for v in re.findall(r"(?m)^\s*(?:start|end)\s+(\d+(?:\.\d+)?)", size)] or [30.0]) / 90)
    smoke(p, "soot", flow=f".9 {60 * grow:.0f} {55 * grow:.0f} .3", opacity=".70")
    ash = ["start .79 .76 .73 .87 .83 .79", "end .71 .73 .76", "flags linear"]
    # The pale colors were tuned for additive steam. Dark smoke keeps its own.
    if "gfx/misc/steam" in shaders and min(map(float, re.findall(r"\d*\.\d+", rgb)), default=1) > .65:
        if rgb:
            p.group("rgb", ash)
        else:
            p.extra.append("rgb { " + " ".join(ash[:1]) + " }")
    p.extra.append("volumetricMedia { extinction .015 .025 }")


def flame(p, mode):
    p.sprite(f"{ROOT}/{mode}", atlas="1 .42",
             alpha="0 .86 .18 1 .58 .78 .87 .40 1 0",
             size="0 .85 .26 1.03 .63 1.08 1 1.14")


def plasma_branch(origin, endpoint, size, age, delay):
    return f"""Electricity
{{
    name Fork
    life {age}
    delay {delay}
    origin {origin}
    origin2 {endpoint}
    cullrange 950
    bounce .38 .82
    size {{ start {size}
           end .25
           flags linear }}
    rgb {{ start .60 .81 1
          end .23 .41 .96
          flags linear }}
    alpha {{ start .78
            end 0
            flags linear }}
    shaders [ gfx/misc/blueLine ]
}}
"""


def wake(size, opacity, life):
    return f"""OrientedParticle
{{
    name Contact ring
    flags useAlpha
    origin .18 0 0
    life {life}
    shaders [ {ROOT}/wake ]
    size {{ start 1.5
           end {size}
           flags linear }}
    alpha {{ start {opacity}
            end 0
            flags linear }}
}}
"""


def arc_sparks():
    return """GpuSparks
{
    density 20
    intensity .70
}
"""


def fire_response(name, p):
    if p.kind in ("light", "filllight"):
        p.setting("fireResponse", "light")
    elif p.kind == "particle":
        shaders = p.shaders()
        if shaders & FIRE_SPRITES:
            p.setting("fireResponse", "base" if name in TORCHES and p.name in ("", "baseflame") else "flame")
        elif shaders & SMOKE_SPRITES:
            p.setting("fireResponse", "smoke")
        elif "gfx/effects/whiteflare" in shaders:
            p.setting("fireResponse", "spark")


def modify(name, p):
    if name in FIRE and name not in EXHAUST:
        fire_response(name, p)
    kind, shaders = p.kind, p.shaders()
    if name in FIRE and kind == "particle":
        if shaders & FIRE_SPRITES:
            mode = "jet" if name in JETS + EXHAUST else "fire"
            if name.endswith(("_blue", "_green")):
                mode = "fire_cool"
            flame(p, mode)
            if name.endswith("_blue") and "rgb" in p.groups:
                p.group("rgb", ["start .28 .54 1 .55 .87 1"])
            if name in JETS:
                p.setting("flow", ".23 120 34 .16")
                if name == "env/mini_flamejet":
                    p.setting("count", "56")
                    p.group("size", ["start 4 6", "end 11 19", "flags linear"])
            if name in EXHAUST:
                p.setting("count", "4")
        elif shaders & SMOKE_SPRITES:
            smoke(p, "soot", opacity=".34" if name in TORCHES else ".44")
            if name in EXHAUST:
                p.setting("count", "1 2")
                p.setting("life", "270 440")
    elif name in EXHAUST and kind == "tail":
        if "gfx/effects/flamejet" in shaders:
            p.setting("trailHistory", "1.9 260")
        else:
            p.setting("life", "105 150")
            p.group("alpha", ["start .31", "end 0", "flags linear"])
    elif name in SHIP_EXHAUST and kind == "particle":
        p.setting("lifeAlpha", "0 .84 .18 1 .66 .84 1 0")
        p.setting("lifeSize", "0 .95 .33 1 .82 1.05 1 1")
        if name.startswith("ships/xwing") and "count" in p.props:
            p.setting("count", "32" if name.endswith("_turbo") else "24")
    elif name in BLASTS and kind == "particle":
        if p.name == "lingeringsmoke" and not any(s.startswith(SMOKE) for s in shaders):
            opacity = {"tripmine/explosion": ".50", "detpack/explosion": ".73",
                       "explosions/hugeexplosion1": ".80"}
            smoke(p, "soot", flow=".77 104 65 .39", opacity=opacity.get(name, ".70"))
        elif p.name.startswith(("orangeglow", "explosion", "copy of explosion")):
            flame(p, "blast")
    elif name in EXPLOSIONS and kind == "particle":
        explosion_smoke(p)
    elif name in SPARKS:
        if name == "sparks/spark_explosion":
            if kind == "fxrunner":
                p.group("playfx", ["volumetric/black_smoke", "volumetric/smoke"])
            elif kind == "particle" and shaders & SMOKE_SPRITES:
                smoke(p, "soot", opacity=".55")
        elif kind == "tail":
            p.setting("count", "16 19")
            p.setting("cullrange", "1200")
        elif kind == "particle" and "gfx/misc/spark" in shaders:
            p.setting("count", "7 10")
            p.setting("life", "420 780")
            p.setting("cullrange", "640")
    elif name in WATER:
        if kind == "orientedparticle" and "wake" in shaders:
            p.shader(f"{ROOT}/wake")
        elif kind == "particle" and shaders & VAPOR:
            # Wisps that were nearly transparent in the stock effects stay thin.
            thin = {"saber/fizz": ".20", "saber/boil": ".16", "env/spout": ".10"}
            if name in thin:
                smoke(p, flow=".42 82 42 .24" if name == "env/spout" else ".8 16 14 .24", opacity=thin[name], fade="0")
            else:
                smoke(p, opacity=".51" if name == "env/acid_splash" else ".65")
            if name in ("env/water_impact", "env/acid_splash"):
                p.setting("count", "12 16")
                p.setting("life", "260 420")
            if name == "env/waterspray" and p.name == "mist":
                p.setting("count", "12 15")
        elif kind == "particle" and "gfx/effects/bubble" in shaders:
            p.shader(f"{ROOT}/droplet")
        elif kind == "tail":
            p.shader(f"{ROOT}/droplet")
            if name in ("env/water_impact", "env/acid_splash"):
                p.setting("count", "10 14")
                if name == "env/acid_splash" and "rgb" in p.groups:
                    p.group("rgb", ["start .63 .88 .32", "end .36 .57 .19", "flags linear"])
    elif name in DUST + SABER + ["disruptor/alt_miss"] and kind == "particle":
        if shaders & SMOKE_SPRITES:
            smoke(p, "vapor" if name in ("misc/breath", "volumetric/byss_air") else "soot",
                  rate=".95 .18", opacity=".42" if name in SABER else ".65")
            if name in ("env/impact_dust", "env/impact_dustonly"):
                p.setting("count", "4 7")
        elif name == "chunks/dustfall" and p.name == "dust":
            p.setting("count", "16 36")
            p.setting("cullrange", "560")
            p.setting("life", "1900 3700")
    elif name in SABER and kind == "tail":
        p.setting("trailHistory", "1.1 130")
    elif name in LAVA and kind == "particle":
        if shaders & SMOKE_SPRITES:
            smoke(p, "soot", flow=".55 72 38 .27", opacity=".54")
        elif p.name in ("bigblops", "lilblops"):
            p.setting("lifeAlpha", "0 1 .42 .96 .77 .67 1 .22")
            p.setting("lifeIntensity", "0 1 .32 .88 .7 .62 1 .29")
    elif name in ENERGY and kind == "electricity":
        p.setting("intensity" if "intensity" in p.props else "bounce",
                  "1.2 2.3" if "wide" in name else "1.0 1.8")
    elif name in ENERGY and kind == "particle" and "gfx/misc/lightningflash" in shaders:
        p.shader(f"{ROOT}/arc_flash")
    elif name in ("mp/drainhit", "force/drain_hand") and kind == "particle":
        p.setting("lifeAlpha", "0 .62 .14 1 .68 .7 1 0")
        p.setting("lifeSize", "0 .85 .42 1 .8 1.1 1 1.14")
    elif name.startswith("disruptor/") and kind == "cylinder":
        p.shader(f"{ROOT}/wake")


def expanded_efx(text):
    """Keep Raven's multiline EFX groups in compact recipe literals above."""
    text = re.sub(r"(?m)(\S)[ \t]*\{[ \t]*(?=\S)", r"\1\n    {\n        ", text)
    text = re.sub(r"(?m)\s+\}(?=\n)", "\n    }", text)
    return re.sub(r"(?m)(\S)[ \t]*\[[ \t]*([^\]\n]+)\]", r"\1\n    [\n        \2\n    ]", text)


def patch(name, data):
    text = data.decode("cp1252").replace("\r", "")
    nl = "\n"
    edits = []
    for kind, _, start, end, _ in spans(text):
        primitive = Primitive(kind, text[start:end], nl)
        modify(name, primitive)
        if primitive.edits or primitive.extra:
            edits.append((start, end, primitive.render()))
    add = ""
    if name in ARCS:
        length = 260 if name == ARCS[0] else 350
        add = plasma_branch(f"{length//4} 0 0", f"{length*2//3} 12 9", 2.3, "80 145", "0 25")
        add += plasma_branch(f"{length//2} 0 0", f"{length-18} -14 -6", 1.5, "75 120", "24 48")
    elif name in SPARKS[:2]:
        add = arc_sparks()
    elif name == "env/water_impact":
        add = wake(24, ".56", "420 560")
    if not edits and not add:
        raise ValueError(f"{name}: none of the expected layers matched")
    result = replace(text, edits) + (nl + expanded_efx(add).replace("\n", nl) if add else "")
    try:
        parse(result)
    except ValueError as error:
        raise ValueError(f"{name}: {error}") from error
    return result.encode("cp1252")


def contact_effects():
    smoke_puff = f"""Particle
{{
    name Pulverized surface
    flags useAlpha
    count 2 3
    life 360 640
    origin 1 -1 -1 4 1 1
    velocity 8 -13 -13 28 13 13
    gravity 15 30
    shaders [ {SMOKE}/soot ]
    rgb {{ start .77 .70 .60 }}
    alpha {{ start .53
            end 0
            flags linear }}
    size {{ start 2.6 4
           end 10 13
           flags linear }}
    atlasRate 1 .26
    flow .48 83 26 .25
    lifeAlpha 0 .50 .18 1 .5 .88 1 0
}}
"""
    spark = f"""Tail
{{
    name Directional sparks
    count 6 9
    life 160 385
    gravity -260
    velocity 55 -123 -123 220 123 123
    shaders [ {ROOT}/spark ]
    rgb {{ start 1 .68 .34
          end .94 .36 .16
          flags linear }}
    alpha {{ start .88
            end 0
            flags linear }}
    size {{ start .34 .72 }}
    length {{ start 5 13
             end 1
             flags linear }}
    trailHistory .67 205
}}
"""
    glass = f"""OrientedParticle
{{
    name Glint
    flags useAlpha
    life 90 120
    origin .7 0 0
    rotation 0 180
    shaders [ {ROOT}/arc_flash ]
    rgb {{ start .77 .91 1 }}
    size {{ start 2 3
           end 7 10
           flags linear }}
    alpha {{ start .86
            end 0
            flags linear }}
}}
"""
    effects = dict(metal=spark, stone=smoke_puff, glass=glass)
    return {surface: expanded_efx(effect) for surface, effect in effects.items()}


def clamp(value):
    return max(0.0, min(1.0, value))


def animated_sprite(kind):
    atlas = Image.new("RGBA", (GRID * TILE, GRID * TILE))
    still = None
    for frame in range(GRID ** 2):
        age = frame / (GRID ** 2 - 1)
        phase = age * 5.7
        image = Image.new("RGBA", (TILE, TILE))
        for y in range(TILE):
            for x in range(TILE):
                u, v = (x + .5) * 2 / TILE - 1, 1 - (y + .5) * 2 / TILE
                if kind == "blast":
                    r, angle = hypot(u, v), (u + v) * 4
                    radius = .42 + .30 * age + .09 * sin(angle * 2 + phase) * cos(v * 8 - phase)
                    density = clamp((radius - r) * 7)
                    core = clamp(1.04 - .63 * age - r * 1.17 + .30 * cos(u * 15 + phase) * sin(v * 12 - phase))
                else:
                    # Stock torch sprites rotate 90 degrees. Bake the jet
                    # independently, as its legacy particles already tumble.
                    if kind.startswith("fire"):
                        u, v = -v, u
                    tip = clamp((v + .87) / 1.68)
                    center = (.065 + .11 * tip) * sin(7 * v - phase) + .10 * tip * cos(12 * v + phase)
                    edge = abs(u - center)
                    width = (.48 if kind == "jet" else .39) * (1 - .75 * tip)
                    width *= 1 + .21 * sin(16 * v + 4 * u - phase)
                    envelope = clamp((v + .86) * 8) * clamp((.87 - v) * 5)
                    density = clamp((width - edge) * 6) * envelope
                    core = clamp(1.2 - edge * 2.8 - .70 * tip + .17 * sin(22 * v - phase))
                taper = clamp((.98 - max(abs(u), abs(v))) * 10)
                intensity = density * taper
                # Black RGB outside the sprite keeps additive fallback and
                # flipbook stages equivalent at the edge.
                palette = (.41 + .55 * core, .74 + .24 * core, 1) if kind == "fire_cool" else (
                    1, .29 + .69 * core, .085 + .87 * core)
                image.putpixel((x, y), tuple(round(255 * intensity * scale) for scale in (*palette, 1)))
        atlas.paste(image, ((frame % GRID) * TILE, (frame // GRID) * TILE))
        if frame == 5:
            still = image
    return atlas, still


def static_sprite(kind):
    image = Image.new("RGBA", (TILE, TILE))
    for y in range(TILE):
        for x in range(TILE):
            u, v = (x + .5) * 2 / TILE - 1, (y + .5) * 2 / TILE - 1
            r = hypot(u, v)
            if kind == "wake":
                ripple = exp(-((r - .68 - .023 * sin(u * 21) * cos(v * 19)) / .064) ** 2)
                detail = .60 + .40 * sin(u * 13 + v * 17) ** 2
                pixel = (.85, .95, 1, clamp(ripple * detail))
            elif kind == "droplet":
                cover = exp(-(u * u * 15 + v * v * 5.0)) * clamp((.94 - r) * 8)
                pixel = (.79, .91, 1, cover)
            elif kind == "spark":
                cover = exp(-(u * u * 27 + v * v * 5.2)) * clamp((.98 - r) * 6)
                pixel = (cover, cover * .96, cover * .84, cover)
            elif kind == "arc_flash":
                core = exp(-r * 9)
                flare = clamp(1 - r) * (exp(-abs(u) * 40) + exp(-abs(v) * 42)) * .46
                power = clamp(core * 1.8 + flare)
                pixel = (power, power * .94, power, power)
            elif kind == "disruptor_halo":
                power = (.73 * exp(-u * u * 8) + .27 * exp(-u * u * 63))
                power *= min(1, (1 - abs(v)) * 12) * (.72 + .28 * cos(v * pi * 18) ** 2)
                pixel = (power, power, power, power)
            image.putpixel((x, y), tuple(round(255 * clamp(channel)) for channel in pixel))
    return image


def materials_and_art():
    entries, shaders = {}, []
    for kind in ("fire", "fire_cool", "jet", "blast", "wake", "droplet", "spark", "arc_flash", "disruptor_halo"):
        name = f"{ROOT}/{kind}"
        animation = ""
        if kind in ("fire", "fire_cool", "jet", "blast"):
            atlas, still = animated_sprite(kind)
            entries[f"{name}_atlas.tga"] = tga(atlas)
            animation = f"    fxFlipbook {name}_atlas.tga {GRID} {GRID} .052\n"
        else:
            still = static_sprite(kind)
        entries[f"{name}.tga"] = tga(still)
        blend = {"wake": "GL_SRC_ALPHA GL_ONE_MINUS_SRC_ALPHA",
                 "droplet": "GL_SRC_ALPHA GL_ONE"}.get(kind, "GL_ONE GL_ONE")
        shaders.append(f"""{name}
{{
    cull none
    sort blend0
{animation}    {{
        clampmap {name}.tga
        blendFunc {blend}
        rgbGen vertex
        alphaGen vertex
    }}
}}
""")
    entries["shaders/rend2_stock_fx.shader"] = "\n".join(shaders).encode("ascii")
    return entries


def build(base, authored, smoke_pack, output):
    with ExitStack() as stack:
        stock = [base / f"assets{i}.pk3" for i in range(4)]
        corpus = Corpus(stock + ([authored] if authored else []) + [smoke_pack])
        stack.callback(corpus.close)
        smoke_zip = stack.enter_context(ZipFile(smoke_pack))
        entries = {name: smoke_zip.read(name) for name in smoke_zip.namelist() if not name.endswith("/")}
        entries.update(materials_and_art())
        manifest = {}
        for name in EFFECTS:
            path = f"effects/{name}.efx"
            if path not in corpus.index and name == "env/small_fire_kor1":
                continue
            entries[path] = patch(name, corpus.read(path))
            manifest[path] = corpus.source(path)
        for surface, effect in contact_effects().items():
            parse(effect)
            entries[f"effects/rend2/stock_contact_{surface}.efx"] = effect.encode("ascii")
        entries["rend2_stock_fx.cfg"] = b"""exec rend2_stock_smoke.cfg
seta fx_modernTrails 1
seta r_fxTrailBatching 1
seta fx_stockMaterialImpacts 1
seta fx_stockSaberTrail 1
seta fx_stockSaberCore 1
seta fx_stockDisruptor 1
seta r_waterSplashes 1
seta r_waterSplashProjectiles 1
seta r_waterfallMist 1
"""
        entries["docs/rend2_stock_fx_manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, suffix=".pk3.tmp", delete=False) as temporary:
        pending = Path(temporary.name)
    try:
        with ZipFile(pending, "w", ZIP_DEFLATED, compresslevel=9) as archive:
            for name, data in sorted(entries.items()):
                archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED, compresslevel=9)
        pending.replace(output)
    finally:
        pending.unlink(missing_ok=True)
    print(f"{len(manifest)} overridden effects, {len(entries)} entries: {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path, help="directory containing the four retail PK3s")
    parser.add_argument("--authored", type=Path, help="existing authored pack with heat haze, lights and kor1 variant")
    parser.add_argument("--smoke", required=True, type=Path, help="existing stock smoke and steam PK3")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    build(args.base, args.authored, args.smoke, args.output)


if __name__ == "__main__":
    main()
