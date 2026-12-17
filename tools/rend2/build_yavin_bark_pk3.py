"""Build optional Rend2 bark material maps from a local Jedi Academy base directory."""

import argparse
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np
from PIL import Image, ImageFilter


MODEL = "models/map_objects/yavin/"
# The UV islands of the root atlases and the spiky tree08 strip need a
# stable footprint. Give them normals and roughness without shifting UVs.
MATERIALS = {
    MODEL + "tree09": (True, 0.38),
    MODEL + "tree06": (True, 0.31),
    "textures/yavin/treebarkstump": (True, 0.32),
    MODEL + "tree09c": (False, 0.0),
    MODEL + "tree2b": (False, 0.0),
    MODEL + "tree08": (False, 0.0),
    MODEL + "tree05": (False, 0.0),
}
DIFFUSE_EXTENSIONS = (".jpg", ".png", ".tga", ".jpeg")


def diffuse_image(archives, name):
    for archive in reversed(archives):
        for extension in DIFFUSE_EXTENSIONS:
            try:
                with archive.open(name + extension) as source, Image.open(source) as image:
                    return image.convert("RGBA")
            except KeyError:
                continue
    raise ValueError(f"Missing diffuse image: {name}")


def blur(field, radius, tiled):
    pad = int(4 * radius) + 1
    height, width = field.shape
    mode = "wrap" if tiled else "edge"
    pixels = np.pad(field, pad, mode=mode)
    image = Image.fromarray(np.rint(255 * pixels).astype(np.uint8))
    image = image.filter(ImageFilter.GaussianBlur(radius))
    return np.asarray(image.crop((pad, pad, pad + width, pad + height)), dtype=np.float32) / 255


def material_maps(diffuse, tiled, height_range):
    # Work on the installed diffuse's UV layout, including replacement packs.
    # Log-luminance and local contrast suppress broad painted illumination.
    diffuse.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    rgba = np.asarray(diffuse, dtype=np.float32) / 255
    luminance = rgba[..., :3] @ np.array([0.29, 0.59, 0.12])
    value = np.log1p(9 * luminance) / np.log(10)
    scale = max(0.65, min(luminance.shape) / 256)
    fine = blur(value, .7 * scale, tiled)
    middle = blur(value, 2.4 * scale, tiled)
    broad = blur(value, 10 * scale, tiled)
    relief = .30 * (fine - middle) + .70 * (middle - broad)
    if not tiled:
        # Neutralize the unused near-black atlas gutters before taking slopes.
        coverage = np.clip((luminance - .022) / .10, 0, 1) * rgba[..., 3]
        relief *= blur(coverage, 1.6 * scale, False)

    low, high = np.quantile(relief, (.05, .95))
    height = np.clip((relief - np.median(relief)) / max(float(high - low), .045), -.65, .65)
    if tiled:
        dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * .5
        dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * .5
    else:
        dy, dx = np.gradient(height)
    strength = (2.55 if tiled else 1.65) * scale
    normal = np.stack((-dx * strength, -dy * strength, np.ones_like(dx)), axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    rgb = np.rint((normal * .5 + .5) * 255).astype(np.uint8)
    if height_range:
        alpha = np.rint((.78 + height * height_range) * 255).astype(np.uint8)
        rgb = np.dstack((rgb, alpha))

    # RMO: broad dielectric highlights, zero metalness, and slight occlusion
    # in recesses. Retain open-surface ambient light.
    roughness = np.clip(.83 - .13 * height, .73, .94)
    occlusion = 1 - .22 * np.clip(-height, 0, .65)
    packed = np.stack((roughness, np.zeros_like(height), occlusion), axis=-1)
    return Image.fromarray(rgb), Image.fromarray(np.rint(255 * packed).astype(np.uint8))


def write_image(pack, name, image):
    data = BytesIO()
    image.save(data, format="PNG", optimize=True)
    member = ZipInfo(name)
    member.compress_type = ZIP_DEFLATED
    pack.writestr(member, data.getvalue())


def build(base, output):
    paths = sorted(base.glob("*.pk3"), key=lambda path: path.name.casefold())
    if not paths:
        raise ValueError(f"No PK3 files found in {base}")
    with ExitStack() as stack:
        archives = [stack.enter_context(ZipFile(path)) for path in paths]
        maps = [
            (name, height_range, material_maps(diffuse_image(archives, name), tiled, height_range))
            for name, (tiled, height_range) in MATERIALS.items()
        ]
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w") as pack:
        for name, height_range, (normal, rmo) in maps:
            write_image(pack, name + ("_nh.png" if height_range else "_n.png"), normal)
            write_image(pack, name + "_rmo.png", rmo)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path, help="directory containing the installed base PK3s")
    parser.add_argument("output", type=Path, help="destination PK3, e.g. zzzz_rend2_yavin_bark.pk3")
    args = parser.parse_args()
    try:
        build(args.base, args.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"{len(MATERIALS)} opaque bark materials written to {args.output}")


if __name__ == "__main__":
    main()
