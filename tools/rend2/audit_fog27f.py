"""Replay the 27F accent library in a disposable hidden SP install."""
import argparse
import json
from pathlib import Path
import random
import shutil
from zipfile import ZIP_DEFLATED, ZipFile

import audit_fog27a as runner
from audit_fog27e import TEST_HAZE, camera, capture, mode


VIEWS = {
    'vjun3': ('top08', '08-close'),
    'hoth3': ('family62',),
    'hoth2': ('tube-close',),
}


def accent_settings(gain=1, budget=4, mute='', mix=1):
    return [
        *mode(gain * .5 if not mix else 0, mute),
        f'r_vfogMix {mix}', f'r_vfogAccent {gain}', 'r_vfogScene 0',
        f'r_vfogAccentBudget {budget}',
    ]


def variant(source, target, order):
    if order == 'missing':
        return
    if order in ('original', 'sorted'):
        shutil.copyfile(source, target)
        return
    with ZipFile(source) as original, ZipFile(target, 'w', ZIP_DEFLATED) as output:
        for name in original.namelist():
            doc = json.loads(original.read(name))
            if order == 'reversed':
                doc['accents'].reverse()
            if order == 'shuffled':
                random.Random(27).shuffle(doc['accents'])
            if order == 'single':
                doc['accents'] = [row for row in doc['accents'] if row['id'] in
                                  {'panel-8339-4', 'panel-5864-0', 'ltc-2590c0b6fe8a7b91'}]
            if order == 'bad-hash':
                doc['sceneSha256'] = '0' * 64
            output.writestr(name, json.dumps(doc, allow_nan=False))


def sequence(args, level, _game_exp):
    views = args.views[level]
    commands = ['fixedtime 1', 'r_volumetricFogTemporal 0', 'r_volumetricFogHybrid 0',
                'r_volumetricFogL2 0', 'r_screenshotJpegQuality 100']
    if args.timing:
        commands += [*TEST_HAZE, 'r_volumetricFogTemporal 1',
                     *runner.settings(dict(com_maxfps=0, com_maxfpsUnfocused=0,
                                           com_maxfpsMinimized=0))]
        for index, gain in enumerate((0, 1, 1, 0), 1):
            label = f'{"full" if gain else "A"}-{index}'
            commands += [*accent_settings(gain), *runner.relock(level), f'wait {args.warmup}',
                         f'echo FOG27E_ADMISSION {level} {label}',
                         'r_vfogLightStats', 'echo FOG27E_ADMISSION_END']
            commands += runner.timing_windows(level, label, args.frames)
        return commands + accent_settings(0)

    rays = [('center', (50, 50)), ('upper', (50, 68)), ('left', (28, 52)), ('right', (72, 52))]
    if args.order == 'original' and level == 'vjun3':
        for gain in (0, 1):
            commands += capture(level, f'quiet-{gain}', views[0]['pose'], accent_settings(gain), rays[:2], 24)
    commands += TEST_HAZE
    for view in views:
        tag, pose, lamp = (view[key] for key in ('tag', 'pose', 'id'))
        cases = [('full', accent_settings())]
        if args.order == 'original':
            cases = [('A', accent_settings(0)), *cases, ('minus', accent_settings(mute=lamp)),
                     ('ref16', accent_settings(budget=16)), ('legacy', accent_settings(mix=0)),
                     ('pilot', [*accent_settings(mix=0), 'r_vfogAccentLibrary 0'])]
            if level == 'vjun3':
                cases += [('legacyA', accent_settings(0, mix=0)),
                          ('legacy16', accent_settings(budget=16, mix=0))]
            if level == 'hoth2':
                cases += [('scene', [*accent_settings(0), 'r_vfogScene 1']),
                          ('scene-plus', [*accent_settings(), 'r_vfogScene 1']),
                          ('no-shadow', [*accent_settings(), 'r_volumetricFogDlightShadows 0'])]
        elif args.order in ('bad-hash', 'missing'):
            cases.insert(0, ('A', accent_settings(0)))
        for label, cfg in cases:
            commands += capture(level, f'{tag}-{label}', pose,
                                ['r_vfogAccentLibrary 1', 'r_volumetricFogDlightShadows 1', *cfg], rays, 32)

    if args.order == 'original' and level == 'vjun3':
        commands += ['r_vfogAccentLibrary 1', *accent_settings(), 'fixedtime 16',
                     'r_volumetricFogTemporal 1', *camera(views[0]['pose']), 'wait 120']
        x, y, z, yaw, pitch = views[0]['pose']
        for motion in ('pan', 'walk'):
            for step in range(17):
                offset = step - 8
                pose = (x if motion == 'pan' else x + 4 * offset, y, z,
                        yaw + offset if motion == 'pan' else yaw, pitch)
                commands += [*camera(pose), 'wait 10',
                             f'echo FOG27E_ADMISSION {level} {motion}-{step}', 'r_vfogLightStats',
                             'echo FOG27E_ADMISSION_END']
                if step in (0, 4, 8, 12, 16):
                    commands += [f'echo FOG27T_SAMPLE {level} {motion}-{step}-center', 'r_vfogProbe 50 50',
                                 'wait 5', f'echo FOG27T_END {level} {motion}-{step}-center',
                                 f'screenshot {level}-{motion}-{step}', 'wait 6']
    if args.order == 'single' and level == 'hoth2':
        lamp = views[0]['id']
        commands += ['r_volumetricFogTemporal 1', 'fixedtime 16', 'wait 80',
                     'r_lightSceneMotionTrace 1', 'echo FOG27F_HISTORY_BEFORE', 'wait 8',
                     f'set r_volumetricFogAccentMute "{lamp}"', 'echo FOG27F_HISTORY_MUTED',
                     'wait 14', 'set r_volumetricFogAccentMute ""', 'echo FOG27F_HISTORY_RESTORED',
                     'wait 14', 'r_lightSceneMotionTrace 0']
    return commands + ['fixedtime 16']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('main', 'renderer', 'output', 'pack', 'cameras'):
        parser.add_argument(name, type=Path)
    parser.add_argument('maps', nargs='+', choices=VIEWS)
    parser.add_argument('--order', choices=('original', 'sorted', 'reversed', 'shuffled',
                                           'single', 'bad-hash', 'missing'),
                        default='original')
    parser.add_argument('--timing', action='store_true')
    parser.add_argument('--cache', type=Path)
    parser.add_argument('--size', nargs=2, type=int, default=(768, 432))
    parser.add_argument('--frames', type=int, default=96)
    parser.add_argument('--timeout', type=int, default=2400)
    args = parser.parse_args()
    cameras = json.loads(args.cameras.read_bytes())
    args.views = {level: [next(row for row in cameras[level] if row['tag'] == tag) for tag in VIEWS[level]]
                  for level in args.maps}
    if args.order in ('sorted', 'reversed', 'shuffled', 'bad-hash', 'missing'):
        args.views = {level: views[:1] for level, views in args.views.items()}
    runner.POSES.update({level: views[0]['pose'] for level, views in args.views.items()})
    args.seed = args.main / 'build/od25/finalbody/profile.json'
    cache = args.main / 'build/fog27v/final/home/base/glslcache'
    if args.cache is None and cache.is_dir():
        args.cache = cache
    args.mode = 'perf' if args.timing else 'visual'
    args.profile = 'rc'
    args.force_height = args.force_sun = args.paired = args.fx = False
    args.repeats, args.warmup, args.commit = 1, 60, '27F accent library'

    def prepare(home):
        variant(args.pack, home / 'fog-accents-test.pk3', args.order)

    runner.run(args, sequence, (b'r_vfogAccentLibrary', b'r_vfogAccentBudget'),
               seed_overrides={'r_vfogAccentLibrary': 1, 'r_vfogMix': 1, 'r_lightSceneFogScaleEnable': 1,
                               'r_volumetricFogDlightShadows': 1},
               prepare_home=prepare)
    path = args.output / 'manifest.json'
    manifest = json.loads(path.read_bytes())
    pack = args.output / 'home/base/fog-accents-test.pk3'
    if pack.is_file():
        manifest['assets'][str(pack.resolve())] = runner.digest(pack)
    manifest['order'] = args.order
    manifest['cameras'] = str(args.cameras.resolve())
    manifest['cameras_sha256'] = runner.digest(args.cameras)
    path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
