"""27T linear fog probes using the isolated 27A hidden SP launcher."""
import argparse
from pathlib import Path

from audit_fog27a import POSES, relock, run, settings, timing_windows

# owner, model/brush, post-selection audit, normalized local point phase
CASES = {
    'A': (0, 1, 0, 0), 'AA': (0, 1, 0, 0), 'Anomodel': (0, 0, 0, 0),
    'Anobaked': (0, 1, 1, 0), 'baked': (0, 1, 2, 0),
    'C': (1, 0, 0, 0), 'Clocal': (1, 0, 3, 0), 'Cmuted': (1, 0, 4, 0),
    'Cphysical': (1, 0, 0, 1),
}
CORE = {'hoth2', 'taspir1'}
DEBUG = (1, 7, 35, 36, 38, 39, 3, 4, 5, 20, 30, 31, 34)


def set_case(label):
    owner, models, audit, physical = CASES[label]
    return settings(dict(r_lightSceneFogOwner=owner, r_volumetricModelLights=models,
                         r_volumetricBrushLights=models, r_volumetricFogAudit=audit,
                         r_volumetricFogLocalPhotometry=physical))


def prepare(name, label, debug=0):
    return [
        'developer 1', 'r_volumetricFogDebug ' + str(debug), *set_case(label),
        'r_volumetricFogReset 1', 'wait 8', *relock(name), 'wait 4',
    ] + ([*relock(name), 'wait 4'] if debug else [])


def capture(name, label, debug=0, col=50, screenshot=True):
    suffix = label + (f'-d{debug}' if debug else '') + (f'-x{col}' if col != 50 else '')
    commands = prepare(name, label.partition('-')[0], debug) + [
        f'echo FOG27T_SAMPLE {name} {suffix}', 'viewpos',
        'r_vfogLightStats',
    ]
    if debug == 0 and col == 50:
        commands += ['r_lightSceneInfo']
    commands += [f'r_vfogProbe {col} 50', 'wait 6', f'echo FOG27T_END {name} {suffix}']
    if screenshot:
        commands += [*relock(name), 'wait 4', f'echo FOG27_SHOT {name} {suffix}', 'viewpos',
                     f'screenshot_tga {name}-{suffix}', 'wait 8']
    return commands


def moving(name, game_exp):
    # The same angular sweep is driven by the same frame steps and scene.
    x, y, z, yaw, pitch = POSES[name]
    commands = settings(game_exp) + ['r_volumetricFogTemporal 1', 'fixedtime 16']
    for label in ('A', 'AA', 'C'):
        commands += prepare(name, label)
        for step in range(13):
            direction = yaw + (step - 6) * 0.75
            commands += ['developer 1', f'fxcam {x} {y} {z} {direction} {pitch}', 'developer 0', 'wait 4']
            if step in (0, 6, 12):
                shot = f'move-{label}-{step}'
                commands += [f'echo FOG27_SHOT {name} {shot}', 'viewpos',
                             f'screenshot_tga {name}-{shot}']
        commands += ['wait 24']
    return commands


def sequence(args, name, game_exp):
    commands = ['r_volumetricFogAudit 0', 'r_volumetricFogLocalPhotometry 0',
                'r_volumetricFogTemporal 0', 'r_volumetricFogRGBExtinction',
                'r_volumetricFogNoise', 'which maps/' + name + '/lighting/grid.sh1']
    if args.uniform_opaque is not None:
        commands += [f'r_vfog uniform {args.uniform_opaque}']
    if args.force_height:
        commands += ['r_vfog']
    if args.rgb and args.force_height:
        commands += ['r_volumetricFogHeightExtinction ".5 1 1.5"']
    if args.timing:
        commands += settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0))
        if args.tail_check:
            commands += ['r_volumetricFogFar 1024', 'wait 24']
            commands += capture(name, 'A-tail', screenshot=False)
            commands += ['r_volumetricFogFar 0', 'wait 24']
        commands += ['fixedtime 1', 'r_volumetricFogTemporal 1']
        if args.tail_check:
            commands += capture(name, 'A-history', screenshot=False)
        for label in ('A', 'C', 'Cphysical', 'C', 'A'):
            commands += prepare(name, label) + ['wait 70', 'r_vfogLightStats']
            commands += timing_windows(name, label + '-' + str(len(commands)), args.frames)
        return commands + set_case('A') + ['fixedtime 16']

    labels = CASES if name in CORE or args.force_height else ('A', 'AA', 'C')
    for label in labels:
        commands += capture(name, label)
    if name in CORE:
        for label in ('A', 'AA', 'Anomodel', 'Anobaked', 'C', 'Clocal', 'Cmuted'):
            for col in (33, 67):
                commands += capture(name, label, col=col, screenshot=False)
        debug_modes = DEBUG + ((51, 52) if args.rgb else ())
        for mode in debug_modes:
            commands += capture(name, 'A', mode)
            if mode in (3, 4, 5, 7, 30, 35, 51, 52):
                commands += capture(name, 'C', mode)
        if not args.no_motion:
            commands += moving(name, game_exp)
    return commands + set_case('A') + ['r_volumetricFogTemporal 1', 'r_volumetricFogDebug 0']


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('main', type=Path)
    p.add_argument('renderer', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('maps', nargs='+', choices=tuple(POSES))
    p.add_argument('--commit', required=True)
    p.add_argument('--seed', type=Path, required=True)
    p.add_argument('--cache', type=Path)
    p.add_argument('--size', type=int, nargs=2, default=(640, 360))
    p.add_argument('--warmup', type=int, default=65)
    p.add_argument('--force-height', action='store_true')
    p.add_argument('--uniform-opaque', type=int, metavar='DISTANCE',
                   help='In forced height mode, set a nearly uniform diagnostic medium')
    p.add_argument('--force-sun', action='store_true')
    p.add_argument('--rgb', action='store_true', help='Capture 51/52 with an RGB-enabled seed')
    p.add_argument('--no-motion', action='store_true')
    p.add_argument('--timing', action='store_true')
    p.add_argument('--tail-check', action='store_true',
                   help='In a timing run, probe a short far plane before measuring regular settings')
    p.add_argument('--frames', type=int, default=160)
    p.add_argument('--timeout', type=int, default=5400)
    args = p.parse_args()
    if args.uniform_opaque is not None and (not args.force_height or args.uniform_opaque <= 0):
        p.error('--uniform-opaque needs --force-height and a positive distance')
    if args.tail_check and not args.timing:
        p.error('--tail-check requires --timing')
    args.mode = 'perf' if args.timing else 'visual'
    args.profile = 'rc'
    args.paired = args.fx = False
    args.repeats = 1
    # Timing runs hardlink content, write no screenshots, and have a bounded
    # number of queries. Leave more space for the full visual campaign.
    minimum_free = (192 if args.timing else 128 * len(args.maps)) * 1024**2
    run(args, sequence, (b'r_vfogProbe', b'r_volumetricFogLocalPhotometry'), minimum_free)


if __name__ == '__main__':
    main()
