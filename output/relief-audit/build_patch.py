"""Build the verified relief additions and the optional height trial for this install."""
import argparse
from contextlib import ExitStack
import csv
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_STORED

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

# The inventory module shares the basename of an older helper that it imports.
# Execute it under a distinct name so both modules can resolve their imports.
import runpy
ROOT = Path(__file__).resolve().parent
inventory = runpy.run_path(str(ROOT/'audit.py'))
from build_relief import from_normals, synthesize


MAIN = 'zzzzzz_rend2_relief_additions.pk3'
TRIAL = 'zzzzzzz_rend2_relief_height_trial.pk3'
PRIMARY_HEIGHT = {
    'textures/vjun/vent2': ('columns', .69),
    'textures/vjun/vent': ('rows', .73),
    'textures/desert/vent_tube': ('panel_joints', .42),
    'textures/rail/large_vent': ('rows', .67),
    'textures/rail/large_vent_panel': ('seams', .57),
}
NORMAL = {
    'textures/cairn/vdoor': ('machined', .74),
    'models/players/jedi_tf/head_02': ('skin', .41),
    'textures/kejim/mp_barrel': ('machined', .49),
    'models/map_objects/rail/chair': ('cloth', .38),
    'textures/doomgiver/deathcon2a': ('machined', .32),
}
TRIAL_HEIGHT = {
    'textures/hoth/h_basicwall_2': ('rows', .44),
    'textures/hoth/floorpanel_02': ('panel_joints', .32),
    'textures/quicktrip/qt_wall2': ('stone', .43),
    'textures/cairn/vdoor': ('painted', .33),
    'textures/desert/concrete_wall_tall_vent': ('seams', .38),
    'textures/desert/vent_plate': ('seams', .37),
    'textures/korriban/door': ('coated', .27),
    'textures/vjun/vader_floor': ('coated', .30),
    'textures/factory/basewall_vent': ('coated', .31),
    'textures/rift/basewall_ornate': ('coated', .31),
    'textures/rift/basepiller': ('coated', .28),
    'textures/rift/thin_trim2': ('coated', .27),
    'textures/cairn/wall02_reactor': ('coated', .29),
    'textures/hoth/blast_panel4': ('coated', .27),
    'textures/rocky_ruins/grate_light': ('lit_grille', .29),
    'models/map_objects/factory/vent': ('atlas', .27),
    'models/map_objects/desert/vent': ('atlas', .29),
}
BOXES = {
    'textures/desert/concrete_wall_tall_vent': (.12, .20, .88, .36),
    'models/map_objects/factory/vent': (.05, .58, .37, .96),
    'models/map_objects/desert/vent': (.04, .71, .57, .97),
}
PANEL_JOINTS = {
    'textures/desert/vent_tube': ((0, .25, .50, .75), (0, .052, .151, .850, .954)),
    'textures/hoth/floorpanel_02': ((.001, .496, .993), (0, .495)),
}


def image(files, name):
    with Image.open(BytesIO(inventory['payload'](files[name]))) as src:
        return src.copy()


def load(files, location):
    return image(files, location.split(':', 1)[1])


def resize(src, cap):
    src = src.convert('RGB')
    src.thumbnail((cap, cap), Image.Resampling.LANCZOS)
    return src


def blur(field, radius, wrap):
    size = int(np.ceil(3*radius)) if wrap else 0
    pad = np.pad(field, size, mode='wrap') if size else field
    data = Image.fromarray(np.rint(np.clip(pad, 0, 1)*255).astype(np.uint8))
    smooth = np.asarray(data.filter(ImageFilter.GaussianBlur(radius)), dtype=np.float32)/255
    return smooth[size:-size, size:-size] if size else smooth


def unit(field, tails=(.03, .97)):
    low, high = np.quantile(field, tails)
    return ((field-low)/max(high-low, 1e-6)).clip(0, 1)


def colors(src):
    return np.asarray(src.convert('RGB'), dtype=np.float32)/255


def neutral_luminance(src, wrap):
    rgb = colors(src)
    signal = rgb @ np.array([.25, .63, .12], dtype=np.float32)
    red, green, blue = rgb.transpose(2, 0, 1)
    yellow = ((np.minimum(red, green)-blue-.085)*7).clip(0, 1)
    envelope = blur(1-yellow, 5, wrap)
    clean = blur(signal*(1-yellow), 5, wrap)/np.maximum(envelope, .07)
    return signal*(1-yellow) + clean.clip(0, 1)*yellow


def smoothstep(x):
    x = np.clip(x, 0, 1)
    return x*x*(3-2*x)


def box(shape, limits, feather=.025):
    h, w = shape
    y, x = np.mgrid[:h, :w]
    x, y = (x+.5)/w, (y+.5)/h
    x0, y0, x1, y1 = limits
    distance = np.minimum(np.minimum(x-x0, x1-x), np.minimum(y-y0, y1-y))
    return smoothstep(distance/feather)


def joint_profile(points, size, half_width):
    uv = (np.arange(size)+.5)/size
    distance = np.min([np.abs((uv-point+.5) % 1-.5) for point in points], axis=0)
    return 1-smoothstep((distance-half_width*.30)/half_width)


def new_normal(src, key, spec):
    profile, strength = spec
    src = resize(src, 1024)
    if key == 'textures/cairn/vdoor':
        luma = neutral_luminance(src, False)
        src = Image.fromarray(np.rint(luma*255).astype(np.uint8)).convert('RGB')
    base, _ = synthesize(src.convert('RGBA'), profile, False, False, False, None)
    if base is None:
        raise ValueError(f'No structural normal signal for {key}')
    vector = (colors(base)*255-128)/127
    vector[:, :, :2] *= strength
    if key in {'models/players/jedi_tf/head_02', 'models/map_objects/rail/chair',
               'textures/doomgiver/deathcon2a'}:
        # Reduce UV-border artefacts and keep specular highlights on props shallow.
        fade = box(vector.shape[:2], (.005, .005, .995, .995), .017)
        vector[:, :, :2] *= fade[:, :, None]
    vector /= np.maximum(np.linalg.norm(vector, axis=2, keepdims=True), .01)
    return Image.fromarray(np.rint(vector*127+128).clip(0, 255).astype(np.uint8))


def height_map(src, normal, key, mode, amplitude, files):
    wrap = mode != 'atlas' and key not in BOXES
    lum = neutral_luminance(src, wrap).astype(np.float32)
    scale = min(src.size)
    local = blur(lum, max(.7, scale/300), wrap)
    mid = blur(lum, max(1.5, scale/100), wrap)
    wide = blur(lum, max(4, scale/23), wrap)
    integrated = unit(from_normals(np.asarray(normal)))
    if mode == 'panel_joints':
        xs, ys = PANEL_JOINTS[key]
        on_x = joint_profile(xs, src.width, .007)
        on_y = joint_profile(ys, src.height, .010)
        # Positions follow the straight edges in the existing normal texture.
        # Max combines intersections without cutting an extra-deep hole in them.
        depth = np.maximum(on_x[None, :], on_y[:, None])
    elif mode in {'rows', 'columns'}:
        # Extruded louvers retain a uniform profile along the length of each slat.
        axis = 1 if mode == 'rows' else 0
        color_profile = unit(np.median(.80*local+.20*mid-.36*wide, axis=axis, keepdims=True))
        shade_profile = unit(np.median(integrated, axis=axis, keepdims=True))
        field = .68*color_profile + .27*shade_profile + .05*integrated
    elif mode == 'stone':
        field = .48*integrated + .52*unit(mid-.66*wide)
    elif mode in {'coated', 'painted'}:
        field = .76*integrated + .24*unit(local-wide)
    elif mode == 'atlas':
        # Existing atlas normals can contain broad high-poly slopes at UV islands.
        # Recess just the shaft inside the marked low relief region.
        field = .85*unit(.65*local+.35*mid) + .15*integrated
    else:
        # Retain the authored shape and favour dark narrow joints over light streaks.
        seams = unit(np.minimum(.70*(local-mid)+.30*(mid-wide), 0), (.02, .85))
        field = .64*integrated + .36*seams
    # Stored alpha is height. Rend2 inverts it to depth. Keep the top plane at 255.
    if mode != 'panel_joints':
        depth = 1-unit(field, (.06, .94))
    if key in BOXES:
        if mode != 'atlas':
            depth = .78*(1-unit(.7*local+.3*mid)) + .22*depth
        depth *= box(depth.shape, BOXES[key])
    if mode == 'lit_grille':
        glow_src = inventory['find_image'](files, key+'_glw')
        if not glow_src:
            raise ValueError('Missing grate_light glow mask')
        glow = load(files, inventory['location'](glow_src)).convert('L')
        glow = np.asarray(glow.resize(src.size, Image.Resampling.LANCZOS), dtype=np.float32)/255
        depth *= 1-smoothstep((blur(glow, 2.5, True)-.025)*4)
    alpha = np.rint(255*(1-amplitude*depth)).clip(0, 255).astype(np.uint8)
    if np.ptp(alpha) < 12 or alpha.std() < 1.6:
        raise ValueError(f'Insufficient height variation for {key}: {alpha.std():.2f}')
    return Image.fromarray(np.dstack((np.asarray(normal), alpha)))


def encode(src):
    stream = BytesIO()
    src.save(stream, format='PNG', compress_level=4)
    return stream.getvalue()


def put(archive, path, src):
    entry = ZipInfo(path, (2026, 12, 14, 0, 0, 0))
    archive.writestr(entry, encode(src), compress_type=ZIP_STORED)


def thumbnail(image, size):
    image = image.convert('RGB')
    image.thumbnail(size, Image.Resampling.LANCZOS)
    return image


def previews(rows, destination):
    out = Image.new('RGB', (1140, ((len(rows)+2)//3)*148), '#242528')
    draw = ImageDraw.Draw(out)
    for i, (key, src, packed) in enumerate(rows):
        x, y = (i%3)*380, (i//3)*148
        draw.text((x+6, y+5), key.split('/')[-2]+'/'+key.split('/')[-1], fill='white')
        a = thumbnail(src, (180, 119))
        if packed.mode == 'RGBA':
            height = np.asarray(packed.getchannel('A'), dtype=np.float32)
            b = Image.fromarray(np.rint(unit(height)*255).astype(np.uint8))
        else:
            b = packed
        out.paste(a, (x+6, y+21))
        out.paste(thumbnail(b, (180, 119)), (x+192, y+21))
    out.save(destination, quality=92)


def build(base, dest):
    dest.mkdir(parents=True, exist_ok=True)
    with (ROOT/'queue.tsv').open(encoding='utf-8-sig', newline='') as stream:
        audit_rows = list(csv.DictReader(stream, dialect='excel-tab'))
    rows = {r['texture']: r for r in reversed(audit_rows) if r['normal'] != 'check_binding'}
    records, review = [], []
    made_normals = {}
    with ExitStack() as stack:
        files, _, _ = inventory['entries'](base, stack)
        for archive_name, heights in ((MAIN, PRIMARY_HEIGHT), (TRIAL, TRIAL_HEIGHT)):
            with ZipFile(dest/archive_name, 'w') as archive:
                if archive_name == MAIN:
                    for key, spec in NORMAL.items():
                        src = load(files, rows[key]['color_file'])
                        result = new_normal(src, key, spec)
                        made_normals[key] = result
                        path = key+'_n.png'
                        put(archive, path, result)
                        review.append((key, src, result))
                        records.append(dict(archive=archive_name, path=path, method=spec[0],
                                            source=rows[key]['color_file'], size=result.size))
                for key, spec in heights.items():
                    row = rows[key]
                    original = made_normals.get(key)
                    if original is None:
                        original = load(files, row['normal_file'])
                    normal = resize(original, 1024)
                    src = load(files, row['color_file']).convert('RGB').resize(normal.size, Image.Resampling.LANCZOS)
                    result = height_map(src, normal, key, *spec, files)
                    path = key+'_nh.png'
                    put(archive, path, result)
                    review.append((key, src, result))
                    channel = np.asarray(result.getchannel('A'))
                    records.append(dict(archive=archive_name, path=path, method=spec[0],
                                        source=row['color_file'], normal=row['normal_file'] or key+'_n.png',
                                        rgb_preserved=normal.size == original.size, size=result.size,
                                        alpha_range=[int(channel.min()), int(channel.max())],
                                        alpha_sigma=round(float(channel.std()), 2)))
    previews(review[:len(NORMAL)+len(PRIMARY_HEIGHT)], dest/'main-preview.jpg')
    previews(review[len(NORMAL)+len(PRIMARY_HEIGHT):], dest/'trial-preview.jpg')
    (dest/'manifest.json').write_text(json.dumps(records, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('--out', type=Path, default=ROOT/'patch')
    args = parser.parse_args()
    build(args.base.resolve(), args.out.resolve())
