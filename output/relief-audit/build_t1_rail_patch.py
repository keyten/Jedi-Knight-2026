"""Build and verify the t1_rail material overrides from the installed resources."""
import argparse
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from build_patch import ROOT, blur, colors, inventory, load, put, smoothstep
from build_normal_rework import fine_slopes, pack_normal, slope_from_height, tiled_delta


PACKAGE = 'zzzzzzzzz_rend2_t1_rail_relief.pk3'
PREFIX = 'textures/rail/'
SCRIPT = 'shaders/rail_roof.mtr'
FLOOR_JOINTS = (
    ((122, 68, 165), (371, 165, 335), (343, 383, 444), (418, 0, 383), (418, 444, 510)),
    ((68, 0, 122), (68, 418, 510), (165, 0, 510), (335, 0, 371),
     (335, 418, 510), (383, 343, 418), (444, 0, 510)),
)
TRAIN_JOINTS = (
    ((191, 126, 447), (254, 126, 447), (319, 0, 126)),
    ((126, 0, 510), (319, 254, 510), (447, 0, 510), (0, 0, 510)),
)
SCREEN_SHAPES = {
    'rail_console2': (
        ((57, 51), (450, 51), (450, 321), (440, 347), (421, 368), (398, 389),
         (367, 405), (331, 420), (295, 427), (255, 430), (215, 426), (174, 420),
         (135, 407), (107, 390), (84, 370), (66, 347), (57, 320)),
    ),
    'rail_console_large': (
        ((65, 34), (228, 34), (228, 187), (143, 187), (143, 255), (96, 255), (64, 193)),
        ((283, 34), (445, 34), (447, 194), (416, 255), (368, 255), (368, 187), (283, 187)),
    ),
}


class Profiles:
    """Build smooth recesses on a 510-unit reference texture, wrapping at tile edges."""

    def __init__(self, size):
        w, h = size
        self.x = (np.arange(w, dtype=np.float32)[None, :]+.5)*510/w
        self.y = (np.arange(h, dtype=np.float32)[:, None]+.5)*510/h
        self.field = np.zeros((h, w), dtype=np.float32)

    def joint(self, horizontal, at, start, end, width, depth=1):
        cross, along = (self.y, self.x) if horizontal else (self.x, self.y)
        radial = np.abs(tiled_delta(cross, at))
        overrun = np.maximum(np.abs(tiled_delta(along, (start+end)/2))-(end-start)/2, 0)
        groove = 1-smoothstep((np.hypot(radial, overrun)-width*.22)/width)
        np.maximum(self.field, groove*depth, out=self.field)

    def joints(self, lines, width, depth=1):
        for horizontal, segments in zip((True, False), lines):
            for at, start, end in segments:
                self.joint(horizontal, at, start, end, width, depth)

    def outline(self, x0, y0, x1, y1, width, depth=1):
        self.joints((((y0, x0, x1), (y1, x0, x1)), ((x0, y0, y1), (x1, y0, y1))),
                    width, depth)

    def inset(self, x0, y0, x1, y1, width, depth=1):
        distance = np.minimum(np.minimum(self.x-x0, x1-self.x), np.minimum(self.y-y0, y1-self.y))
        np.maximum(self.field, smoothstep(distance/width)*depth, out=self.field)

    def ring(self, x, y, radius, width, depth):
        dist = np.abs(np.hypot(tiled_delta(self.x, x), tiled_delta(self.y, y))-radius)
        np.maximum(self.field, (1-smoothstep(dist/width))*depth, out=self.field)


def source(files, name, suffix=''):
    item = inventory['find_image'](files, PREFIX+name+suffix)
    if not item:
        raise ValueError(f'Cannot find {PREFIX+name+suffix}')
    path = inventory['location'](item)
    return load(files, path), path


def inherited_slopes(img):
    normal = (colors(img)*255-128)/127
    return normal[:, :, :2]/np.maximum(normal[:, :, 2:3], .45)


def new_normal(src, depth, strength, grain, old=None):
    carved = slope_from_height(-depth*strength)
    edged = smoothstep(np.linalg.norm(carved, axis=2, keepdims=True)*4.5)
    slope = carved + fine_slopes(src, False, grain)*(1-.83*edged)
    if old is not None:
        slope += old*(.72-.52*edged)
    length = np.linalg.norm(slope, axis=2, keepdims=True)
    slope *= np.minimum(1, .78/np.maximum(length, .001))
    return pack_normal(slope)


def with_height(normal, depth, amplitude):
    alpha = np.rint(255*(1-amplitude*np.clip(depth, 0, 1))).astype(np.uint8)
    return Image.fromarray(np.dstack((np.asarray(normal.convert('RGB')), alpha)))


def vent_surfaces(files):
    name = 'vent_panel'
    src, color = source(files, name)
    glow, glow_path = source(files, name, '_glow')
    profiles = Profiles(src.size)
    for area in ((7, 131, 249, 439), (257, 131, 502, 439), (7, 448, 503, 472),
                 (7, 479, 503, 502), (15, 11, 492, 129)):
        profiles.outline(*area, 2.4)
    for y in (153, 265, 390):
        for x in (12, 187, 264, 439):
            profiles.outline(x, y, x+58, y+25, 1.4, .61)
            profiles.inset(x+2, y+3, x+18, y+10, 2, .42)
    for x in (77, 192, 320, 430):
        profiles.ring(x, 72, 42, 3, .75)
    # Taper height and any new normal near the light image, including the halo
    # around each fan hub. The light stage remains registered at zero offset.
    glow_pixels = np.asarray(glow.convert('L').resize(src.size, Image.Resampling.LANCZOS), dtype=np.float32)/255
    protection = 1-smoothstep((blur(glow_pixels, 9, False)-.007)*12)
    for x in (77, 192, 320, 430):
        d = np.hypot(profiles.x-x, profiles.y-72)
        protection *= smoothstep((d-29)/9)
    depth = profiles.field*protection
    normal = new_normal(src, depth, .93, 3.7)
    return normal, with_height(normal, depth, .22), [color, glow_path]


def floor_surfaces(files):
    src, color = source(files, 'rail_floor')
    profiles = Profiles(src.size)
    profiles.joints(FLOOR_JOINTS, 2.55)
    normal = new_normal(src, profiles.field, 1.16, 2.4)
    # Keep the background at the top plane. Use a softer derivative for displacement
    # than for lighting so the seams read without spreading noise across the panels.
    depth = blur(profiles.field, 1.2, True)
    return normal, with_height(normal, depth, .13), [color]


def train_surface(files):
    src, color = source(files, 'trainbasic1')
    old, previous = source(files, 'trainbasic1', '_n')
    profiles = Profiles(src.size)
    profiles.joints(TRAIN_JOINTS, 1.95)
    normal = new_normal(src, profiles.field, 1.08, 3.1, inherited_slopes(old))
    return normal, [color, previous]


def trim_surface(files):
    old, path = source(files, 'railtrim2', '_n')
    profiles = Profiles(old.size)
    profiles.inset(-7, 109, 176, 392, 7, .84)
    profiles.inset(318, 109, 517, 392, 7, .84)
    for x in (193, 302):
        for y in (94, 419):
            profiles.ring(x, y, 7, 2, .55)
    return with_height(old, profiles.field, .145), [path]


def console_surface(files, name):
    normal, path = source(files, name, '_n')
    width, height = normal.size
    mask = Image.new('L', normal.size)
    draw = ImageDraw.Draw(mask)
    for shell in SCREEN_SHAPES[name]:
        draw.polygon([(round(x*width/510), round(y*height/510)) for x,y in shell], fill=255)
    core = np.asarray(mask.filter(ImageFilter.GaussianBlur(width/500)), dtype=np.float32)/255
    lip = np.asarray(mask.filter(ImageFilter.MaxFilter(2*round(width/203)+1))
                     .filter(ImageFilter.GaussianBlur(width/290)), dtype=np.float32)/255
    old = inherited_slopes(normal)
    slope = old*(1-.84*core[:, :, None]) + slope_from_height(-.63*lip)*(1-core[:, :, None])
    return pack_normal(slope), [path]


def soften_vents(files, name, reduction, radius):
    reference, path = source(files, name, '_nh')
    rgb = reference.convert('RGB')
    alpha = np.asarray(reference.convert('RGBA').getchannel('A'), dtype=np.float32)/255
    depth = 1-blur(alpha, radius, True)
    return with_height(rgb, depth, reduction), [path]


def walkway_override(files):
    previous, path = source(files, 'rail_walkway', '_nh')
    raw = inventory['payload'](files[SCRIPT])
    block = rb'(^[ \t]*textures/rail/rail_walkway\s*\{.*?^\})'
    replacement = rb'\g<1>normalMap textures/rail/rail_walkway_n'
    def replace(match):
        mat = match[0]
        mat, bindings = re.subn(rb'([ \t]+)normalHeightMap\s+textures/rail/rail_walkway_nh', replacement, mat)
        mat, depths = re.subn(rb'(?m)^[ \t]*parallaxDepth[ \t]+0\.03[ \t]*\r?\n', b'', mat)
        if bindings != 1 or depths != 1:
            raise ValueError('Unexpected rail_walkway material definition')
        return mat
    script, matches = re.subn(block, replace, raw, flags=re.M|re.S)
    if matches != 1:
        raise ValueError('Expected one rail_walkway shader')
    floors = rb'(^[ \t]*textures/rail/rail_floor(?:_noclip)?\s*\{.*?^\})'

    def keep_ordinary_pom(match):
        mat = match[0]
        # A fully opaque base image passes this alpha test everywhere. It makes
        # Rend2 keep ordinary POM but omit the noisy adaptive silhouette shell.
        directive = rb'(?m)^([ \t]+)map[ \t]+textures/rail/rail_floor([ \t]*)(\r?\n)'
        value = rb'\g<1>map textures/rail/rail_floor.jpg\g<2>\g<3>\g<1>alphaFunc GE128\g<3>'
        mat, count = re.subn(directive, value, mat)
        if count != 1:
            raise ValueError('Unexpected rail_floor diffuse stage')
        return mat

    floor_color = inventory['find_image'](files, PREFIX+'rail_floor', PREFIX+'rail_floor.jpg')
    if floor_color is None or not inventory['location'](floor_color).lower().endswith('.jpg'):
        raise ValueError('Expected an opaque JPEG for rail_floor')
    script, count = re.subn(floors, keep_ordinary_pom, script, flags=re.M|re.S)
    if count != 2:
        raise ValueError('Expected rail_floor and rail_floor_noclip shaders')
    return previous.convert('RGB'), script, [path, inventory['location'](files[SCRIPT])]


def build(base, dest):
    dest.mkdir(parents=True, exist_ok=True)
    target = dest/PACKAGE
    work = target.with_suffix('.tmp')
    records = []
    with ExitStack() as resources, ZipFile(work, 'w') as archive:
        files, _, _ = inventory['entries'](base, resources)

        def add(name, suffix, img, sources):
            path = PREFIX+name+suffix+'.png'
            put(archive, path, img)
            record = dict(path=path, size=img.size, mode=img.mode, inputs=sources)
            if img.mode == 'RGBA':
                lo, hi = img.getchannel('A').getextrema()
                if hi-lo < 10:
                    raise ValueError(f'Height too flat for {path}')
                record['alpha_range'] = [lo, hi]
            records.append(record)

        for generator, name in ((vent_surfaces, 'vent_panel'), (floor_surfaces, 'rail_floor')):
            normal, height, sources = generator(files)
            add(name, '_n', normal, sources)
            add(name, '_nh', height, sources)
        img, sources = train_surface(files)
        add('trainbasic1', '_n', img, sources)
        img, sources = trim_surface(files)
        add('railtrim2', '_nh', img, sources)
        for name in SCREEN_SHAPES:
            img, sources = console_surface(files, name)
            add(name, '_n', img, sources)
        for name, reduction, radius in (('large_vent', .61, 2.3), ('large_vent_panel', .81, 1.3)):
            img, sources = soften_vents(files, name, reduction, radius)
            add(name, '_nh', img, sources)
        img, script, sources = walkway_override(files)
        add('rail_walkway', '_n', img, sources)
        archive.writestr(SCRIPT, script, compress_type=ZIP_DEFLATED)
    with ZipFile(work) as archive:
        if archive.testzip() or set(archive.namelist()) != {SCRIPT, *(r['path'] for r in records)}:
            raise ValueError('Invalid PK3 member list or CRC')
        for item in records:
            with Image.open(BytesIO(archive.read(item['path']))) as img:
                if img.size != item['size'] or img.mode != item['mode']:
                    raise ValueError(f'Invalid PNG {item["path"]}')
                img.verify()
    work.replace(target)
    (dest/'manifest.json').write_text(json.dumps(dict(
        package=PACKAGE, sha256=sha256(target.read_bytes()).hexdigest(), shader=SCRIPT,
        images=records), indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('--out', type=Path, default=ROOT/'t1-rail'/'patch')
    args = parser.parse_args()
    build(args.base.resolve(), args.out.resolve())
