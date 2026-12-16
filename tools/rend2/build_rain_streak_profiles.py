"""Build a local Rend2 PK3 from Columbia CAVE's databases.zip (requires Pillow)."""

import argparse
from io import BytesIO
from math import exp, sqrt
from pathlib import Path
from statistics import median
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

from PIL import Image


# Match the sampling in weather.glsl. Four oscillations share one RGBA texel.
WIDTH, HEIGHT = 64, 512
VIEWS = range(0, 81, 20)
ELEVATIONS = range(-90, 91, 20)
AZIMUTHS = range(10, 171, 20)
OSCILLATIONS = (2, 3, 6, 7)
PROFILE_MAX = 2.5
POINT = "point_light_database"
ENV = "env_light_database"
IMAGE = "gfx/world/rain_streak_profiles.png"


def point_coefficients(archive, view):
    coefficients = {}
    table = archive.read(f"{POINT}/txt/dcam{view:02d}_point_max.txt").decode("ascii")
    for line in table.splitlines():
        fields = line.split()
        if not fields:
            continue
        key = fields[0]
        if key.startswith("v"):
            elevation = int(key[1:])
        elif key.startswith("h"):
            coefficients[elevation, int(key[1:])] = tuple(map(float, fields[1:]))
    return coefficients


def read_profile(archive, path, coefficient):
    # Sum energy across the narrow dimension. Rend2 already resolves that
    # dimension with a pixel-filtered Gaussian. This preserves the longitudinal
    # highlights even when the physical width of a streak is less than a pixel.
    with Image.open(BytesIO(archive.read(path))) as streak:
        if streak.mode not in ("I", "I;16", "I;16B"):
            raise ValueError(f"Expected 16-bit grayscale: {path}")
        width, height = streak.size
        pixels = list(streak.getdata())
    along = [sum(pixels[y * width:(y + 1) * width]) for y in range(height)]
    # Prefilter the longitudinal signal in linear space, then resample it.
    # The filter is described in output texels, irrespective of source height.
    signal = []
    sigma = 1.25 * height / WIDTH
    for x in range(WIDTH):
        center = (x + 0.5) * height / WIDTH - 0.5
        support = range(max(0, int(center - 3 * sigma)), min(height, int(center + 3 * sigma) + 1))
        kernel = [exp(-0.5 * ((y - center) / sigma) ** 2) for y in support]
        signal.append(sum(along[y] * weight for y, weight in zip(support, kernel))
                      * coefficient / (65535 * width * sum(kernel)))
    return signal


def shutter_weights():
    def smoothstep(start, end, x):
        t = min(max((x - start) / (end - start), 0), 1)
        return t * t * (3 - 2 * t)

    positions = [x / (WIDTH - 1) for x in range(WIDTH)]
    weights = [smoothstep(0, 0.46, t) * (1 - smoothstep(0.82, 1, t)) for t in positions]
    return [w / sum(weights) for w in weights]


def encode_profile(signal, mean, reference, weights):
    if mean <= 0:
        return [round(255 / PROFILE_MAX)] * WIDTH

    # Keep the engine in control of absolute illumination. The restored energy
    # determines how strongly a pattern in a dim source sample is trusted.
    confidence = min(1, sqrt(mean / reference))
    shape = [min(PROFILE_MAX, max(0.20, value / mean)) for value in signal]
    shaped_mean = sum(value * weight for value, weight in zip(shape, weights))
    contrast = min(confidence, 0.8 / max(0.8, shaped_mean - min(shape)),
                   (PROFILE_MAX - 1) / max(PROFILE_MAX - 1, max(shape) - shaped_mean))
    return [round(255 * (1 + contrast * (value - shaped_mean)) / PROFILE_MAX)
            for value in shape]


def build_image(archive):
    point_profiles = {}
    env_profiles = {}
    env_lines = archive.read(f"{ENV}/txt/normalized_env_max.txt").decode("ascii").splitlines()
    env_coefficients = {
        int(key[2:]): tuple(map(float, values.split()))
        for key, values in zip(env_lines[::2], env_lines[1::2])
    }
    for view in VIEWS:
        coefficients = point_coefficients(archive, view)
        for elevation in ELEVATIONS:
            for azimuth in (170,) if abs(elevation) == 90 else AZIMUTHS:
                for oscillation in OSCILLATIONS:
                    name = f"cv{view}_v{elevation}_h{azimuth}_osc{oscillation}.png"
                    point_profiles[view, elevation, azimuth, oscillation] = read_profile(
                        archive, f"{POINT}/size16/dcam{view:02d}/{name}",
                        coefficients[elevation, azimuth][oscillation])
        for oscillation in OSCILLATIONS:
            env_profiles[view, oscillation] = read_profile(
                archive, f"{ENV}/size16/cv{view}_osc{oscillation}.png",
                env_coefficients[view][oscillation])

    weights = shutter_weights()

    def encode(profiles):
        means = {key: sum(value * w for value, w in zip(signal, weights))
                 for key, signal in profiles.items()}
        reference = median(value for value in means.values() if value > 0)
        return {key: encode_profile(signal, means[key], reference, weights)
                for key, signal in profiles.items()}

    point = encode(point_profiles)
    env = encode(env_profiles)
    data = bytearray()
    for view in VIEWS:
        for elevation in ELEVATIONS:
            for azimuth in AZIMUTHS:
                source_azimuth = 170 if abs(elevation) == 90 else azimuth
                for sample in zip(*(point[view, elevation, source_azimuth, osc] for osc in OSCILLATIONS)):
                    data.extend(sample)
    for view in VIEWS:
        for sample in zip(*(env[view, osc] for osc in OSCILLATIONS)):
            data.extend(sample)
    data.extend(bytes([round(255 / PROFILE_MAX)]) * (WIDTH * HEIGHT * 4 - len(data)))
    return Image.frombytes("RGBA", (WIDTH, HEIGHT), bytes(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="Columbia CAVE databases.zip")
    parser.add_argument("output", type=Path, help="path to the local output PK3")
    args = parser.parse_args()
    with ZipFile(args.database) as archive:
        image = build_image(archive)
    encoded = BytesIO()
    image.save(encoded, format="PNG", optimize=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=args.output.parent, delete=False) as temporary:
        temporary_path = Path(temporary.name)
    try:
        with ZipFile(temporary_path, "w") as package:
            package.writestr(IMAGE, encoded.getvalue())
        temporary_path.replace(args.output)
    finally:
        temporary_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
