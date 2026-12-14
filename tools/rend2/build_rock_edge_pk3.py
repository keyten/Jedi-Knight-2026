"""Build the optional Rend2 rock edge material pack from a local JA installation."""

import argparse
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np
from PIL import Image, ImageFilter


# Natural rock and ice only. Keys are source textures; aliases are the shaders
# actually referenced by BSPs and MD3s, which can have several lighting stages.
MATERIALS = {
    "models/map_objects/desert/t_rockwall1": "",
    "models/map_objects/vjun/vj4": "models/map_objects/vjun/vj4_b textures/vjun/vj4vertexphong",
    "models/map_objects/yavin/ymix": "models/map_objects/yavin/ymix_b",
    "textures/desert/rockwall2": "",
    "textures/desert/t_rockwall1": """
        textures/desert/t_rockwall1_b textures/desert/t_rockwall1_clip
        textures/desert/t_rockwall1_clip_sm textures/desert/t_rockwall1_clip_sm2
    """,
    "textures/desert/t_rockwall2": "textures/desert/t_rockwall2_b",
    "textures/factory/outside_rock1b": "",
    "textures/h_evil/basicrocknew": "",
    "textures/h_evil/evil_rock12": "textures/korriban/korriban1_phong",
    "textures/h_evil/evil_rock13": "",
    "textures/hoth/h_basicwall": "textures/hoth/ice_phong",
    "textures/hoth/h_outground_3": """
        textures/hoth/h_outground_3_b textures/hoth/h_outground_3_clip textures/hoth/h_outground_3_phong
    """,
    "textures/hoth/rock_huge_snow": """
        textures/hoth/ice_rock_phong textures/hoth/rock_huge_snow_model textures/jnegretetest/ice_rock_phong
    """,
    "textures/jnegretetest/rock_huge_snow": "",
    "textures/korriban/os_rock": "",
    "textures/korriban/os_rock2": "",
    "textures/korriban/os_rock3": "",
    "textures/korriban/os_rockb": "",
    "textures/quicktrip/rock_sandstone": "",
    "textures/rift/blackrock2": "",
    "textures/rift/rock3": "",
    "textures/taspir/taspir_rock2": "",
    "textures/taspir/taspir_rock5": "",
    "textures/vjun/o_ground2": "textures/vjun/rocky_phong",
    "textures/yavin/brock1": "",
    "textures/yavin/darkrock": "",
    "textures/yavin/rock3": "",
    "textures/yavin/rockmossy": "",
    "textures/yavin/rockwall": "",
    "textures/yavin/s_rock4": "",
    "textures/yavin/streakshale": "",
}


def find(files, name):
    for extension in ("png", "tga", "jpg", "jpeg"):
        key = f"{name}.{extension}"
        if key in files:
            archive, member = files[key]
            with Image.open(BytesIO(archive.read(member))) as image:
                return image.convert("RGBA")
    return None


def blur(channel, radius, tiled):
    margin = round(radius * 4) + 1
    mode = "wrap" if tiled else "edge"
    padded = Image.fromarray(np.pad(channel, margin, mode=mode))
    height, width = channel.shape
    blurred = padded.filter(ImageFilter.GaussianBlur(radius))
    return np.asarray(blurred.crop((margin, margin, margin + width, margin + height)), dtype=np.float32)


def normalized(field):
    low, high = np.quantile(field, (.03, .97))
    return np.clip((field - low) / max(high - low, 1.0), 0, 1)


def silhouette_height(diffuse, authored, tiled):
    diffuse.thumbnail((512, 512), Image.Resampling.LANCZOS)
    rgb = np.asarray(diffuse.convert("RGB"), dtype=np.float32)
    luminance = rgb @ np.array([0.25, 0.64, 0.11])
    grey = np.rint(165 * np.log1p(luminance / 29) / np.log1p(255 / 29)).astype(np.uint8)
    unit = max(0.65, min(diffuse.size) / 256)
    fine, facets, bake = (blur(grey, radius * unit, tiled) for radius in (1.2, 4.6, 20))
    # Preserve local seams and facets. Remove broad baked lighting and tiny
    # grain that would otherwise alias as the silhouette moves.
    ridge = normalized(.38 * (fine - facets) + .86 * (facets - bake))
    if authored is not None:
        alpha = np.asarray(authored.getchannel("A").resize(diffuse.size, Image.Resampling.LANCZOS))
        if alpha.std() >= 2.0:
            ridge = .60 * ridge + .40 * normalized(blur(255 - alpha, 1.0 * unit, tiled))
    height = np.rint(255 * (.08 + .89 * normalized(255 * ridge))).astype(np.uint8)
    data = BytesIO()
    Image.fromarray(height).convert("RGB").save(data, format="PNG", optimize=True)
    return data.getvalue()


def write(archive, name, data):
    entry = ZipInfo(name, (2026, 12, 14, 0, 0, 0))
    entry.compress_type = ZIP_DEFLATED
    archive.writestr(entry, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path, help="directory containing GameData/base PK3s")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    manifest = []
    missing = []
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        files = {}
        for path in sorted(args.base.glob("*.pk3"), key=lambda p: p.name.casefold()):
            archive = stack.enter_context(ZipFile(path))
            files.update((name.casefold(), (archive, name)) for name in archive.namelist())
        out = stack.enter_context(ZipFile(args.output, "w"))
        for name, aliases in MATERIALS.items():
            diffuse = find(files, name)
            if diffuse is None:
                missing.append(name)
                continue
            authored = find(files, name + "_nh")
            field = "textures/rockedge/" + name.split("/", 1)[1].replace("/", "_") + ".png"
            # h_basicwall is also used on constructed walls. Only opt in the
            # ice surface that uses it, leaving the unrelated shader alone.
            shaders = aliases.split()
            if name != "textures/hoth/h_basicwall":
                shaders.insert(0, name)
            for shader in shaders:
                manifest.append(f"{shader} {field}\n")
            write(out, field, silhouette_height(diffuse, authored, name.startswith("textures/")))
        if not manifest:
            raise SystemExit("No rock textures found. Provide a directory containing the JA data PK3s.")
        write(out, "render/rock_pixel_edges.txt", "".join(sorted(manifest)))
        write(out, "rock-pixel.cfg", """seta r_rockGeometry 0
seta r_ext_framebuffer_multisample 0
seta r_reliefMapping 0
seta r_rockEdge 1
seta r_rockEdgeWidth 8
seta r_rockEdgeContrast 3.5
seta r_rockEdgeSharpness 2
vid_restart
""")
    print(f"{len(MATERIALS) - len(missing)} height images, {len(manifest)} material entries")
    if missing:
        print("Unavailable source textures:", ", ".join(missing))


if __name__ == "__main__":
    main()
