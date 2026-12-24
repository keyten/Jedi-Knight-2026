"""Replay the 27K3 sparse-air handoff in isolated hidden Windows SP."""

import argparse
from pathlib import Path
import shutil

import audit_fog27f as fog
from audit_fog27k import VIEWS as BEAM_VIEWS


SPARSE = BEAM_VIEWS['taspir2']['rotated-profile-reverse']
VIEWS = {
    'taspir2': {'reverse': SPARSE, 'wide': BEAM_VIEWS['taspir2']['rotated-wide']},
    'taspir1': {'double': BEAM_VIEWS['taspir1']['double'], 'lava': (-1456, 1960, 1336, 270, -12)},
    't2_wedge': {'tank': BEAM_VIEWS['t2_wedge']['tank-model']},
    'academy6': {tag: BEAM_VIEWS['academy6'][tag] for tag in ('floor-pair', 'behind-wall')},
}
PACKS = (
    'build/fog-families/beam-shapes.pk3',
    'build/hoth3-atmos/fog-accents-v2.pk3',
    'build/air4/final/home/base/air4.pk3',
)
DENSITIES = (0, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8)
OPAQUE_DISTANCES = (65536, 30000, 15000, 12000, 11000, 10000, 9000, 7500, 4000, 900)


def settings(fill, *, density=1, mode=1, accent=1, mute='', dust=.0005, entry=True):
    commands = [
        *fog.accent_settings(accent, mute=mute),
        f'r_vfogMapMode {mode}', f'r_vfogArtDensity {density}',
        'r_vfogBsp 1', 'r_vfogModelBeams 1', f'r_vfogModelBeamDust {dust}',
    ]
    if entry:
        commands.append(f'r_vfogModelBeamDustFill {fill}')
    return commands + ['r_volumetricFogReset 1']


def sample(name, label, pose, commands, rays=(('center', (50, 50)),)):
    commands = fog.capture(name, label, pose, commands, rays, 18)
    return commands + [f'echo BEAM27K3_CASE {name} {label}', 'r_vfogBeamStatus', 'echo BEAM27K3_END']


def sequence(args, name, _):
    commands = [
        'developer 1', 'fixedtime 100', 'exitview', 'wait 560', 'fixedtime 1', 'timescale 1',
        'r_volumetricFogTemporal 0', 'r_volumetricFogHybrid 0', 'r_volumetricFogL2 0',
        'r_screenshotJpegQuality 98', 'r_vfogAccentLibrary 1', 'r_vfogArtScatter 1',
        'r_volumetricFogCompare 0', 'r_vfogModelBeamHideOnly 0', 'r_bloom',
    ]
    if args.perf:
        commands += ['r_volumetricFogTemporal 1', *fog.runner.settings(dict(
            com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0))]
        for block, fill in enumerate((0, 1, 1, 0, 1, 0, 0, 1)):
            label = f'fill{fill}-{block}'
            commands += [*settings(fill), *fog.camera(SPARSE), 'wait 45',
                         f'echo BEAM27K3_PROFILE {label}', 'r_vfogBeamStatus']
            commands += fog.runner.timing_windows(name, label, args.frames)
        return commands

    if args.dense:
        for index, opaque in enumerate(OPAQUE_DISTANCES):
            tag = 'dense' if opaque == OPAQUE_DISTANCES[-1] else f'uniform{index:02}'
            for fill in (0, 1):
                commands += sample(name, f'{tag}-fill{fill}', SPARSE, [
                    *settings(fill, mode=2, accent=0), 'r_volumetricFogHeightCompare 0',
                    'r_volumetricFogScale 1', f'r_vfog uniform {opaque} 0.75 0.85 1.0',
                    'set r_volumetricFogHeightExtinction "0.75 1 1.25"',
                ])
        return commands

    fills = (0,) if args.baseline else (0, 1)
    if name == 'taspir2':
        if args.quick:
            for fill in fills:
                commands += sample(name, f'C-sparse-fill{fill}', SPARSE, settings(fill))
            return commands + ['r_vfogLightVerify', 'wait 12']
        for fill in fills:
            for tag, kwargs in (
                ('B-dry', dict(mode=0)), ('C-sparse', {}),
                ('accent-off', dict(accent=0)), ('accent-muted', dict(mute='model-1025-0')),
                ('dust-off', dict(dust=0)),
            ):
                commands += sample(name, f'{tag}-fill{fill}', SPARSE,
                                   settings(fill, entry=not args.baseline, **kwargs))
        if not args.baseline:
            for fill in fills:
                for index, density in enumerate(DENSITIES):
                    commands += sample(name, f'density{index:02}-fill{fill}', SPARSE,
                                       settings(fill, density=density, accent=0))
                rays = tuple((f'x{x}', (x, 50)) for x in range(22, 79, 2))
                commands += sample(name, f'profile-fill{fill}', SPARSE, settings(fill), rays)

                commands += [*settings(fill), 'fixedtime 16', 'r_volumetricFogTemporal 1',
                             *fog.camera(SPARSE), 'wait 45']
                for direction in ('east', 'west'):
                    steps = range(-24, 25, 4) if direction == 'east' else range(24, -25, -4)
                    for index, step in enumerate(steps):
                        x, y, z, yaw, pitch = SPARSE
                        pose = (x + step, y, z, yaw, pitch)
                        label = f'{direction}{index:02}-fill{fill}'
                        commands += [*fog.camera(pose), 'wait 2',
                                     f'echo FOG27T_SAMPLE {name} {label}-center', 'viewpos', 'r_vfogProbe 50 50',
                                     'wait 5', f'echo FOG27T_END {name} {label}-center',
                                     f'screenshot {name}-{label}', 'wait 6']
                commands += ['r_volumetricFogTemporal 0', 'fixedtime 1']

    if not args.baseline:
        for tag, pose in VIEWS[name].items():
            if tag == 'reverse':
                continue
            for fill in fills:
                commands += sample(name, f'{tag}-fill{fill}', pose, settings(fill))
    return commands + ['r_vfogLightVerify', 'wait 12']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('main', 'renderer', 'output'):
        parser.add_argument(field, type=Path)
    parser.add_argument('--maps', nargs='+', choices=VIEWS, default=list(VIEWS))
    parser.add_argument('--engine', type=Path, help='SP executable paired with the renderer')
    parser.add_argument('--beam-lenses', type=Path, help='optional 27K2 Wedge lens package')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--baseline', action='store_true')
    mode.add_argument('--perf', action='store_true')
    mode.add_argument('--dense', action='store_true')
    mode.add_argument('--quick', action='store_true')
    parser.add_argument('--rgb', action='store_true')
    parser.add_argument('--frames', type=int, default=96)
    parser.add_argument('--size', nargs=2, type=int, default=(768, 432))
    args = parser.parse_args()
    args.main = args.main.resolve()
    if args.beam_lenses:
        from audit_fog27k2 import VIEWS as LENS_VIEWS

        VIEWS['t2_wedge']['wedge-lens'] = LENS_VIEWS['upper-side']
    if args.baseline or args.perf or args.dense:
        args.maps = ['taspir2']
    fog.runner.POSES.update({name: next(iter(VIEWS[name].values())) for name in args.maps})
    args.cache = args.main / 'build/hoth3-atmos/joint/home/base/glslcache'
    args.seed = args.main / 'build/od25/finalbody/profile.json'
    args.mode = 'perf' if args.perf else 'visual'
    args.profile = 'rc'
    args.force_height = args.force_sun = args.paired = args.fx = False
    args.repeats, args.warmup, args.commit, args.timeout = 1, 80, '27K3', 2400

    def prepare(home):
        for pack in PACKS:
            shutil.copyfile(args.main / pack, home / Path(pack).name)
        if args.beam_lenses:
            shutil.copyfile(args.beam_lenses, home / args.beam_lenses.name)

    markers = [b'r_vfogBeamStatus']
    if not args.baseline:
        markers.append(b'r_vfogModelBeamDustFill')
    engine = args.engine or args.renderer.with_name('openjk_sp.x86_64.exe')
    fog.runner.run(args, sequence, markers, prepare_home=prepare,
                   engine_override=engine if args.engine or engine.is_file() else None, seed_overrides={
        'r_vfogAccentLibrary': 1, 'r_vfogMix': 1, 'r_lightSceneFogScaleEnable': 1,
        'r_volumetricFogDlightShadows': 1, 'r_bloom': 1, 'r_volumetricFog': 2,
        'r_volumetricFogRGBExtinction': int(args.rgb),
    })


if __name__ == '__main__':
    main()
