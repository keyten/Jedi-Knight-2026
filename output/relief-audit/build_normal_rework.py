"""Replace four nearly neutral normal textures with material-specific detail."""
import argparse
from contextlib import ExitStack
import csv
import hashlib
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from build_patch import ROOT, blur, colors, inventory, load, put, smoothstep


PACKAGE = 'zzzzzzzz_rend2_panel_normal_rework.pk3'
RUST = 'textures/taspir/rustmetal1'
# Traced from the effective colour images on a 510 by 510 reference tile.
# Horizontal and vertical entries are (fixed coordinate, start, end).
PANEL_LAYOUT = {
    'textures/rooftop/wall4b': {
        'horizontal': ((29, 0, 134), (29, 378, 510), (57, 134, 378),
                       (255, 0, 134), (255, 378, 510), (436, 134, 378),
                       (481, 0, 134), (481, 378, 510)),
        'vertical': ((134, 0, 510), (378, 0, 510), (18, 239, 270), (492, 239, 270)),
        'fasteners': ((145, 45), (367, 45), (145, 448), (367, 448)),
        'scale': (1.12, 1.42, 3.2),
    },
    'textures/imperial/floor': {
        'horizontal': ((49, 0, 122), (54, 172, 357), (76, 357, 406),
                       (122, 172, 510), (178, 122, 294), (255, 0, 253),
                       (255, 432, 510), (338, 74, 294), (418, 294, 510),
                       (451, 122, 294), (478, 74, 122)),
        'vertical': ((42, 255, 510), (73, 0, 49), (74, 338, 510),
                     (122, 0, 255), (122, 338, 451), (172, 0, 178),
                     (253, 178, 338), (294, 0, 54), (294, 122, 510),
                     (357, 0, 76), (406, 0, 122), (432, 122, 418)),
        'fasteners': (),
        'scale': (.79, 1.36, 2.6),
    },
    'textures/vjun/wall_garrison': {
        'horizontal': ((37, 255, 383), (37, 383, 510), (103, 0, 255),
                       (135, 255, 383), (148, 383, 510), (178, 0, 255),
                       (203, 255, 383), (256, 255, 510), (319, 0, 255),
                       (320, 383, 447), (388, 255, 510), (461, 383, 510)),
        'vertical': ((162, 0, 103), (77, 103, 178), (255, 0, 510),
                     (383, 0, 510), (350, 37, 135), (447, 320, 388)),
        'fasteners': ((9, 96), (152, 96), (88, 172), (249, 172), (9, 330),
                      (248, 330), (262, 47), (339, 47), (339, 115), (263, 246),
                      (374, 502), (392, 43), (393, 246), (479, 155),
                      (433, 328), (493, 272), (451, 392)),
        'scale': (1.06, 1.28, 3.1),
    },
}


def tiled_delta(value, position):
    return (value - position + 255) % 510 - 255


def snap_coordinate(old, coord, start, end, horizontal):
    """Use the closest corresponding directional edge in the original normal."""
    channel = 1 if horizontal else 0
    slopes = np.abs(old[:, :, channel])
    if not horizontal:
        slopes = slopes.T
    height, width = slopes.shape
    pixel = coord * height / 510
    center = round(pixel)
    left = round((start + min(7, (end-start)/5))*width/510)
    right = round((end - min(7, (end-start)/5))*width/510)
    radius = max(2, round(3*height/510))
    offsets = np.arange(-radius, radius+1)
    strength = np.mean(slopes[(center+offsets) % height, left:right], axis=1)
    # Both rims can carry a strong response. Locate their centre, weighted by proximity
    # to the colour-space trace, instead of moving the groove onto a single rim.
    weight = np.maximum(strength-.045, 0) * np.exp(-.5*(offsets/radius)**2)
    if weight.sum() < .04:
        return coord
    offset = np.average(offsets, weights=weight)
    return (center+offset)*510/height


def segment_support(old, center, horizontal):
    signal = np.abs(old[:, :, 1 if horizontal else 0])
    if not horizontal:
        signal = signal.T
    cross_size, along_size = signal.shape
    pixel = round(center*cross_size/510)
    radius = round(4.2*cross_size/510)
    sample = signal[(pixel+np.arange(-radius, radius+1)) % cross_size]
    support = smoothstep((sample.max(axis=0)-.055)/.16)
    # Propagate across tiny gaps in the existing seam without drawing a seam where the
    # traced segment crosses a face that has no corresponding line in the source.
    size = max(3, round(along_size/200) | 1)
    pixels = Image.fromarray(np.rint(support*255).astype(np.uint8)[None, :])
    widened = pixels.filter(ImageFilter.MaxFilter(size)).filter(ImageFilter.GaussianBlur(size/2))
    weight = np.asarray(widened, dtype=np.float32)/255
    return weight if horizontal else weight.T


def fastener_support(old, cx, cy):
    h, w = old.shape[:2]
    py, px = round(cy*h/510), round(cx*w/510)
    ys = (py+np.arange(-round(4*h/510), round(4*h/510)+1)) % h
    xs = (px+np.arange(-round(4*w/510), round(4*w/510)+1)) % w
    strength = np.linalg.norm(old[np.ix_(ys, xs)], axis=2).max()
    return smoothstep((strength-.10)/.25)


def panel_depth(shape, old, layout):
    h, w = shape
    y = ((np.arange(h, dtype=np.float32)+.5)*510/h)[:, None]
    x = ((np.arange(w, dtype=np.float32)+.5)*510/w)[None, :]
    depth = np.zeros(shape, dtype=np.float32)
    for horizontal, lines in ((True, layout['horizontal']), (False, layout['vertical'])):
        cross, along = (y, x) if horizontal else (x, y)
        for coord, start, end in lines:
            center = snap_coordinate(old, coord, start, end, horizontal)
            width = layout['scale'][1]
            cross_dist = np.abs(tiled_delta(cross, center))
            along_dist = np.maximum(np.abs(tiled_delta(along, (start+end)/2))-(end-start)/2, 0)
            dist = np.hypot(cross_dist, along_dist)
            joint = (1-smoothstep((dist-.26)/width))*segment_support(old, center, horizontal)
            np.maximum(depth, joint, out=depth)
    for cx, cy in layout['fasteners']:
        dist = np.hypot(tiled_delta(x, cx), tiled_delta(y, cy))
        rim = (1-smoothstep(np.abs(dist-2.7)/1.35))*.64*fastener_support(old, cx, cy)
        np.maximum(depth, rim, out=depth)
    return depth


def slope_from_height(field):
    h, w = field.shape
    gx = (np.roll(field, -1, 1)-np.roll(field, 1, 1))*w/1020
    gy = (np.roll(field, -1, 0)-np.roll(field, 1, 0))*h/1020
    return -np.stack((gx, gy), axis=2)


def fine_slopes(src, rust, target):
    rgb = colors(src)
    red, green, blue = rgb.transpose(2, 0, 1)
    lum = np.sqrt(.04+.26*red+.60*green+.14*blue)
    scale = src.width/1024
    fine = blur(lum, .74*scale, True)
    mid = blur(lum, (2.5 if rust else 2.1)*scale, True)
    broad = blur(lum, (6.3 if rust else 4.4)*scale, True)
    detail = .68*(fine-mid)+.37*(mid-broad)
    if rust:
        # Porous dark pits need locally dark structure. Colour only weights the
        # fine signal, so the outline of a broad orange stain does not create a ridge.
        oxide = smoothstep((blur(np.clip(red-blue+.12, 0, 1), 5.4*scale, True)-.10)*8)
        detail *= .55+.45*oxide
        detail += .24*np.minimum(fine-mid, 0)
    slope = slope_from_height(detail)
    p90 = np.quantile(np.linalg.norm(slope, axis=2), .90)
    return slope * (np.tan(np.deg2rad(target))/max(p90, .001))


def pack_normal(slope):
    plane = np.ones((*slope.shape[:2], 1), dtype=np.float32)
    normal = np.concatenate((slope, plane), axis=2)
    normal /= np.linalg.norm(normal, axis=2, keepdims=True)
    return Image.fromarray(np.rint(normal*127+128).clip(0, 255).astype(np.uint8))


def rework(src, previous, key):
    old = (colors(previous)*255-128)/127
    old_slope = old[:, :, :2]/np.maximum(old[:, :, 2:3], .45)
    if key == RUST:
        fine = fine_slopes(src, True, 11.4)
        slope = fine
    else:
        layout = PANEL_LAYOUT[key]
        depth, _, detail = layout['scale']
        joint = slope_from_height(-depth*panel_depth(old.shape[:2], old_slope, layout))
        fine = fine_slopes(src, False, detail)
        # Preserve most older screw and bevel detail outside the new grooves.
        edge = smoothstep(np.linalg.norm(joint, axis=2, keepdims=True)*3.4)
        slope = joint + old_slope*(.88-.64*edge) + fine*(1-.70*edge)
    length = np.linalg.norm(slope, axis=2, keepdims=True)
    slope *= np.minimum(1, np.tan(np.deg2rad(43))/np.maximum(length, .001))
    return pack_normal(slope)


def deviation(src):
    v = colors(src)*2-1
    angle = np.degrees(np.arctan2(np.linalg.norm(v[:, :, :2], axis=2), np.maximum(.001, v[:, :, 2])))
    return [round(float(q), 2) for q in np.quantile(angle, (.5, .9, .99))]


def lit_preview(source):
    rgb = (colors(source)*255-128)/127
    lights = np.asarray([[-.85, -.41, .33], [.46, .71, .34]], dtype=np.float32)
    lights /= np.linalg.norm(lights, axis=1, keepdims=True)
    left, right = (np.maximum(0, rgb @ light) for light in lights)
    spread = (.24 + .57*left + .18*right).clip(0, 1)
    return Image.fromarray(np.rint(spread*255).astype(np.uint8)).convert('RGB')


def render_preview(pictures, target):
    cell, margin = 310, 12
    canvas = Image.new('RGB', (3*cell, 4*(cell+22)), '#26282b')
    caption = ImageDraw.Draw(canvas)
    for row, (key, src, old, new) in enumerate(pictures):
        y = row*(cell+22)
        for col, (label, im) in enumerate(
            [(key, src), ('Original normal, grazing light', lit_preview(old)),
             ('Replacement normal, same light', lit_preview(new))]
        ):
            x = col*cell
            im.thumbnail((cell-2*margin, cell-2*margin), Image.Resampling.LANCZOS)
            canvas.paste(im, (x+margin, y+23))
            caption.text((x+margin, y+6), label, fill='white')
    canvas.save(target, quality=94)


def build(base, destination):
    with (ROOT/'patch'/'flatness-sample.tsv').open(encoding='utf-8-sig', newline='') as stream:
        rows = {r['texture']:r for r in csv.DictReader(stream, dialect='excel-tab')}
    destination.mkdir(parents=True, exist_ok=True)
    final = destination/PACKAGE
    temp = final.with_suffix('.tmp')
    pictures, records = [], []
    with ExitStack() as stack, ZipFile(temp, 'w') as archive:
        files, _, _ = inventory['entries'](base, stack)
        for key in (RUST, *PANEL_LAYOUT):
            row = rows[key]
            name = key+'_n.png'
            if inventory['find_image'](files, key+'_nh') or inventory['find_image'](files, key+'_n') != files[name]:
                raise ValueError(f'Unexpected existing relief image precedence for {key}')
            old = load(files, row['normal_file']).convert('RGB')
            src = load(files, row['color_file']).convert('RGB')
            if src.size != old.size:
                raise ValueError(f'Different UV texture dimensions for {key}')
            result = rework(src, old, key)
            angles = deviation(result)
            if (angles[1] < 2 or angles[2] > 44 or np.array_equal(np.asarray(old), np.asarray(result))):
                raise ValueError(f'Unexpected normal variation for {key}: {angles}')
            put(archive, name, result)
            records.append(dict(path=name, color=row['color_file'], previous=row['normal_file'],
                                size=result.size, bsp_surfaces=int(row['bsp_draws']),
                                input_degrees=deviation(old), output_degrees=angles))
            pictures.append((key, src, old, result))
    with ZipFile(temp) as archive:
        if archive.testzip() or set(archive.namelist()) != {r['path'] for r in records}:
            raise ValueError('PK3 verification failed')
        for r in records:
            with Image.open(BytesIO(archive.read(r['path']))) as im:
                if im.mode != 'RGB' or im.size != r['size']:
                    raise ValueError(f'Wrong format in {r["path"]}')
                im.verify()
    temp.replace(final)
    report = dict(package=PACKAGE, sha256=hashlib.sha256(final.read_bytes()).hexdigest(),
                  angle_percentiles=[50, 90, 99], textures=records)
    (destination/'manifest.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    render_preview(pictures, destination/'preview.jpg')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('--out', type=Path, default=ROOT/'normal-rework')
    args = parser.parse_args()
    build(args.base.resolve(), args.out.resolve())
