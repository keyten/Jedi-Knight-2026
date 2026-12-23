"""Replay 27V mixes on hidden SP and write reusable console profiles."""
import argparse
import json
import math
from pathlib import Path
import re

from audit_fog27a import POSES, relock, run, settings

INPUTS = ('Bsp', 'Sh', 'Scene', 'Accent', 'Sun', 'Fx', 'Gameplay', 'Placed',
          'AutoLtc', 'Map', 'Glow', 'Emissive', 'SurfaceLight', 'Additive')
GEOMETRIES = ('World', 'Patch', 'Brush', 'Model')
MAPS = ('hoth2', 'taspir1', 'vjun3', 'academy6', 'kor2', 't3_hevil')
POSES.update(academy6=(1567.987, 1125.454, -383.135, 164.788, -4.006))
A = dict(Bsp=1, Sun=1, Fx=1, Gameplay=1)
CASES = dict(Z={}, A=A, SH={'Sh': 1}, Scene={'Scene': 1}, A_SH=dict(A, Sh=1),
             A_Accent=dict(A, Accent=.25), A_Scene=dict(A, Scene=1), Auto={'AutoLtc': 1},
             Scene_Accent={'Scene': 1, 'Accent': .25}, All=dict.fromkeys(INPUTS, 1))
CASES['All']['Accent'] = .25


def mix(weights, geometry=GEOMETRIES, order=2):
    values = {f'r_vfog{name}': weights.get(name, 0) for name in INPUTS}
    values.update({f'r_vfog{name}': int(name in geometry) for name in GEOMETRIES})
    return settings(dict(r_vfogMix=1, r_vfogShOrder=order, **values))


def sample(name, label, x=50, y=50, input_name='', shot=False, status=True):
    command = f'r_vfogProbe {x} {y}'
    if input_name:
        command += ' ' + input_name
    cmds = [f'echo FOG27V_STATUS {name} {label}', 'r_vfogStatus'] if status else []
    cmds += [f'echo FOG27T_SAMPLE {name} {label}', 'viewpos', command,
            'wait 6', f'echo FOG27T_END {name} {label}']
    return cmds + ([f'echo FOG27V_SHOT {name} {label}', f'screenshot {name}-{label}', 'wait 8'] if shot else [])


def capture(name, label, weights, shot=False, geometry=GEOMETRIES, order=2):
    return [*mix(weights, geometry, order), *relock(name), 'wait 16', *sample(name, label, shot=shot)]


def build_field(name):
    x, y, z, yaw, _ = POSES[name]
    a = math.radians(yaw)
    return [f'r_vfogBuildL2 {x+192*math.cos(a):.3f} {y+192*math.sin(a):.3f} {z+192:.3f} 16', 'wait 16']


def prepare_control(home):
    """Files are loose fixtures in the disposable home, never in a mounted archive."""
    effects = home / 'effects/fog27v'
    effects.mkdir(parents=True)
    for kind in ('Light', 'FillLight'):
        (effects / f'{kind.lower()}.efx').write_text(
            f'{kind}\n{{\n life 5000\n size\n {{\n start 256\n end 256\n }}\n'
            ' rgb\n {\n start 1 .4 .15\n }\n alpha\n {\n start 1\n }\n}\n',
            encoding='ascii')
    maps = home / 'maps'
    maps.mkdir()
    (maps / 'hoth2.arealights.json').write_text(json.dumps({'lights': [{
        'name': '27V control', 'type': 'rect', 'center': [6208, -3088, 1580],
        'right': [0, -1, 0], 'up': [0, 0, 1], 'halfWidth': 40, 'halfHeight': 36,
        'color': [1, .55, .2], 'luminanceNits': 8000, 'range': 380,
    }]}), encoding='ascii')


def source_controls(name):
    if name == 't3_hevil':
        return ['r_forceSun 1', *capture(name, 'Sun-only', {'Sun': 1}, shot=True),
                *capture(name, 'Bsp-only', {'Bsp': 1}, shot=True), 'r_forceSun 0']
    if name != 'hoth2':
        return []
    cmds = ['r_volumetricEmitterTest', *capture(name, 'Map-file', {'Map': 1}, shot=True),
            *capture(name, 'Scene-plus-Accent', CASES['Scene_Accent'], shot=True),
            'developer 1', 'fixedtime 16', 'fx_freeze 0', 'r_fxLights 1']
    for effect in ('light', 'filllight'):
        cmds += [*mix({'Fx': 1}), *relock(name), 'developer 1', 'wait 24',
                 f'fxplay fog27v/{effect} 80 18', 'wait 12', *sample(name, f'Fx-{effect}'),
                 *mix({'Gameplay': 1}), 'wait 12', *sample(name, f'Gameplay-{effect}'),
                 'wait 660']
    cmds += ['cam_disable', 'lock_disable', 'exitview', 'cg_drawGun 1', 'cg_thirdPerson 1',
             'setviewpos 6140 -3040 1548 0', 'give weapons', 'give ammo',
             'weapon 9', 'wait 90', *mix({'Gameplay': 1}), '+attack 1']
    for tick, wait in enumerate((5, 12, 18, 28), 1):
        cmds += [f'wait {wait}', *sample(name, f'Gameplay-fire-{tick}', shot=tick == 1)]
    cmds += [*mix({'Fx': 1}), 'wait 6', *sample(name, 'Fx-fire'), '-attack 1',
             'weapon 1', 'wait 50', *mix({'Gameplay': 1}), *sample(name, 'Gameplay-saber', shot=True),
             'fx_freeze 2', 'cg_thirdPerson 0']
    return cmds


def weapon_controls(name):
    # Stock rocket projectiles have a light in weapons.dat. Sweep through
    # the shot, because the light disappears when the projectile hits.
    cmds = ['cam_disable', 'lock_disable', 'exitview', 'cg_drawGun 1',
            'cg_thirdPerson 1', 'fixedtime 16', 'fx_freeze 0', 'give weapons', 'give ammo',
            'setForceAll 3', 'weapon 9', 'wait 90', *mix({'Gameplay': 1})]
    for yaw in (0, 90, 270):
        cmds += [f'setviewpos 6140 -3040 1548 {yaw}', 'wait 20', '+attack 1']
        for step in range(1, 7):
            cmds += ['wait 5', *sample(name, f'rocket-{yaw}-{step}')]
        cmds += ['-attack 1', 'wait 80']
    cmds += ['weapon 1', 'wait 120', *sample(name, 'saber-lit', shot=True),
             *sample(name, 'saber-gameplay', input_name='Gameplay'),
             *mix({'Fx': 1}), 'wait 12', *sample(name, 'saber-fx'),
             *mix({'Gameplay': 1}), '+altattack 1', 'wait 18',
             *sample(name, 'saber-throw', shot=True), '-altattack 1', 'cg_thirdPerson 0']
    return cmds


def sequence(args, name, unused):
    cmds = ['fixedtime 1', 'r_volumetricFogTemporal 0', 'r_volumetricSelfShadow 0',
            'r_volumetricFogHeightCompare 0', 'r_volumetricFogCompare 0',
            'r_vfog uniform 10000', 'r_volumetricFogDebug 0', 'r_screenshotJpegQuality 94',
            'r_volumetricFogHybrid 0', 'r_volumetricFogL2 0', 'r_volumetricFogAccent 0']
    if args.legacy_only:
        return cmds + [*relock(name), 'wait 20', *sample(name, 'legacy-A', shot=True, status=False), 'fixedtime 16']
    if args.weapons_only:
        return cmds + weapon_controls(name) + ['r_vfogMix 0']
    cmds += ['r_vfogMix 0', *relock(name), 'wait 20', *sample(name, 'legacy-A', shot=True)]
    cmds += capture(name, 'SH-missing', {'Sh': 1})
    if args.profile == 'stock':
        for label in ('Z', 'A', 'Scene', 'Auto', 'All'):
            cmds += capture(name, label, CASES[label], shot=True)
        if args.control:
            cmds += source_controls(name)
        return cmds + ['r_vfogMix 0', 'fixedtime 16']
    if not args.quick:
        cmds += build_field(name)
    cases = ('Z', 'A', 'Scene', 'A_Accent', 'A_Scene', 'Auto', 'All') if args.quick else CASES
    for label in cases:
        cmds += capture(name, label, CASES[label], shot=True)
    if name == 'hoth2':
        for label, values in (('Bsp', {'Bsp': 1}), ('Bsp-half', {'Bsp': .5}), ('Bsp-two', {'Bsp': 2}),
                              ('SH-DC', {'Sh': 1}), ('SH-half', {'Sh': .5}), ('SH-two', {'Sh': 2})):
            cmds += capture(name, label, values, order=0 if label == 'SH-DC' else 2)
        cmds += [*mix(CASES['A_Scene']), 'wait 16', *sample(name, 'probe-Bsp', input_name='Bsp'),
                 *sample(name, 'probe-Scene', input_name='Scene')]
        cmds += ['r_vfogLightVerify', 'wait 8', 'r_volumetricFogLightCompute 0',
                 *capture(name, 'A_Scene-cpu-lists', CASES['A_Scene']),
                 'r_volumetricFogLightCompute 1']
        cmds += ['r_volumetricFogTemporal 1', 'wait 24', *sample(name, 'history-steady'),
                 *mix({'Bsp': 2}), *sample(name, 'history-changed'), 'r_volumetricFogTemporal 0']
        cmds += ['r_volumetricEmitterTest']
        for light in ('Glow', 'Emissive', 'SurfaceLight', 'Additive', 'Sun', 'Map'):
            if light == 'Sun':
                cmds += ['r_forceSun 1']
            cmds += capture(name, light, {light: 1})
        cmds += ['r_forceSun 0']
        for geometry in GEOMETRIES:
            cmds += capture(name, 'material-' + geometry,
                            dict(Glow=1, Emissive=1, SurfaceLight=1, Additive=1), geometry=(geometry,))
        cmds += ['r_volumetricEmitterMaxLights 2',
                 *capture(name, 'material-overflow', dict(Glow=1, Emissive=1, SurfaceLight=1, Additive=1)),
                 'r_volumetricEmitterMaxLights 64']
        cmds += ['r_spot clear', *relock(name), 'wait 8', 'r_spot fogadd 650 30 18 0.2 0.15 0.1',
                 *capture(name, 'Placed', {'Placed': 1}), *capture(name, 'Placed-off', {}),
                 'r_spot clear']
        cmds += ['developer 1', 'fx_freeze 0', 'fixedtime 16', *mix({'Fx': 1}), 'developer 1',
                 'fxplay atst/side_alt_explosion 96 18', 'wait 3', *sample(name, 'Fx'), 'fx_freeze 2']
    if args.control:
        cmds += source_controls(name)
    return cmds + ['r_vfogMix 0', 'fixedtime 16']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('main', 'renderer', 'output'):
        parser.add_argument(arg, type=Path)
    parser.add_argument('maps', nargs='+', choices=MAPS)
    parser.add_argument('--seed', type=Path, required=True)
    parser.add_argument('--game', type=Path)
    parser.add_argument('--cache', type=Path)
    parser.add_argument('--size', type=int, nargs=2, default=(640, 360))
    parser.add_argument('--warmup', type=int, default=65)
    parser.add_argument('--timeout', type=int, default=2600)
    parser.add_argument('--quick', action='store_true')
    parser.add_argument('--weapons-only', action='store_true', help="Sample gameplay lights from real SP weapons on hoth2")
    parser.add_argument('--legacy-only', action='store_true', help="Capture A on a renderer predating the mix API")
    parser.add_argument('--stock', action='store_true')
    parser.add_argument('--raster', action='store_true', help="Start the GL 3.2 raster renderer")
    parser.add_argument('--control', action='store_true', help="Install loose EFX and area fixtures in the isolated home")
    parser.add_argument('--no-cache', action='store_true', help="Do not write program binaries")
    parser.add_argument('--commit', default='')
    args = parser.parse_args()
    if args.weapons_only and args.maps != ['hoth2']:
        parser.error('--weapons-only uses the hoth2 fixture')
    args.mode, args.profile, args.repeats, args.frames = 'visual', 'stock' if args.stock else 'rc', 1, 0
    args.fx = args.paired = args.force_sun = args.force_height = False
    markers = () if args.legacy_only else (b'r_vfogMix', b'r_vfogStatus')
    run(args, sequence, markers, 25 * 1024 ** 2,
        seed_overrides=dict(r_vfogMix=0, r_sunlightMode=1, r_volumetricFogDlightShadows=1,
                            r_spotLights=1, r_spotLightShadows=1, r_dlightMode=2,
                            r_gl43=int(not args.raster)),
        game_override=args.game, shader_cache=not args.no_cache,
        prepare_home=prepare_control if args.control else None)
    log = (args.output / 'home/base/qconsole.log').read_text(errors='replace')
    if re.search(r'GLSL error|failed to (?:compile|link).*shader|Unknown command "r_vfog', log, re.I):
        raise RuntimeError('Shader or fog command failed in hidden replay')
    shots = re.findall(r'FOG27V_SHOT (\w+) ([\w-]+)', log)
    if not shots or any(not (args.output / 'home/base/screenshots' / f'{m}-{t}.jpg').is_file() for m, t in shots):
        raise RuntimeError('Missing screenshot')
    profiles = args.output / 'profiles'
    profiles.mkdir()
    for label, weights in CASES.items():
        (profiles / f'{label}.cfg').write_text('\n'.join(mix(weights)) + '\n', encoding='ascii')


if __name__ == '__main__':
    main()
