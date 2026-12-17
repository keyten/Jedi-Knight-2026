"""Build the Vjun texture and ordinary-POM overrides from the installed assets."""
import argparse
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np
from PIL import Image

from build_patch import ROOT, blur, inventory, load, put, smoothstep
from build_t1_rail_patch import Profiles, inherited_slopes, new_normal, with_height


PACKAGE = 'zzzzzzzzzz_rend2_vjun1_relief.pk3'
SCRIPT = 'shaders/vjun1_relief_fix.shader'
# Traced against the installed colour images on a 510 by 510 reference tile.
LAYOUTS = {
    'vjun/o_floor1': (
        ((126, 22, 208), (193, 23, 208), (352, 8, 324), (398, 326, 488), (289, 388, 489)),
        ((9, 215, 485), (22, 129, 192), (207, 7, 192), (369, 8, 273),
         (325, 351, 491), (202, 353, 486), (38, 354, 487), (490, 291, 337)),
        ((207, 192, 344, 327), (344, 327, 387, 288), (344, 327, 325, 351)),
        2.35, 1.08, 2.5, .14,
    ),
    'vjun/o_wall1': (
        ((63, 34, 473), (151, 76, 438), (354, 74, 438), (446, 32, 475)),
        ((33, 0, 510), (471, 0, 510)),
        ((49, 164, 76, 151), (437, 151, 460, 165), (50, 341, 74, 354), (437, 354, 460, 340)),
        3.0, 1.32, 3.0, .24,
    ),
    'vjun/o_wall4': (
        ((43, 0, 147), (43, 364, 510), (73, 157, 351), (207, 155, 354),
         (309, 10, 147), (308, 365, 510), (379, 156, 319), (369, 327, 352)),
        ((153, 0, 510), (356, 0, 510), (216, 74, 197), (40, 308, 510)),
        ((319, 379, 327, 368), (327, 368, 351, 347)),
        3.3, 1.22, 2.8, .22,
    ),
    'vjun/hangerwall': (
        ((64, 34, 470), (447, 34, 470), (53, 23, 46), (76, 23, 46),
         (53, 459, 484), (76, 459, 484), (435, 23, 46), (459, 459, 484)),
        ((32, 0, 153), (32, 358, 510), (467, 0, 152), (467, 358, 510)),
        ((32, 153, 46, 171), (46, 171, 46, 342), (46, 342, 32, 358),
         (467, 152, 480, 171), (480, 171, 480, 343), (480, 343, 467, 358)),
        2.0, .83, 1.9, 0,
    ),
    'imperial/wall_set2_e': (
        ((138, 22, 485), (147, 22, 485), (246, 23, 485), (359, 22, 485),
         (368, 22, 485), (450, 118, 485), (72, 377, 484), (184, 22, 209)),
        ((22, 12, 495), (485, 12, 495), (132, 12, 139),
         (207, 148, 245), (263, 246, 358), (328, 368, 432), (118, 369, 450)),
        (), 1.7, .88, 2.0, 0,
    ),
    'vjun/wall17': ((), (), (), 1.65, .67, 1.65, 0),
    'vjun/brace': (
        ((13, 137, 318),), ((118, 0, 510), (320, 182, 510), (378, 0, 510)),
        ((131, 88, 317, 182), (320, 393, 374, 421)), 2.2, .73, 1.85, 0,
    ),
}
EXISTING_ORDINARY = ('vjun/wall18', 'vjun/light_vjunamber2')


def source(files, name, suffix=''):
    stem = 'textures/'+name+suffix
    item = inventory['find_image'](files, stem)
    if not item:
        raise ValueError(f'Missing source image {stem}')
    where = inventory['location'](item)
    return load(files, where), where


def diagonal(profile, x0, y0, x1, y1, width):
    dx, dy = x1-x0, y1-y0
    px, py = profile.x-x0, profile.y-y0
    along = ((px*dx+py*dy)/(dx*dx+dy*dy)).clip(0, 1)
    dist = np.hypot(px-along*dx, py-along*dy)
    depth = 1-smoothstep((dist-width*.22)/width)
    np.maximum(profile.field, depth, out=profile.field)


def surfaces(files, name, layout):
    color, color_path = source(files, name)
    previous, normal_path = source(files, name, '_n')
    previous = previous.convert('RGB').resize(color.size, Image.Resampling.LANCZOS)
    rows, cols, diagonals, width, strength, detail, amplitude = layout
    profile = Profiles(color.size)
    profile.joints((rows, cols), width)
    for x0,y0,x1,y1 in diagonals:
        diagonal(profile,x0,y0,x1,y1,width)
    if name == 'vjun/wall17':
        for area in ((20, 104, 150, 303), (20, 317, 151, 472), (189, 97, 325, 490),
                     (365, 105, 493, 302), (365, 317, 493, 473)):
            profile.outline(*area, width)
    normal = new_normal(color, profile.field, strength, detail, inherited_slopes(previous))
    height = None
    if amplitude:
        height = with_height(normal, blur(profile.field,max(.7,color.width/1024),True),amplitude)
    return normal, height, [color_path,normal_path]


def ordinary_shader(files, name):
    base = 'textures/'+name
    jpg = inventory['find_image'](files, base, base+'.jpg')
    if not jpg or not inventory['location'](jpg).lower().endswith('.jpg'):
        raise ValueError(f'Expected an opaque JPEG for {base}')
    return f"""{base}
{{
    pomOrdinary
    {{
        map $lightmap
    }}
    {{
        map {base}.jpg
        normalHeightMap {base}_nh
        blendFunc GL_DST_COLOR GL_ZERO
    }}
}}
"""


def build(base, dest):
    target = dest/PACKAGE
    work = target.with_suffix('.tmp')
    dest.mkdir(parents=True, exist_ok=True)
    records, shaders = [], []
    with ExitStack() as opened, ZipFile(work, 'w') as archive:
        files, _, _ = inventory['entries'](base, opened)
        definitions = inventory['definitions'](files)

        def add(name, suffix, img, sources):
            key = 'textures/'+name+suffix+'.png'
            row = dict(path=key,size=img.size,mode=img.mode,inputs=sources)
            if img.mode == 'RGBA':
                row['alpha_range'] = img.getchannel('A').getextrema()
                if row['alpha_range'][1]-row['alpha_range'][0] < 12:
                    raise ValueError(f'Height too flat for {key}')
            records.append(row)
            put(archive,key,img)

        def ordinary(name):
            if 'textures/'+name in definitions:
                raise ValueError(f'An existing explicit material owns {name}')
            shaders.append(ordinary_shader(files,name))

        for name,layout in LAYOUTS.items():
            normal,height,sources = surfaces(files,name,layout)
            add(name,'_n',normal,sources)
            if height is not None:
                add(name,'_nh',height,sources)
                ordinary(name)
        for name in EXISTING_ORDINARY:
            source(files,name,'_nh')
            ordinary(name)
        member = ZipInfo(SCRIPT, (2026,12,14,0,0,0))
        archive.writestr(member, '\n'.join(shaders).encode('ascii'),compress_type=ZIP_DEFLATED)
    with ZipFile(work) as archive:
        if archive.testzip() or set(archive.namelist()) != {SCRIPT, *(r['path'] for r in records)}:
            raise ValueError('PK3 member list or CRC mismatch')
        for row in records:
            with Image.open(BytesIO(archive.read(row['path']))) as img:
                if img.mode != row['mode'] or img.size != row['size']:
                    raise ValueError(f'Map format mismatch: {row["path"]}')
                img.verify()
    work.replace(target)
    (dest/'manifest.json').write_text(json.dumps(dict(
        package=PACKAGE,sha256=sha256(target.read_bytes()).hexdigest(),images=records,
        shader=SCRIPT,ordinary_pom=[x.splitlines()[0] for x in shaders],
        original_height_kept=['textures/'+n for n in EXISTING_ORDINARY]),indent=2)+'\n',encoding='utf8')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('base',type=Path)
    cli.add_argument('--out',type=Path,default=ROOT/'vjun1'/'patch')
    args = cli.parse_args()
    build(args.base.resolve(),args.out.resolve())
