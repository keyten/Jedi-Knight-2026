"""Export a same-frame split comparison without combining separate takes."""
import argparse
from pathlib import Path
from PIL import Image, ImageDraw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runtime', type=Path)
    parser.add_argument('name')
    parser.add_argument('--frames', type=int, default=16)
    parser.add_argument('--duration', type=int, default=64)
    args = parser.parse_args()
    frames = []
    for index in range(args.frames):
        source = args.runtime / 'home/OpenJK/screenshots' / f'{args.name}-split-{index:02}.tga'
        capture = Image.open(source).convert('RGB')
        assert capture.size == (1920, 1080), 'Use native full HD captures'
        frame = Image.new('RGB', (960, 564), '#121417')
        frame.paste(capture.resize((960, 540)), (0, 24))
        draw = ImageDraw.Draw(frame)
        draw.text((12, 6), 'Before: FX motion blur off', fill='white')
        draw.text((492, 6), 'After: FX motion blur on', fill='white')
        frames.append(frame)
    palette = frames[0].quantize(colors=256)
    frames = [frame.quantize(palette=palette, dither=Image.Dither.FLOYDSTEINBERG) for frame in frames]
    output = args.runtime / (args.name + '-comparison.gif')
    frames[0].save(output, save_all=True, append_images=frames[1:],
                   duration=args.duration, loop=0, optimize=False)
    print(output, output.stat().st_size, 'bytes')


if __name__ == '__main__':
    main()
