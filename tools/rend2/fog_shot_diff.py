"""Side by side of paused fog screenshots: before, after, difference x GAIN. Prints the error of each pair."""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


def load(path):
    return np.asarray(Image.open(path).convert('RGB')).astype(float)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('directory', type=Path)
    ap.add_argument('--output', type=Path)
    ap.add_argument('--gain', type=float, default=8)
    ap.add_argument('--reference', default='reference')
    args = ap.parse_args()
    views = {}
    for path in sorted(args.directory.glob('*.tga')):
        stem = path.stem
        for number in range(10):
            if f'_{number}_' in stem:
                view, phase = stem.split(f'_{number}_', 1)
                views.setdefault(view, []).append((number, phase, path))
                break
    for view, shots in views.items():
        shots.sort()
        first = load(shots[0][2])
        for number, phase, path in shots[1:]:
            image = load(path)
            delta = np.abs(image - first)
            # 8x8 means: what the eye sees of a soft fog, without the pixel noise
            h, w = (s // 8 * 8 for s in delta.shape[:2])
            blocks = np.abs((image - first)[:h, :w].reshape(h // 8, 8, w // 8, 8, 3).mean((1, 3)))
            print(f'{view:28} {phase:16} mean {delta.mean():6.3f}  p99 {np.percentile(delta, 99):5.1f}  '
                  f'block max {blocks.max():5.1f}  brightness {image.mean() - first.mean():+6.2f} of {first.mean():.1f}')
            if args.output and phase != args.reference:
                args.output.mkdir(parents=True, exist_ok=True)
                sheet = np.concatenate([first, image, np.clip(delta * args.gain, 0, 255)], 1).astype(np.uint8)
                sheet = Image.fromarray(sheet)
                draw = ImageDraw.Draw(sheet)
                for i, text in enumerate(('before', phase, f'difference x{args.gain:g}')):
                    draw.text((first.shape[1] * i + 8, 6), text, fill=(255, 255, 0))
                sheet.save(args.output / f'{view}_{phase}.jpg', quality=90)


if __name__ == '__main__':
    main()
