"""BSP-based 27H comparisons using the isolated hidden SP replay."""
import argparse
from pathlib import Path
from struct import pack

from audit_fog27a import POSES, relock, run, settings, timing_windows
from audit_fog27t import set_case

PILOTS = ('hoth2', 'taspir1')
MODES = {'A': 0, 'AA': 0, 'C': 0, 'D': 1, 'AD': 0, 'DD': 2}
# Placed once from a known transform. The observer returns to the same pose.
FIXTURE = {
    'hoth2': (6096, -3072, 1516, 0, -5),
    'taspir1': (-1496, 1992, 1350, 270, -8),
}


def configure(label, debug=0):
    return [
        *set_case('Cphysical' if label == 'C' else 'A'),
        'r_volumetricFogL2 0', f'r_volumetricFogHybrid {MODES[label]}',
        f'r_volumetricFogDebug {debug}', 'r_volumetricFogReset 1', 'wait 12',
    ]


def capture(name, label, case, debug=0, column=50, shot=True):
    return configure(case, debug) + relock(name) + [
        f'echo FOG27T_SAMPLE {name} {label}', 'viewpos', 'r_vfogLightStats',
        f'r_vfogProbe {column} 50', 'wait 6', f'echo FOG27T_END {name} {label}',
    ] + (relock(name) + [
        f'echo FOG27_SHOT {name} {label}', 'viewpos', f'screenshot_tga {name}-{label}', 'wait 8',
    ] if shot else [])


def write_cookie(output):
    image = output / 'home/base/gfx/fog27h/slits.tga'
    image.parent.mkdir(parents=True, exist_ok=True)
    # Three unequal vertical slits, otherwise opaque. This test asset has
    # no counterpart in the immutable RC pack or its BSP lighting.
    pixels = bytes(255 if (6 <= x < 12 or 23 <= x < 36 or 49 <= x < 57)
                   and 6 <= y < 58 else 0 for y in range(64) for x in range(64))
    image.write_bytes(pack('<BBBHHBHHHHBB', 0, 0, 2, 0, 0, 0, 0, 0, 64, 64, 24, 0)
                      + b''.join(bytes((v, v, v)) for v in pixels))


def place(name, kind):
    pose = FIXTURE.get(name, POSES[name])
    # Place the light at the existing camera transform, then move the observer
    # back to the published 27A/27T camera.
    command = ('r_spot fogadd 800 35 27 0.27 0.1755 0.081'
               if kind == 'spot' else 'r_spot fogpanel 430 24 40 20 12 6')
    return ['r_spot clear', 'developer 1', 'fxcam ' + ' '.join(map(str, pose)),
            'developer 0', 'wait 8', command, 'r_spot list', *relock(name), 'wait 12']


def sequence(args, name, game_exp):
    commands = ['fixedtime 1', 'r_volumetricFogTemporal 0', 'r_lightSceneInfo',
                'r_sunlightMode', 'r_spotLightShadows', 'r_emitterShadows']
    if args.uniform_opaque:
        commands += [f'r_vfog uniform {args.uniform_opaque}']
    if args.timing:
        commands += ['r_volumetricFogTemporal 1'] + settings(
            dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0))
        if args.timing_kind != 'sun':
            commands += place(name, args.timing_kind)
        if args.timing_kind == 'spot':
            write_cookie(args.output)
            commands += ['r_spot cookie 0 gfx/fog27h/slits.tga']
        # Same surface light and visibility in every timed window.
        order = (('AD', 'D', 'D', 'AD') if args.timing_kind == 'sun' else
                 ('AD', 'D', 'DD', 'DD', 'D', 'AD'))
        for i, label in enumerate(order, 1):
            commands += configure(label) + relock(name) + [f'wait {args.warmup}', 'r_vfogLightStats']
            commands += timing_windows(name, f'{label}-{i}', args.frames)
        return commands + ['r_spot clear', 'fixedtime 16',
                           *settings(dict(com_maxfps=125, com_maxfpsUnfocused=125, com_maxfpsMinimized=125))]
    if args.slit_view:
        # From the lamp origin a view ray stays in the same cookie column.
        # Off-axis views deliberately integrate over multiple stripes.
        write_cookie(args.output)
        commands += ['r_spot clear', *relock(name), 'wait 10',
                     'r_spot fogadd 680 34 27 0.04 0.026 0.012',
                     'r_spot cookie 0 gfx/fog27h/slits.tga', 'wait 8']
        commands += capture(name, 'A-slits', 'AD') + capture(name, 'D-slits', 'DD')
        commands += capture(name, 'D-slits-d4', 'DD', 4)
        commands += ['r_spot cookie 0 none']
        commands += capture(name, 'D-open', 'DD') + capture(name, 'D-open-d4', 'DD', 4)
        return commands + ['r_spot clear', 'fixedtime 16']
    if not args.fixture_only:
        for label in ('A', 'AA', 'C', 'D'):
            commands += capture(name, label, label)
        if name in PILOTS or args.force_sun:
            for debug in (3, 4, 5):
                for case in ('A', 'D'):
                    commands += capture(name, f'{case}-d{debug}', case, debug)
            for col in (25, 75):
                for case in ('A', 'D'):
                    commands += capture(name, f'{case}-x{col}', case, column=col, shot=False)
    if args.fixtures or args.fixture_only:
        write_cookie(args.output)
        commands += place(name, 'spot')
        commands += capture(name, 'A-spot', 'AD') + capture(name, 'D-open', 'DD')
        commands += ['r_spot cookie 0 gfx/fog27h/slits.tga']
        commands += capture(name, 'A-slits', 'AD') + capture(name, 'D-slits', 'DD')
        commands += ['r_spot noshadow 0 1'] + capture(name, 'D-noShadow', 'DD')
        commands += ['r_spot noshadow 0 0', 'r_spot cookie 0 gfx/fog27h/missing.tga']
        commands += capture(name, 'D-noCookie', 'DD')
        commands += ['r_spot cookie 0 gfx/fog27h/slits.tga', 'r_spot fogscale 0 0']
        commands += capture(name, 'D-zero', 'DD') + ['r_spot fogscale 0 1']
        commands += [*settings(game_exp), 'r_volumetricFogTemporal 1', 'r_spot spin 0 18', 'fixedtime 16']
        for i in range(4):
            commands += [*relock(name), 'wait 18', f'echo FOG27_SHOT {name} spin{i}',
                         f'screenshot_tga {name}-spin{i}', 'wait 8']
        commands += [*settings(dict(r_autoExposure=0, r_gameplayAutoExposure=0, r_cameraMode=1,
                                    r_cameraISO=100, r_cameraAperture=8, r_cameraShutterSeconds=.016)),
                     'fixedtime 1', 'r_volumetricFogTemporal 0']
        commands += place(name, 'panel')
        commands += capture(name, 'A-panel', 'AD') + capture(name, 'D-panel', 'DD')
        commands += ['r_spot noshadow 0 1'] + capture(name, 'D-panelNoShadow', 'DD')
        # Leave the fixture placed so the next map tests automatic retirement.
    return commands + ['fixedtime 16']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('main', 'renderer', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('maps', nargs='+', choices=POSES)
    parser.add_argument('--seed', type=Path, required=True)
    parser.add_argument('--cache', type=Path)
    parser.add_argument('--commit', default='')
    parser.add_argument('--size', type=int, nargs=2, default=(640, 360))
    parser.add_argument('--warmup', type=int, default=160)
    parser.add_argument('--frames', type=int, default=120)
    parser.add_argument('--timeout', type=int, default=1800)
    parser.add_argument('--force-height', action='store_true')
    parser.add_argument('--uniform-opaque', type=float)
    parser.add_argument('--force-sun', action='store_true')
    parser.add_argument('--fixtures', action='store_true')
    parser.add_argument('--fixture-only', action='store_true')
    parser.add_argument('--slit-view', action='store_true')
    parser.add_argument('--timing', action='store_true')
    parser.add_argument('--timing-kind', choices=('spot', 'panel', 'sun'), default='spot')
    args = parser.parse_args()
    args.profile, args.fx, args.paired, args.repeats = 'rc', False, False, 2
    args.mode = 'perf' if args.timing else 'visual'
    overrides = {'r_volumetricFogHybrid': 0, 'r_volumetricFogL2': 0}
    if args.force_sun:
        overrides['r_sunlightMode'] = 1
    if args.fixtures or args.fixture_only or args.slit_view or (args.timing and args.timing_kind != 'sun'):
        overrides.update(r_spotLights=1, r_spotLightShadows=1, r_spotLightCookies=1,
                         r_volumetricFogDlightShadows=1, r_dlightMode=2)
    if args.fixtures or args.fixture_only or (args.timing and args.timing_kind == 'panel'):
        overrides.update(r_emitterShadows=1, r_emitterLightProbes=1, r_emitterShadowMaxLights=4)
    run(args, sequence, (b'r_volumetricFogHybrid', b'Fog hybrid fixture'),
        minimum_free=320 * 1024**2, seed_overrides=overrides)


if __name__ == '__main__':
    main()
