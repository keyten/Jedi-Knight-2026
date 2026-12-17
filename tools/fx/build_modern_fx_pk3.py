"""Generate original modern VFX sample assets. Requires Pillow."""
import argparse
from io import BytesIO
from math import cos, exp, sin
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from PIL import Image

ROOT = "gfx/rend2/modern_fx"
TILE = 64
GRID = 4
SLICES = 32


def tga(image):
    stream = BytesIO()
    image.save(stream, format="TGA")
    return stream.getvalue()


def bake(style="sample"):
    if style not in ("sample", "soot", "vapor"):
        raise ValueError(f"unknown density preset: {style}")
    tint = {"sample": (167, 167, 170), "soot": (129, 126, 126),
            "vapor": (191, 197, 205)}[style]
    albedo = Image.new("RGBA", (TILE * GRID, TILE * GRID))
    positive = Image.new("RGB", albedo.size)
    negative = Image.new("RGB", albedo.size)
    for frame in range(GRID * GRID):
        age = frame / (GRID * GRID - 1)
        cutoff, fade, density = .035, .03 * age, 7 - 2 * age
        # A cluster of expanding, slowly turning density lobes. The six
        # response channels integrate this same density from signed axes.
        lobes = [(.33 * sin(k * 2.399 + age * (1.2 + k * .18)),
                  .35 * cos(k * 1.731 + age * (1.5 + k * .09)) - .1 * age,
                  .34 * sin(k * 1.39 + age * 1.1), .22 + .013 * k + .042 * age)
                 for k in range(7)]
        if style == "soot":
            # The dense lower wake feeds a broad cap of rolling lobes.
            cutoff, fade, density = .028 + .05 * age, 0, 8.1 - 2.7 * age
            spread = .28 + .18 * age
            lobes = [(spread * sin(k * 2.399 + age * (1.8 + .12 * k)),
                      -.08 * age + (.26 + .12 * age) * cos(k * 1.731 + age * 1.3),
                      .34 * sin(k * 1.39 + age * 1.25),
                      .24 + .014 * (k % 5) + .052 * age)
                     for k in range(10)]
            lobes.append((0, .08, .04, .36 + .04 * age))
        elif style == "vapor":
            # A lighter spray breaks into wisps as the packet expands.
            cutoff, fade, density = .027 + .075 * age, 0, 7.4 - 3.2 * age
            lobes = [((.25 + .13*age) * sin(k*2.399 + age*1.8),
                      (.30 + .15*age) * cos(k*1.731 + age*(1.1 + .09*k)) - .07*age,
                      .28 * sin(k*1.39 - age*1.4), .22 + .017*(k%5) + .045*age)
                     for k in range(9)]
        xys = [(i + .5) * 2 / TILE - 1 for i in range(TILE)]
        zs = [(i + .5) * 2 / SLICES - 1 for i in range(SLICES)]
        rho = []
        for z in zs:
            for y in xys:
                for x in xys:
                    n = sin(21 * x + 9 * y + 7 * z - 4 * age) * cos(12 * z - 9 * x + 5 * age)
                    n += .38 * sin(37 * x - 22 * y + 28 * z + 9 * age)
                    d = 0.0
                    for a, b, c, scale in lobes:
                        q = ((x-a)**2 + (y-b)**2 + (z-c)**2) / (scale * scale)
                        if q < 1:
                            d += (1-q)**2
                    rho.append(max(0, d * (.94 + .37*n) - cutoff - fade) * density / SLICES)
        size = len(rho)
        responses = [[0.0] * size for _ in range(6)]
        for axis, stride, n in ((0, 1, TILE), (1, TILE, TILE), (2, TILE*TILE, SLICES)):
            for start in range(size):
                if (start // stride) % n:
                    continue
                total = sum(rho[start + i*stride] for i in range(n))
                cumulative = 0.0
                for i in range(n):
                    index = start + i*stride
                    half = cumulative + .5 * rho[index]
                    responses[axis][index] = exp(-(total-half) * 2.8)
                    responses[axis+3][index] = exp(-half * 2.8)
                    cumulative += rho[index]
        at = (frame % GRID * TILE, frame // GRID * TILE)
        for y in range(TILE):
            for x in range(TILE):
                light = [0.0] * 6
                trans = 1.0
                # Local +Z faces the camera.
                for z in range(SLICES - 1, -1, -1):
                    index = (z*TILE + y)*TILE + x
                    attenuation = exp(-rho[index])
                    contribution = trans * (1 - attenuation)
                    for k in range(6):
                        light[k] += contribution * responses[k][index]
                    trans *= attenuation
                alpha = 1 - trans
                point = (at[0] + x, at[1] + y)
                albedo.putpixel(point, (*tint, round(255 * alpha)))
                values = [round(255 * v / max(alpha, 1e-6)) for v in light]
                positive.putpixel(point, tuple(values[:3]))
                negative.putpixel(point, tuple(values[3:]))
    return albedo, positive, negative


def particle(origin, velocity, flow, life=1800, size=38):
    return f"""particle
{{
    name Cloud
    life {life}
    flags useAlpha
    spawnFlags cheapOrgCalc cheapVelCalc
    shader {ROOT}/smoke
    origin {origin}
    velocity {velocity}
    flow {flow}
    atlasRate 1 .16
    worldResponse 1.7
    lifeSize 0 .8 .22 1 .66 1.3 1 1.6
    lifeAlpha 0 .1 .15 1 .6 .85 1 0
    size
    {{
        start {size}
        end {size}
    }}
    alpha
    {{
        start .77
        end 0
        flags linear
    }}
}}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    albedo, positive, negative = bake()
    smoke = "".join(particle(f"{x} {y} {z}", "0 0 17", ".8 87 46 .65")
                    for x, y, z in ((0, 0, 1), (8, -19, 5), (-6, 20, -6), (6, 9, 21)))
    impact = "".join(particle(f"0 {i*11} 0", f"26 {i*17} 13", "2 40 17 .35", 1300, 22)
                     for i in (-1, 0, 1))
    atlas_size = TILE * GRID
    a = atlas_size // GRID
    fallback = albedo.crop((a, a, a*2, a*2))
    shader = f"""{ROOT}/smoke
{{
    cull none
    sort blend0
    fxFlipbook {ROOT}/smoke_atlas.tga {GRID} {GRID} .065
    fxSixWay {ROOT}/smoke_pos.tga {ROOT}/smoke_neg.tga
    {{
        clampmap {ROOT}/smoke_fallback.tga
        blendFunc GL_SRC_ALPHA GL_ONE_MINUS_SRC_ALPHA
        rgbGen vertex
        alphaGen vertex
    }}
}}
"""
    light = """light
{
    life 1100
    origin 12 -24 25
    spawnFlags cheapOrgCalc
    size
    {
        start 105
    }
    rgb
    {
        start 1 .8 .48
    }
}
"""
    trail = f"""particle
{{
    life 800
    flags useAlpha
    spawnFlags cheapOrgCalc cheapVelCalc
    shader {ROOT}/trail
    origin 0 0 -12
    velocity 0 165 102
    acceleration 0 0 -310
    trailHistory 4 280
    size
    {{
        start 2.2
    }}
    rgb
    {{
        start .37 .73 1
    }}
}}
"""
    sparks = "".join(trail.replace("0 165 102", f"{100+i*24} {i*53} {70+i*18}")
                     .replace("trailHistory 4 280", "trailHistory 1.4 170")
                     .replace("start .37 .73 1", "start 1 .62 .26")
                     .replace("life 800", "life 320")
                     for i in (-2, -1, 0, 1, 2))
    sparks += """GpuSparks
{
    density 12
    intensity .9
}
"""
    shader += f"""{ROOT}/trail
{{
    cull none
    {{
        map {ROOT}/trail.tga
        blendFunc GL_SRC_ALPHA GL_ONE
        rgbGen vertex
        alphaGen vertex
    }}
}}
"""
    strip = Image.new("RGBA", (16, 32))
    for y in range(strip.height):
        alpha = round(240 * max(0, 1 - abs(2 * (y+.5) / strip.height - 1))**1.6)
        for x in range(strip.width):
            strip.putpixel((x,y), (183, 226, 255, alpha))
    with ZipFile(args.output, "w", ZIP_DEFLATED) as pack:
        def add(name, data):
            pack.writestr(ZipInfo(name), data, ZIP_DEFLATED)

        add("shaders/rend2_modern_fx.shader", shader)
        for name, tex in (("atlas", albedo), ("pos", positive), ("neg", negative), ("fallback", fallback)):
            add(f"{ROOT}/smoke_{name}.tga", tga(tex))
        add("effects/rend2/modern_smoke.efx", smoke)
        add("effects/rend2/modern_impact.efx", impact)
        add("effects/rend2/modern_impact_metal.efx", sparks)
        add("effects/rend2/modern_light.efx", light + smoke)
        add("effects/rend2/modern_trail.efx", trail)
        add(f"{ROOT}/trail.tga", tga(strip))


if __name__ == "__main__":
    main()
