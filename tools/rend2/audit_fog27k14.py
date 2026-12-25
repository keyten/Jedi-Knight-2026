"""Build the 27K14 pilot from AIR16 and replay it in the hidden Windows SP runner."""
import argparse
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
import zipfile

from audit_fog27a import relock, run, timing_windows
from audit_fog27t import set_case
import audit_fog27a as runner


# Aperture half-width, half-height, two slopes, start, fade start, scatter, halo.
PILOTS = {
    'hoth3': {
        'model-1176-0': ('lens', 7.5, 4.0, .18, .18, 0.0, .37, .48, .35),
        'ltc-0347efed41fbdab2': ('lens', 28.0, 24.0, .18, .18, 0.0, .36, .60, .24),
    },
    'vjun1': {'panel-11285-0': ('fan', 75.0, 10.5, .09, .36, 0.0, .35, .35, .12)},
    'vjun2': {'panel-12453-0': ('fan', 41.0, 10.5, .11, .24, 0.0, .31, .60, .35)},
    'vjun3': {
        'panel-7957-0': ('fan', 73.0, 13.0, .10, .25, 0.0, .34, .52, .27),
        'panel-7760-0': ('lens', 25.0, 7.0, .20, .30, 0.0, .32, .65, .24),
    },
}
DOOR_PILOTS = {
    'panel-12490-0': ('lens', 5.0, 4.5, .30, .30, 0.0, .44, .56, .22),
    'panel-13426-0': ('lens', 5.0, 4.5, .30, .30, 0.0, .44, .56, .22),
}
DOOR_POSE = (1720, 2248, 249, 180, -4)
VIEWS = {
    'hoth3': ('hall', 'model-1176-0', 'ltc-0347efed41fbdab2'),
    'vjun1': ('panel-11285-0', 'panel-11856-0'),
    'vjun2': ('panel-12453-0',),
    'vjun3': ('panel-7957-0', 'panel-7760-0'),
}
ANGLES = {
    'vjun2': {
        'side': (1939.896, 1919.896, 291, 45, -6.71),
        'axis': (2000, 1980, 246, 0, -88),
        'behind-wall': (2000, 1860, 381, 90, 33.69),
    },
    'vjun3': {
        'side': (-8899, 1704, 3867, 180, -6.71),
        'axis': (-8984, 1704, 3822, 0, -88),
        'behind-wall': (-8929, 1704, 3957, 180, 55.491),
        'red-side': (-8002.059, -66.267, 1416, 128.29, 0),
    },
}
STATES = {
    # fixture master, directional, halo, dust
    'off': (0, 0, 0, 1),
    'air16': (1, 0, 0, 1),
    'pilot': (1, 1, 1, 1),
    'restore': (1, 0, 0, 1),
    'no-dust': (1, 1, 1, 0),
    'no-halo': (1, 1, 0, 0),
    'halo-only': (1, 0, 1, 0),
}


def archive(source, output, density, door):
    fields = ('shape', 'halfWidth', 'halfHeight', 'spreadU', 'spreadV', 'startWorld', 'fadeStart', 'intensity', 'halo')
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as result:
        for name in original.namelist():
            data = original.read(name)
            if name.startswith('lighting/fixture-beams/') and name.endswith('.json'):
                profile = json.loads(data)
                map_name = profile['map']
                authored = PILOTS.get(map_name, {})
                if door and map_name == 'vjun2':
                    authored = {**authored, **DOOR_PILOTS}
                remaining = set(authored)
                replaced_density = 0
                for row in profile['fixtures']:
                    if row['id'] in authored:
                        row['directional'] = {'version': 1, **dict(zip(fields, authored[row['id']]))}
                        remaining.remove(row['id'])
                    if map_name == 'hoth3' and row.get('density') == .000099:
                        row['density'] = density
                        replaced_density += 1
                if remaining or (map_name == 'hoth3' and replaced_density != 175):
                    raise ValueError(f'AIR16 fixture inventory changed on {map_name}')
                if authored or replaced_density:
                    data = json.dumps(profile, separators=(',', ':')).encode()
            result.writestr(name, data)


def config(state):
    master, directional, halo, dust = STATES[state]
    return [
        f'r_vfogFixtureBeams {master}', f'r_vfogFixtureDirectional {directional}',
        f'r_vfogFixtureHalo {halo}', f'r_vfogFixtureMedium {dust}',
        'r_volumetricFogReset 1',
    ]


def replay(args):
    root = args.main
    air16 = root / 'build/air16'
    args.output.parent.mkdir(parents=True, exist_ok=True)
    package = args.output.with_suffix('.pk3')
    density = .000101 if args.mode == 'reject' else .0001
    archive(air16 / 'air-27z-v15.pk3', package, density, args.mode == 'door')
    views = json.loads((air16 / 'views.json').read_bytes())
    runner.CONTENT = tuple(f'assets{i}.pk3' for i in range(4)) + tuple(
        f'improv_{i}_materials.pk3' for i in range(10, 14))
    for name in args.maps:
        runner.POSES[name] = DOOR_POSE if args.mode == 'door' else views[name][VIEWS[name][-1]]

    def prepare(home):
        for src in (root / 'build/hoth3-atmos/fog-accents-v2.pk3',
                    root / 'build/fog-families/beam-shapes.pk3', package):
            with zipfile.ZipFile(src) as z:
                if any(k.lower().endswith(('.cfg', '.ent', '.bsp')) for k in z.namelist()):
                    raise ValueError(f'Unexpected executable configuration or map in {src}')
            shutil.copyfile(src, home / src.name)

    def sequence(_, name, _game_exp):
        commands = [
            'r_we outsideshake 0', 'fixedtime 100', 'exitview', 'wait 75',
            'fixedtime 1', 'timescale 1', 'r_screenshotJpegQuality 98',
            'r_volumetricFogTemporal 0', 'r_volumetricFogHybrid 0', 'r_volumetricFogL2 0',
            *set_case('A'), 'r_volumetricFogAccent 0',
            'r_vfogMix 1', 'r_vfogScene 0', 'r_vfogAccent 0', 'r_vfogAccentLibrary 1',
            'r_vfogArtDensity 1', 'r_vfogArtScatter 1', 'r_vfogFixtureBeamMix 2',
            'r_vfogFixtureBspBindings 1', 'r_vfogFixtureModelApertures 1',
            'r_vfogLocalLights 1', 'r_vfogFixtureStandalone 1', 'r_vfogFixtureBeamScale 1',
            'r_vfogReplaceBspBeams 1', 'r_vfogModelBeams 1', 'r_vfogModelBeamHideOnly 0',
            'r_vfogModelBeamDust 0.0005', 'r_vfogMapMode 1',
            'r_vfogShaftIntegration 1', 'r_volumetricFogCompare 0',
            *[f'r_vfog{k} 0' for k in 'Fx Gameplay Placed AutoLtc Map Glow Emissive SurfaceLight Additive'.split()],
        ]
        if args.mode == 'door':
            return commands + config('no-dust') + ['fixedtime 16', 'wait 64', *relock(name), 'wait 18',
                'echo K14_DOOR closed', 'r_vfogStatus', 'screenshot vjun2-door-closed', 'wait 8',
                'noclip', 'setviewpos 1655 2248 242 180', '+use', 'wait 12', '-use', *relock(name),
                'echo K14_DOOR opening', 'r_vfogStatus', 'screenshot vjun2-door-opening', 'wait 50',
                'echo K14_DOOR open', 'r_vfogStatus', 'screenshot vjun2-door-open', 'wait 10',
                'r_vfogLightVerify', 'wait 12']
        if args.mode == 'perf':
            commands += ['fixedtime 16', 'wait 96'] + relock(name) + ['wait 48', 'fixedtime 1',
                                                                      'com_maxfps 0', 'com_maxfpsUnfocused 0',
                                                                      'com_maxfpsMinimized 0']
            for index, state in enumerate(('air16', 'pilot', 'pilot', 'air16'), 1):
                commands += config(state) + ['wait 24', 'r_vfogStatus']
                commands += timing_windows(name, f'{state}-{index}', args.frames)
            return commands
        if args.mode == 'reject':
            return commands + ['fixedtime 16', 'wait 96', *relock(name)] + config('air16') + [
                'wait 32', 'r_vfogStatus']

        for tag in VIEWS[name]:
            pose = views[name][tag]
            commands += ['fxcam ' + ' '.join(map(str, pose)), 'wait 24']
            for state in STATES:
                stem = f'{name}-{tag}-{state}'
                commands += config(state) + ['wait 16', f'echo K14_SHOT {stem}',
                                               f'screenshot {stem}', 'wait 6']
                if state in ('off', 'air16', 'pilot', 'restore', 'no-dust'):
                    commands += ['r_vfogStatus']
        for angle, pose in ANGLES.get(name, {}).items():
            commands += ['fxcam ' + ' '.join(map(str, pose)), 'wait 18']
            for state in ('air16', 'pilot'):
                commands += config(state) + ['wait 12', f'screenshot {name}-{angle}-{state}', 'wait 6']

        if name in ('vjun2', 'vjun3'):
            tag = VIEWS[name][0]
            pose = views[name][tag]
            lock = 'fxcam ' + ' '.join(map(str, pose))
            commands += [lock, 'wait 12']
            for state, debug in (('air16', 75), ('air16', 76), ('pilot', 75),
                                 ('pilot', 76), ('pilot', 77), ('pilot', 7)):
                stem = f'{name}-{tag}-{state}-debug{debug}'
                commands += config(state) + [f'r_volumetricFogDebug {debug}', 'wait 12',
                                             f'screenshot {stem}', 'wait 6']
            commands += ['r_volumetricFogDebug 0']
            for test, setup, restore in (
                ('master-off', 'r_vfogLocalLights 0', 'r_vfogLocalLights 1'),
                ('scale-zero', 'r_vfogFixtureBeamScale 0', 'r_vfogFixtureBeamScale 1'),
                ('standalone-off', 'r_vfogFixtureStandalone 0', 'r_vfogFixtureStandalone 1'),
            ):
                commands += config('no-dust') + [setup, 'wait 12', f'echo K14_CONTROL {test}',
                                                 'r_vfogStatus', f'screenshot {name}-{test}', restore]
            commands += config('no-dust') + ['r_vfogScene 1', 'wait 16', 'echo K14_CONTROL attached-Scene',
                                             'r_vfogStatus', 'r_vfogScene 0']
            commands += ['r_vfog uniform 1200', 'r_vfogAccentBudget 32', 'r_vfogAccent 1',
                         'r_vfogFixtureStandalone 0', 'wait 20', 'echo K14_CONTROL attached-27F',
                         'r_vfogStatus', 'r_vfogFixtureStandalone 1', 'r_vfogAccent 0',
                         'r_vfogAccentBudget 4', 'r_volumetricFogHeight 0']
            if name == 'vjun2':
                commands += config('no-dust') + ['r_vfogMapMode 0', 'r_volumetricFogHeight 0', 'wait 18',
                                                 'screenshot vjun2-dry', 'wait 8',
                                                 'r_vfog uniform 600', 'wait 18', 'screenshot vjun2-dense',
                                                 'wait 8', 'r_volumetricFogHeight 0', 'r_vfogMapMode 1']
                x, y, z, yaw, pitch = pose
                for step in range(17):
                    commands += [f'fxcam {x + 4 * (step - 8)} {y} {z} {yaw + (step - 8)} {pitch}',
                                 'wait 5', f'screenshot vjun2-motion-{step:02d}', 'wait 3']
            commands += config('pilot')
        commands += ['r_vfogLightVerify', 'wait 12']
        return commands

    run(args, sequence, (b'r_vfogFixtureDirectional', b'r_vfogFixtureHalo', b'r_vfogFixtureBspBindings'),
        prepare_home=prepare, seed_overrides={
            'r_vfogFixtureBspBindings': 1, 'r_vfogFixtureBeamMix': 2,
            'r_lightSceneFog': 1, 'r_volumetricFog': 2, 'r_volumetricFogFar': 6400,
            'r_volumetricFogDlightShadows': 1, 'r_bloom': 1,
        })
    if 'hoth3' in args.maps and args.mode != 'perf':
        expected = 27 if args.mode == 'reject' else 202
        log = (args.output / 'home/base/qconsole.log').read_text(errors='replace')
        receipt = f'Fixture beams lighting/fixture-beams/hoth3.json: loaded ({expected} eligible) format=2'
        if receipt not in log:
            raise RuntimeError(f'Hoth3 density boundary did not produce the expected {expected} records')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('main', type=Path, help='Primary checkout containing the AIR16 build inputs')
    parser.add_argument('renderer', type=Path)
    parser.add_argument('output', type=Path, help='New output directory')
    parser.add_argument('--mode', choices=('visual', 'perf', 'reject', 'door'), default='visual')
    parser.add_argument('--map', dest='maps', action='append', choices=tuple(VIEWS))
    parser.add_argument('--cache', type=Path)
    parser.add_argument('--frames', type=int, default=80)
    options = parser.parse_args()
    if options.mode == 'door' and options.maps not in (None, ['vjun2']):
        parser.error('the door fixture is on vjun2')
    main = options.main.resolve()
    mode_maps = {'reject': ['hoth3'], 'door': ['vjun2'], 'perf': ['vjun2', 'vjun3']}
    replay(SimpleNamespace(**{
        **vars(options), 'main': main, 'output': options.output.resolve(),
        'maps': options.maps or mode_maps.get(options.mode, list(VIEWS)),
        'cache': options.cache or main / 'build/air16/mix/home/base/glslcache',
        'seed': main / 'build/od25/finalbody/profile.json', 'profile': 'rc',
        'force_height': False, 'force_sun': False, 'warmup': 30, 'paired': False,
        'fx': False, 'repeats': 1, 'size': (1280, 720), 'timeout': 1800, 'commit': '27K14',
    }))
