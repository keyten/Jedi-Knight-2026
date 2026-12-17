"""Validate the SP campaign package against the local stock and rain archives."""
import argparse
from itertools import product
from pathlib import Path
from struct import iter_unpack, unpack_from
from zipfile import ZipFile

from build_campaign_look import FALLS, FOG, MAPS, RAIN, START_CONFIG, WATER, WAVES, luts, profile
from campaign_art import BASE, CHOICE, TRIAL, VIEWS, cube, selected


def settings(package, rain, path):
    source = package if path in package.namelist() else rain
    for line in source.read(path).decode("utf-8-sig").splitlines():
        line = line.partition("//")[0].strip()
        if not line:
            continue
        if line.startswith("set "):
            line = line[4:]
        key, value = line.split(maxsplit=1)
        if key == "exec":
            yield from settings(package, rain, value)
        else:
            assert key != "vid_restart"
            yield key, value


def validate(package, stock, rain):
    levels = {p[5:-4] for p in stock.namelist()
              if p.startswith("maps/") and p.endswith(".bsp") and "/mp/" not in p}
    assert levels == set(MAPS)
    assert WATER == set(WAVES)
    assert WATER <= set(FOG) | RAIN
    expected = {f"mapcfg/{name}.cfg" for name in levels} | {START_CONFIG} | luts()
    assert sorted(package.namelist()) == sorted(expected)
    assert package.testzip() is None
    assert set(CHOICE) == set(VIEWS) == levels
    for path in luts():
        assert package.read(path) == cube(Path(path).stem).encode()
    initial = dict(settings(package, rain, START_CONFIG))
    profiles = {}
    for name in MAPS:
        art = selected(name)
        assert art["cloudsCompare"] == 2
        assert not art["forceSun"] or any("sun" in tests.split() or "amber" in tests.split()
                                          for _, _, tests in VIEWS[name]), name
        assert all(label in TRIAL for _, _, tests in VIEWS[name] for label in tests.split())
        assert all(label in {v for _, _, tests in VIEWS[name] for v in tests.split()}
                   for label in CHOICE[name].split()), name
        assert not any(k.startswith("water") and art[k] != BASE[k] for k in BASE) or name in WATER
        bsp = stock.read(f"maps/{name}.bsp")
        offset, size = unpack_from("<ii", bsp, 16)
        shaders = list(iter_unpack("<64sii", bsp[offset:offset + size]))
        assert any(contents & 4 for _, _, contents in shaders) == (name in WATER), name
        assert any(s.split(b"\0")[0].lower().endswith(b"/wfall")
                   for s, _, _ in shaders) == (name in FALLS), name
        path = f"mapcfg/{name}.cfg"
        assert package.read(path).decode() == profile(name)
        profiles[name] = dict(settings(package, rain, path))
        for key, value in art.items():
            assert profiles[name]["r_"+key] == str(value), (name, key)

    # Compare modes start at zero. Rain-only tuning persists but is inactive
    # outside the two rain maps. Verify all shared controls on every transition.
    for first, second in product(MAPS, repeat=2):
        direct = {**initial, **profiles[second]}
        after = {**initial, **profiles[first], **profiles[second]}
        for key in after:
            if key[2:] in BASE or key.endswith("Compare") or "Fog" in key or key in ("r_waterWaveAmplitude", "r_bloomIntensity"):
                assert direct.get(key, "0") == after[key], (first, second, key)
    print(f"{len(levels)} levels, {len(levels) ** 2} transitions checked")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("base", type=Path)
    args = parser.parse_args()
    with ZipFile(args.package) as package, ZipFile(args.base / "assets0.pk3") as stock:
        with ZipFile(args.base / "z_wind_rain.pk3") as rain:
            validate(package, stock, rain)
