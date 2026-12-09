"""Verify the SSS photo controls on classified vegetation, not its background."""
import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageChops, ImageFilter


def verify_pair(directory, stem, subject):
    images = {part: Image.open(directory / (stem + '-' + part + '.tga')).convert('RGB')
              for part in ('before', 'after', 'repeat', 'classification')}
    assert all(im.size == (1920, 1080) for im in images.values()), 'Expected native Full HD'
    assert ImageChops.difference(images['before'], images['repeat']).getbbox() is None, 'Scene moved between controls'
    before, after, debug = [np.asarray(images[x]).astype(np.float32) for x in ('before', 'after', 'classification')]
    red, green, blue = debug.transpose(2, 0, 1)
    if subject == 'grass':
        mask = (green > red + 15) & (blue > red + 15)
    elif subject == 'ferns':
        mask = (red > green + 15) & (green > blue + 40)
    else:
        mask = (green > red + 15) & (green > blue + 15)
    mask &= np.max(np.abs(debug - before), axis=2) > 40
    mask = np.asarray(Image.fromarray(mask.astype('uint8') * 255).filter(ImageFilter.MinFilter(7))) > 0
    assert mask.sum() >= 1000, (subject, 'Classified subject not visible')
    delta = np.max(np.abs(after - before), axis=2)[mask]
    result = dict(subject=subject, stem=stem, classified_interior_pixels=int(mask.sum()),
                  changed_at_least_3_fraction=float(np.mean(delta >= 3)),
                  mean_max_channel_delta=float(delta.mean()), max_channel_delta=float(delta.max()),
                  before_repeat_pixel_exact=True)
    # Reject a changed tree behind an unchanged fern. These are fixture
    # readability thresholds, not a general physical accuracy criterion.
    assert result['changed_at_least_3_fraction'] >= 0.1, result
    assert result['mean_max_channel_delta'] >= 1.0, result
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runtime', type=Path)
    parser.add_argument('--prefix', default='sunfix')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    report = [verify_pair(args.runtime / 'home/OpenJK/screenshots', args.prefix + '-' + name, name)
              for name in ('grass', 'ferns', 'trees')]
    value = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(value + '\n', encoding='utf-8')
    print(value)


if __name__ == '__main__':
    main()
