"""Capture and time 27K in an isolated, hidden Windows SP."""
import argparse
import json
import os
from pathlib import Path
import re

from audit_fog27a import POSES, relock, run, settings, shot, timing_windows
from audit_fog27v import mix


VIEWS = {
    'academy6': {
        'floor-pair': (1567.987, 1125.454, -383.135, 164.788, -4.006),
        'floor-side': (1445, 1280, -389, 187, -8),
        'inside': (1307.57, 1241.75, -359.82, -60, 6),
        'behind-wall': (1714.86, 834.46, -288, 135, 7.11),
    },
    't3_bounty': {
        'fixture': (-5036.75, -428.75, 35.55, 176.349, -35.989),
        'floor': (-428.75, -1324.75, 64, -64.164, -28.778),
    },
    'taspir1': {
        'double': (-2936.787, -1718.999, 829.918, -15.683, -20.022),
        'bsp-ore-31': (-1132.17, 1665.14, 2624.86, 180, -38.66),
        'bsp-ore-34': (-1523.83, 1662.86, 2624.86, 0, -38.66),
        'bsp-ore-37': (-1523.83, 1918.86, 2624.86, 0, -38.66),
        'bsp-ore-40': (-1132.17, 1921.14, 2624.86, 180, -38.66),
    },
    'taspir2': {
        'rotated': (-113.86, 475.17, 894.86, 20.063, -22.215),
        'rotated-profile': (-115, 524, 927, -3.366, -8.728),
        'rotated-profile-reverse': (117, 523, 928, -177.119, -8.269),
        'rotated-wide': (-171.5, 354.445, 783.445, 34.554, -29.561),
        'rotated-opposite': (116.14, 475.17, 894.86, 159.937, -22.215),
        'rotated-west': (-402.17, -40.86, 894.86, 159.937, -22.215),
    },
    't2_wedge': {
        'tank-model': (6189.216, 134.5, -8.779, 92.995, -23.318),
        'bsp-neck': (-565, 546, 192, -90, -26),
        'bsp-corners': (511, 511, 405, 45, -28),
    },
}


def setup(dust):
    return [
        *mix(dict(Bsp=1, Sun=1, Fx=1, Gameplay=1)),
        'r_volumetricFogAccent 0', 'r_volumetricFogTemporal 0', 'r_volumetricSelfShadow 0',
        'r_volumetricFogLightIsolation 0',
        'r_volumetricFogCompare 0', 'r_volumetricFogHeight 0', 'r_vfogModelBeams 0',
        f'r_vfogModelBeamDust {dust}', 'r_vfogModelBeamHideOnly 0',
    ]


def controls(gain, hide):
    return [f'r_vfogModelBeams {gain}', f'r_vfogModelBeamHideOnly {hide}']


def benchmark(args, name):
    commands = settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0, fixedtime=1))
    for i, on in enumerate((False, True, True, False), 1):
        label = f'{"beam" if on else "original"}-{i}'
        commands += [*controls(args.gain if on else 0, 0), *relock(name), 'wait 24',
                     f'echo FOG27K_STATE {name} {label}', 'r_vfogBeamStatus', 'r_vfogLightStats',
                     *timing_windows(name, label, args.frames)]
    commands += [*controls(args.gain, 0), 'wait 20', 'r_vfogLightVerify', 'wait 12',
                 'r_volumetricFogLightCompute 0', 'wait 12', 'r_vfogLightStats',
                 f'r_volumetricFogLightCompute {int(not args.cpu_lists)}', 'fixedtime 16']
    return commands



def sequence(args, name, _):
    # Let the intro finish before capturing. A scripted camera can override
    # fxcam for a few frames even when the renderer has reached its checkpoint.
    commands = ['developer 1', 'fixedtime 100', 'exitview', 'wait 560',
                'fixedtime 1', 'timescale 1', *relock(name), *setup(args.dust)]
    if args.medium:
        commands.append('r_vfog uniform 10000')
    if args.perf:
        return commands + benchmark(args, name)

    original_pose = POSES[name]
    for view, pose in VIEWS[name].items():
        if args.view and view not in args.view:
            continue
        if args.first_view and pose != original_pose:
            continue
        POSES[name] = pose
        for variant, gain, hide in (('original', 0, 0), ('hidden', args.gain, 1), ('beam', args.gain, 0)):
            label = f'{view}-{variant}'
            commands += [
                *controls(gain, hide), *relock(name), 'wait 12',
                f'echo FOG27K_STATE {name} {label}', 'r_vfogBeamStatus', 'developer 1',
                *shot(name, label, wait=12),
            ]
    POSES[name] = original_pose
    commands += ['r_vfogLightVerify', 'wait 12', *controls(0, 0)]
    if args.with_perf and name in ('academy6', 'taspir2'):
        commands += benchmark(args, name)
        commands += settings(dict(com_maxfps=125, com_maxfpsUnfocused=125, com_maxfpsMinimized=125))
    return commands


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('main', 'renderer', 'output'):
        parser.add_argument(arg, type=Path)
    parser.add_argument('maps', nargs='+', choices=VIEWS)
    parser.add_argument('--seed', type=Path, required=True)
    parser.add_argument('--pack', type=Path)
    parser.add_argument('--game', type=Path)
    parser.add_argument('--cache', type=Path)
    parser.add_argument('--size', type=int, nargs=2, default=(768, 432))
    parser.add_argument('--warmup', type=int, default=32)
    parser.add_argument('--timeout', type=int, default=2400)
    parser.add_argument('--frames', type=int, default=80)
    parser.add_argument('--gain', type=float, default=1)
    parser.add_argument('--dust', type=float, default=.0002)
    parser.add_argument('--perf', action='store_true')
    parser.add_argument('--with-perf', action='store_true')
    parser.add_argument('--medium', action='store_true')
    parser.add_argument('--first-view', action='store_true')
    parser.add_argument('--view', action='append', help='Capture only the named view. Repeat for more views.')
    parser.add_argument('--cpu-lists', action='store_true')
    parser.add_argument('--legacy', action='store_true')
    parser.add_argument('--no-pack', action='store_true')
    args = parser.parse_args()
    if args.view and not set(args.view).issubset({view for name in args.maps for view in VIEWS[name]}):
        parser.error('--view must name a view on one of the selected maps')
    args.mode, args.profile, args.repeats = ('perf' if args.perf or args.with_perf else 'visual'), 'rc', 1
    args.fx = args.paired = args.force_sun = args.force_height = False
    args.commit = ''
    POSES.update({name: next(iter(views.values())) for name, views in VIEWS.items()})
    pack = args.pack or args.main / 'build/fog-families/beam-shapes.pk3'
    if not args.no_pack and not pack.is_file():
        parser.error(f'Beam package missing: {pack}')

    def mount(home):
        if not args.no_pack:
            os.link(pack.resolve(), home / pack.name)

    run(args, sequence, (b'r_vfogBeamStatus',), 50 * 1024**2,
        seed_overrides=dict(r_volumetricFog=1 if args.legacy else 2,
                            r_volumetricFogLightCompute=int(not args.cpu_lists)),
        game_override=args.game, prepare_home=mount)
    manifest = args.output / 'manifest.json'
    data = json.loads(manifest.read_text())
    data.update(beamPack=str(pack.resolve()) if not args.no_pack else None,
                beamGain=args.gain, beamDust=args.dust, beamViews={name: VIEWS[name] for name in args.maps})
    manifest.write_text(json.dumps(data, indent=2) + '\n')
    log = (args.output / 'home/base/qconsole.log').read_text(errors='replace')
    for map_name, label, x, y, z in re.findall(
            r'FOG27_SHOT (\w+) ([\w-]+)\r?\n[^\n]*maps/\w+\.bsp \((-?\d+) (-?\d+) (-?\d+)\)', log):
        view = label.rsplit('-', 1)[0]
        pose = VIEWS[map_name][view]
        if max(abs(int(a) - b) for a, b in zip((x, y, z), pose)) > 2:
            raise RuntimeError(f'Scripted camera overrode {map_name}/{label}')


if __name__ == '__main__':
    main()
