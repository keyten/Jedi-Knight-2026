"""Capture the 27E pilot in the isolated, hidden SP replay."""
import argparse
import json
from pathlib import Path
import re

from audit_fog27a import POSES, relock, run, settings, timing_windows
from audit_fog27t import set_case

# The numbered views are the unchanged gallery camera transforms.
VIEWS = {
    't3_stamp': (
        ('01', 'model-695-0', (813.5, 466.134, 605.7, 159.188, -39.969)),
        ('01-side', 'model-695-0', (468.5, 466.134, 605.7, 20.812, -39.969)),
    ),
    'hoth3': (
        ('03', 'bay-ltc-39dc9f4d4f901784', (-732.5, 590.729, 196.945, -20.534, -40.094)),
        ('03-side', 'bay-ltc-39dc9f4d4f901784', (-387.5, 590.729, 196.945, -159.466, -40.094)),
        ('03-close', 'bay-ltc-39dc9f4d4f901784', (-620, 510, 320, -18.1, -56)),
        ('03-behind-wall', 'bay-ltc-39dc9f4d4f901784', (-560, 406.35, 365.87, 240, 0)),
    ),
    'taspir2': (
        ('04', 'model-1025-0', (-171.5, 354.445, 783.445, 34.554, -29.561)),
        ('04-side', 'model-1025-0', (173.5, 354.445, 783.445, 145.446, -29.561)),
    ),
    'academy6': (
        ('07', 'model-50-0', (1567.987, 1125.454, -383.135, 164.788, -4.006)),
        ('07-side', 'model-50-0', (1265.912, 958.792, -383.135, 72.985, -4.006)),
    ),
    'vjun3': (
        ('08', 'panel-8339-4', (-8207.5, -488.103, 4018.213, -175.673, -23.119)),
        ('08-side', 'panel-8339-4', (-8552.5, -488.103, 4018.213, -4.327, -23.119)),
        ('08-close', 'panel-8339-4', (-8330, -520, 4070, 176.9, -61.5)),
    ),
    'hoth2': (
        ('wide', 'panel-5864-0', POSES['hoth2']),
        ('tube-close', 'panel-5864-0', (6140, -2960, 1548, 188, -5)),
        ('weak-close', 'panel-5904-0', (6318.175, -3168, 1506.17, 180, -44.097)),
    ),
    'taspir1': (
        ('wide', 'panel-9613-0', POSES['taspir1']),
        ('weak-close', 'panel-9613-0', (-1456, 1955, 1316, 15.6, -27.6)),
    ),
    'vjun1': (
        ('red-close', 'panel-11199-0', (-6365, 468, 746, 180, 10)),
        ('red-side', 'panel-11199-0', (-6330, 300, 746, 129.8, 5)),
    ),
}

PROBES = {'center': (50, 50), 'left': (18, 50), 'right': (82, 50), 'upper': (50, 76)}
TEST_HAZE = ('r_volumetricFogCompare 0', 'r_volumetricFogHeightCompare 0',
             'r_vfog uniform 10000')


def camera(pose):
    return ['developer 1', 'fxcam ' + ' '.join(map(str, pose)), 'developer 0']


def mode(weight=0, mute='', control=False):
    return [
        *set_case('Cphysical' if control else 'A'),
        f'r_volumetricFogAccent {weight}',
        f'set r_volumetricFogAccentMute "{mute}"',
        'r_volumetricFogReset 1',
    ]


def capture(name, tag, pose, config, rays, wait):
    commands = [*config, *camera(pose), f'wait {wait}', *camera(pose),
                f'echo FOG27E_ADMISSION {name} {tag}', 'r_vfogLightStats', 'echo FOG27E_ADMISSION_END']
    for ray, (x, y) in rays:
        label = f'{tag}-{ray}'
        commands += [f'echo FOG27T_SAMPLE {name} {label}', 'viewpos',
                     f'r_vfogProbe {x} {y}', 'wait 5', f'echo FOG27T_END {name} {label}']
    return commands + [f'echo FOG27E_SHOT {name} {tag}', f'screenshot {name}-{tag}', 'wait 7']


def sequence(args, name, game_exp):
    commands = ['fixedtime 1', 'r_volumetricFogTemporal 0', 'r_volumetricFogHybrid 0',
                'r_volumetricFogL2 0', 'r_screenshotJpegQuality 98',
                'r_ltcStaticShadows', 'r_volumetricFogDlightShadows', 'r_emitterShadows']
    if args.timing:
        commands += [*settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0)),
                     'r_volumetricFogTemporal 1']
        tag = VIEWS[name][1 if name == 'hoth2' else 0][0]
        if args.haze == 'test':
            commands += TEST_HAZE
        for index, (label, weight) in enumerate((('A', 0), ('E', args.weight), ('E', args.weight), ('A', 0)), 1):
            commands += [*mode(weight), *relock(name), f'wait {args.warmup}',
                         f'echo FOG27E_ADMISSION {name} {tag}-{label}-{index}',
                         'r_vfogLightStats', 'echo FOG27E_ADMISSION_END']
            commands += timing_windows(name, f'{label}-{index}', args.frames)
        return commands + mode()

    views = VIEWS[name][:1] if args.quick else VIEWS[name]
    environments = ('game', 'test') if args.haze == 'both' else (args.haze,)
    for env in environments:
        if env == 'test':
            commands += TEST_HAZE
        for idx, (view, lamp, pose) in enumerate(views):
            tests = [('A', mode()), ('C', mode(control=True)), ('E', mode(args.weight)),
                     ('E-minus', mode(args.weight, lamp))]
            if idx == 0 and not args.quick:
                tests += [('E010', mode(.1)), ('E050', mode(.5))]
                if name in ('hoth2', 'hoth3'):
                    tests += [('E000', mode())]
            rays = PROBES.items() if idx == 0 or name == 'hoth3' or 'weak-close' in view else [
                ('center', PROBES['center'])]
            for label, cfg in tests:
                commands += capture(name, f'{env}-{view}-{label}', pose, cfg, rays, 24)
            if not args.quick and env == 'test' and idx == 0 and name in ('hoth2', 'hoth3'):
                commands += [*mode(args.weight), 'wait 16', 'r_vfogLightVerify', 'wait 8']
            if not args.quick and env == 'test' and view == '03-close':
                commands += ['r_ltcStaticShadows 0', 'wait 24']
                commands += capture(name, f'{env}-{view}-shadow-off-A', pose, mode(), rays, 24)
                commands += capture(name, f'{env}-{view}-shadow-off-E', pose, mode(args.weight), rays, 24)
                commands += ['r_ltcStaticShadows 2', 'wait 24']
            if not args.quick and env == 'test' and view == 'red-close':
                commands += ['r_ltcStaticShadows 0', 'wait 24']
                commands += capture(name, f'{env}-{view}-shadow-off-C', pose, mode(control=True), rays, 24)
                commands += ['r_ltcStaticShadows 2', 'wait 24']
            if not args.quick and env == 'test' and view == '07':
                for label, weight in (('A', 0), ('E', args.weight)):
                    commands += capture(name, f'{env}-{view}-no-material-{label}', pose,
                                        [*mode(weight), 'r_volumetricModelLights 0',
                                         'r_volumetricBrushLights 0'], rays, 24)
    if not args.quick and name in ('hoth2', 'taspir1', 'hoth3'):
        tag, _, (x, y, z, yaw, pitch) = VIEWS[name][0]
        commands += [*settings(game_exp), 'r_volumetricFogTemporal 1', 'fixedtime 16']
        for label, weight in (('A', 0), ('E', args.weight)):
            commands += [*mode(weight), *camera((x, y, z, yaw - 6, pitch)), 'wait 160']
            for step in range(9):
                pose = (x + step * 1.5, y + step * .75, z, yaw - 6 + step * 1.5, pitch)
                commands += [*camera(pose), 'wait 5']
                if step in (0, 4, 8):
                    shot = f'auto-{environments[-1]}-{tag}-{label}-{step}'
                    commands += [f'echo FOG27E_SHOT {name} {shot}', f'screenshot {name}-{shot}', 'wait 7']
    return commands + mode() + ['fixedtime 16']


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ('main', 'renderer', 'output'):
        p.add_argument(key, type=Path)
    p.add_argument('maps', nargs='+', choices=VIEWS)
    p.add_argument('--seed', type=Path, required=True)
    p.add_argument('--cache', type=Path)
    p.add_argument('--haze', choices=('game', 'test', 'both'), default='both')
    p.add_argument('--size', nargs=2, type=int, default=(768, 432))
    p.add_argument('--quick', action='store_true')
    p.add_argument('--timing', action='store_true')
    p.add_argument('--weight', type=float, default=.25, choices=(.1, .25, .5))
    p.add_argument('--warmup', type=int, default=96)
    p.add_argument('--frames', type=int, default=120)
    p.add_argument('--timeout', type=int, default=2200)
    p.add_argument('--commit', default='')
    args = p.parse_args()
    if args.timing and args.haze == 'both':
        p.error('--timing requires one medium')
    POSES.update({name: VIEWS[name][int(args.timing and name == 'hoth2')][2] for name in args.maps})
    args.mode = 'perf' if args.timing else 'visual'
    args.profile, args.fx, args.paired, args.repeats = 'rc', False, args.timing, 2
    args.force_height, args.force_sun = False, False
    run(args, sequence, (b'r_volumetricFogAccent',), minimum_free=100 * 1024**2,
        seed_overrides={'r_volumetricFogAccent': 0, 'r_lightSceneFogScaleEnable': 1,
                        'r_volumetricFogDlightShadows': 1})
    log = (args.output / 'home/base/qconsole.log').read_text(errors='replace')
    shots = re.findall(r'FOG27E_SHOT (\w+) ([\w-]+)', log)
    for name, label in shots:
        if not (args.output / 'home/base/screenshots' / f'{name}-{label}.jpg').is_file():
            raise RuntimeError(f'Missing image {name}-{label}')
    (args.output / 'views.json').write_text(json.dumps({name: VIEWS[name] for name in args.maps}, indent=2))


if __name__ == '__main__':
    main()

