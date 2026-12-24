"""Replay 27K2 in an isolated, hidden Windows single-player session."""
import argparse
import json
import os
import re
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from audit_fog27a import POSES, relock, run, settings, shot, timing_windows
from audit_fog27f import accent_settings
from audit_fog27v import mix


MAP = 't2_wedge'
# Side views sit in the shaft near the fixture height, clear of the central
# ceiling lip. The optical axes face outward from XY (512,512).
CORNERS = {
    'ne': (570, 685, -11.959, .228), 'nw': (454, 685, -167.332, .224),
    'sw': (454, 339, 168.041, .228), 'se': (570, 339, 12.668, .224),
}
VIEWS = {
    f'{level}-{corner}': (x, y, z + 20, yaw, pitch)
    for level, z in (('upper', 485.031), ('middle', -90.969), ('lower', -666.969))
    for corner, (x, y, yaw, pitch) in CORNERS.items()
}
VIEWS.update({
    'upper-side': VIEWS['upper-ne'],
    'upper-behind': (512, 512, 415, 45.274, -21.716),
    'tank-neck': (-565, 546, 192, -90, -26),
    'tank-model': (6189.216, 134.5, -8.779, 92.995, -23.318),
})


def sequence(args, name, _):
    commands = [
        'developer 1', 'fixedtime 100', 'exitview', 'wait 560',
        'fixedtime 1', 'timescale 1',
        *mix(dict(Bsp=1, Sun=1, Fx=1, Gameplay=1, Accent=1)),
        *accent_settings(), 'r_vfogAccentLibrary 1', 'r_vfogMapMode 1',
        'r_vfogArtDensity 1', 'r_vfogArtScatter 1', 'r_bloom 1',
        'r_volumetricFogHeight 0', 'r_volumetricFogLightIsolation 0',
        'r_volumetricFogCompare 0', 'r_vfogModelBeams 1',
        'r_vfogModelBeamHideOnly 0', 'r_vfogModelBeamDust 0.0008',
        'r_vfogModelBeamLensGain 1', 'r_bloom', 'r_vfogMix', 'r_vfogBsp', 'r_vfogAccent',
        'which lighting/beam-lenses/t2_wedge.json',
    ]
    if args.perf:
        POSES[name] = VIEWS['upper-ne']
        commands += settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0))
        for index, gain in enumerate((0, 1, 1, 0), 1):
            label = f'{"wedge" if gain else "base"}-{index}'
            commands += [
                f'r_vfogModelBeamLensGain {gain}', *relock(name), 'wait 48',
                f'echo FOG27K2_CASE {label}', 'r_vfogBeamStatus', 'r_vfogLightStats',
                *timing_windows(name, label, args.frames),
            ]
    else:
        commands += ['r_volumetricFogTemporal 0']
        for view in args.view or VIEWS:
            POSES[name] = VIEWS[view]
            cases = [
                ('original', 0, 0, 1, 0.0002), ('hidden', 1, 1, 1, 0.0002),
                ('low-dust', 1, 0, 1, 0.0002), ('high-dust', 1, 0, 1, 0.0008),
            ]
            if view == 'upper-side':
                cases.extend([
                    ('quarter', 1, 0, .25, .0008), ('half', 1, 0, .5, .0008),
                    ('no-medium', 1, 0, 1, 0),
                ])
            if args.probe:
                cases = [('probe', 1, 0, 1, .0008)]
            for variant, beams, hide, gain, dust in cases:
                label = f'{view}-{variant}'
                commands += [
                    f'r_vfogModelBeams {beams}', f'r_vfogModelBeamHideOnly {hide}',
                    f'r_vfogModelBeamLensGain {gain}', f'r_vfogModelBeamDust {dust}',
                    *relock(name), 'wait 16', f'echo FOG27K2_CASE {label}',
                    'r_vfogBeamStatus', 'developer 1', *shot(name, label, wait=6),
                ]
    POSES[name] = VIEWS['upper-side']
    return commands + [
        'r_vfogModelBeams 1', 'r_vfogModelBeamHideOnly 0',
        'r_vfogModelBeamLensGain 1', 'r_vfogModelBeamDust 0.0008', *relock(name),
        'wait 20', 'echo FOG27K2_VERIFY', 'r_vfogBeamStatus', 'r_vfogLightVerify', 'wait 16',
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('main', 'renderer', 'output'):
        parser.add_argument(arg, type=Path)
    parser.add_argument('--engine', type=Path)
    parser.add_argument('--cache', type=Path)
    parser.add_argument('--view', action='append', choices=VIEWS)
    parser.add_argument('--probe', action='store_true')
    parser.add_argument('--perf', action='store_true')
    parser.add_argument('--frames', type=int, default=80)
    parser.add_argument('--package', choices=('valid', 'missing', 'bad-hash', 'duplicate'), default='valid')
    args = parser.parse_args()
    args.maps, args.size, args.timeout = [MAP], (768, 432), 3600
    args.seed = args.main / 'build/od25/finalbody/profile.json'
    args.cache = args.cache or args.main / 'build/hoth3-atmos/joint/home/base/glslcache'
    if not args.cache.is_dir():
        args.cache = None
    args.mode, args.profile, args.warmup, args.repeats, args.commit = (
        'perf' if args.perf else 'visual', 'rc', 40, 1, '27K2')
    args.fx = args.paired = args.force_sun = args.force_height = False
    POSES[MAP] = VIEWS[(args.view or ['upper-ne'])[0]]
    lens_path = 'lighting/beam-lenses/t2_wedge.json'
    source = Path(__file__).resolve().parents[2] / 'projects/relighting/lightscene/beam-lenses/t2_wedge.json'

    def mount(home):
        for pack in ('build/fog-families/beam-shapes.pk3', 'build/hoth3-atmos/fog-accents-v2.pk3'):
            archive = args.main / pack
            os.link(archive, home / archive.name)
        if args.package == 'missing':
            return
        data = json.loads(source.read_text(encoding='utf-8'))
        if args.package == 'bad-hash':
            data['bspSha256'] = '0' * 64
        if args.package == 'duplicate':
            data['bindings'][-1] = data['bindings'][0]
        with ZipFile(home / '27k2-wedge-lenses.pk3', 'w', ZIP_DEFLATED) as archive:
            archive.writestr(lens_path, json.dumps(data, indent=2) + '\n')

    run(args, sequence, (b'r_vfogModelBeamLensGain',), 100 * 1024**2, prepare_home=mount,
        seed_overrides=dict(r_volumetricFog=2, r_bloom=1, r_vfogMix=1), engine_override=args.engine)
    manifest = args.output / 'manifest.json'
    data = json.loads(manifest.read_text())
    data.update(lensPackage=args.package, views=VIEWS)
    manifest.write_text(json.dumps(data, indent=2) + '\n')
    log = (args.output / 'home/base/qconsole.log').read_text(errors='replace')
    shots = dict(re.findall(r'FOG27_SHOT t2_wedge ([\w-]+)\r?\n[^\n]*maps/t2_wedge\.bsp (\([^)]*\))', log))
    if not args.perf:
        for view in args.view or VIEWS:
            variants = ('probe',) if args.probe else ('original', 'hidden', 'low-dust', 'high-dust')
            for variant in variants:
                label = f'{view}-{variant}'
                pos = shots.get(label, '').strip('()').split()
                if len(pos) != 3 or any(abs(float(v) - q) > 2 for v, q in zip(pos, VIEWS[view])):
                    raise RuntimeError(f'Camera was not confirmed for {label}')


if __name__ == '__main__':
    main()
