"""Per-material fracture animations and stills from a record.json capture.

Frames 00-03 show the intact object, the break happens before frame 04; frames
are 48 ms of game time apart (fixedtime 16, three frames per shot), so the
animation plays in real time.
"""
import argparse
from pathlib import Path
from PIL import Image

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('runtime', type=Path)
    p.add_argument('out', type=Path)
    p.add_argument('--materials', default='stone,wood,metal,glass')
    p.add_argument('--width', type=int, default=640)
    a = p.parse_args()
    shots = a.runtime / 'home/OpenJK/screenshots'
    a.out.mkdir(parents=True, exist_ok=True)
    size = (a.width, a.width * 9 // 16)
    for mat in a.materials.split(','):
        names = [f'fracture-{mat}-{i:02}.tga' for i in range(40)]
        frames = [Image.open(shots / n).convert('RGB').resize(size, Image.Resampling.LANCZOS) for n in names]
        durations = [500] + [48] * 38 + [1500]
        palette = frames[len(frames) // 2].quantize(colors=256)
        q = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
        gif = a.out / f'breaking-objects-fracture-{mat}.gif'
        q[0].save(gif, save_all=True, append_images=q[1:], duration=durations, loop=0, optimize=True)
        Image.open(shots / names[0]).convert('RGB').save(a.out / f'breaking-objects-fracture-{mat}-before.jpg', quality=88)
        Image.open(shots / names[-1]).convert('RGB').save(a.out / f'breaking-objects-fracture-{mat}-after.jpg', quality=88)
        print(gif, gif.stat().st_size, 'bytes')

if __name__ == '__main__':
    main()
