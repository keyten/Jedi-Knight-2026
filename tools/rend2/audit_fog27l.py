"""27L LightScene volume comparisons on the isolated hidden SP replay."""
import argparse
import math
from pathlib import Path

from audit_fog27a import POSES, relock, run, settings, timing_windows
from audit_fog27t import set_case

PILOTS = ('hoth2', 'taspir1')
MODE = {'A': 0, 'AA': 0, 'Bdc': 1, 'B': 2, 'Bmissing': 2, 'C': 0, 'coverage': 3}


def configure(label, debug=0):
    return [
        *set_case('Cphysical' if label == 'C' else 'A'),
        f'r_volumetricFogL2 {MODE[label]}', f'r_volumetricFogDebug {debug}',
        'r_volumetricFogReset 1', 'wait 12',
    ]


def capture(name, label, debug=0, col=50, high=False):
    suffix = label + (f'-d{debug}' if debug else '') + (f'-x{col}' if col != 50 else '') + ('-high' if high else '')
    pose = list(POSES[name])
    if high:
        pose[4] -= 23
    camera = ['developer 1', 'fxcam ' + ' '.join(map(str, pose)), 'developer 0']
    commands = configure(label, debug) + camera + ['wait 4'] + camera + ['wait 4',
        f'echo FOG27T_SAMPLE {name} {suffix}', 'viewpos', 'r_vfogLightStats',
        f'r_vfogProbe {col} 50', 'wait 6', f'echo FOG27T_END {name} {suffix}']
    if col == 50:
        commands += camera + ['wait 4', f'echo FOG27_SHOT {name} {suffix}', 'viewpos',
                              f'screenshot_tga {name}-{suffix}', 'wait 8']
    return commands


def sequence(args, name, game_exp):
    commands = ['r_volumetricFogTemporal 0', 'r_lightSceneInfo']
    for layer in ('grid.bin', 'grid.pos', 'grid.oc1', 'grid.sh1', 'grid.od2'):
        commands += [f'which maps/{name}/lighting/{layer}']
    if args.uniform_opaque:
        commands += [f'r_vfog uniform {args.uniform_opaque}']
    if not args.timing:
        commands += capture(name, 'A') + capture(name, 'AA') + capture(name, 'Bmissing')
    use_field = name in PILOTS or name in args.extra_field
    if use_field:
        x, y, z, yaw, _ = POSES[name]
        a = math.radians(yaw)
        commands += [f'r_vfogBuildL2 {x+192*math.cos(a):.3f} {y+192*math.sin(a):.3f} {z+192:.3f} {args.step}',
                     'wait 16']
    if args.timing:
        commands += settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0))
        commands += ['fixedtime 1', 'r_volumetricFogTemporal 1']
        for label in ('A', 'Bdc', 'B', 'B', 'Bdc', 'A'):
            commands += configure(label) + relock(name) + ['wait 60', 'r_vfogLightStats']
            commands += timing_windows(name, label + '-' + str(len(commands)), args.frames)
        return commands + configure('A') + ['fixedtime 16']
    if use_field:
        for label in ('Bdc', 'B', 'C', 'coverage'):
            commands += capture(name, label)
        for label in ('A', 'Bdc', 'B', 'C'):
            commands += capture(name, label, debug=5)
        if args.force_sun:
            for label in ('A', 'B', 'C'):
                commands += capture(name, label, debug=3)
        if name in PILOTS:
            for label in ('A', 'Bdc', 'B'):
                for col in (33, 67):
                    commands += capture(name, label, col=col)
                commands += capture(name, label, high=True)
            if not args.no_motion:
                x, y, z, yaw, pitch = POSES[name]
                commands += settings(game_exp) + ['r_volumetricFogTemporal 1', 'fixedtime 16']
                for label in ('A', 'AA', 'Bdc', 'B', 'C'):
                    commands += configure(label) + relock(name) + ['wait 12']
                    for index in range(13):
                        commands += ['developer 1', f'fxcam {x} {y} {z} {yaw+(index-6)*.75} {pitch}',
                                     'developer 0', 'wait 4']
                        if index in (0, 6, 12):
                            tag = f'move-{label}-{index}'
                            commands += [f'echo FOG27_SHOT {name} {tag}', 'viewpos',
                                         f'screenshot_tga {name}-{tag}']
    else:
        commands += capture(name, 'C')
    return commands + configure('A') + ['r_volumetricFogTemporal 1']


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('main', type=Path)
    p.add_argument('renderer', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('maps', choices=tuple(name for name, pose in POSES.items() if pose), nargs='+')
    p.add_argument('--seed', type=Path, required=True)
    p.add_argument('--cache', type=Path)
    p.add_argument('--commit', required=True)
    p.add_argument('--force-height', action='store_true')
    p.add_argument('--force-sun', action='store_true')
    p.add_argument('--uniform-opaque', type=int)
    p.add_argument('--extra-field', choices=tuple(POSES), nargs='*', default=[])
    p.add_argument('--step', type=int, choices=(16, 32, 64), default=16)
    p.add_argument('--timing', action='store_true')
    p.add_argument('--size', type=int, nargs=2, default=(640, 360))
    p.add_argument('--frames', type=int, default=160)
    p.add_argument('--warmup', type=int, default=65)
    p.add_argument('--timeout', type=int, default=5400)
    p.add_argument('--no-motion', action='store_true')
    args = p.parse_args()
    if args.uniform_opaque is not None and (not args.force_height or args.uniform_opaque <= 0):
        p.error('--uniform-opaque needs --force-height and a positive distance')
    if args.timing and any(name not in (*PILOTS, *args.extra_field) for name in args.maps):
        p.error('timing requires a field on every measured map')
    args.mode = 'perf' if args.timing else 'visual'
    args.profile = 'rc'
    args.paired = args.fx = False
    args.repeats = 1
    # Sunlight mode is latched; a post-mapcfg r_forceSun alone cannot
    # allocate the cascades for the explicit-sun control.
    overrides = {'r_sunlightMode': 1} if args.force_sun else {}
    run(args, sequence, (b'r_vfogBuildL2', b'r_volumetricFogL2'),
        256 * 1024**2, seed_overrides=overrides)


if __name__ == '__main__':
    main()
