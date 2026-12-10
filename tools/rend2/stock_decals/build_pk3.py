"""Build the Jedi Academy stock decal PK3 from the reviewed material table."""

from argparse import ArgumentParser
from math import cos, pi, sin, sqrt
from pathlib import Path
from random import Random
from struct import pack
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
from zlib import compress, crc32


def chunk(kind, data):
    return pack(">I", len(data)) + kind + data + pack(">I", crc32(kind + data))


def normal_png(size, seed, frequencies, strength):
    rng = Random(seed)
    waves = [
        (kx, ky, rng.uniform(0.0, 2.0 * pi), strength / sqrt(kx * kx + ky * ky))
        for kx, ky in frequencies
    ]
    pixels = bytearray()
    for y in range(size):
        pixels.append(0)  # PNG row filter
        for x in range(size):
            dx = dy = 0.0
            for kx, ky, phase, amplitude in waves:
                slope = cos(2.0 * pi * (kx * x + ky * y) / size + phase) * amplitude
                dx += slope * kx
                dy += slope * ky
            length = sqrt(dx * dx + dy * dy + 1.0)
            pixels.extend(round(127.5 * (1.0 + v / length)) for v in (-dx, -dy, 1.0))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", compress(pixels, 9))
        + chunk(b"IEND", b"")
    )


def write_member(archive, path, data):
    entry = ZipInfo(path, (1980, 1, 1, 0, 0, 0))
    archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)


def main():
    folder = Path(__file__).resolve().parent
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=folder / "zz_stock_pbr_decals.pk3")
    args = parser.parse_args()
    grain = [(13, 7), (12, -19), (1, 27), (15, 5), (20, -6), (9, 19), (-19, 23), (2, -13)]
    brushed = [(2, 12), (1, 20), (-1, 27), (0, 29), (1, 4), (2, -7), (4, 19)]
    with ZipFile(args.output, "w") as archive:
        write_member(archive, "shaders/stock_ja_decals.decal", (folder / "stock_ja_decals.decal").read_text(encoding="ascii").encode("ascii"))
        write_member(archive, "gfx/pbrdecals/grain_n.png", normal_png(128, 12, grain, 0.21))
        write_member(archive, "gfx/pbrdecals/brushed_n.png", normal_png(128, 28, brushed, 0.18))
    with ZipFile(args.output) as archive:
        if archive.testzip() is not None:
            raise ValueError(f"CRC verification failed for {args.output}")


if __name__ == "__main__":
    main()
